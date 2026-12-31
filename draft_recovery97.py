"""Local-only recovery of bound, unquoted writing runs."""
import hashlib
import json
import re

from automation import atomic
from writing_refs96 import snapshot


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def committed(job):
    rows = [job, *job.get('segments', []), *job.get('clips', [])]
    return any(snapshot(row) or any(row.get(k) for k in (
        'task_nos', 'spent_credits', 'generation_quote', 'quote_fingerprint', 'file',
        'quote', 'quoted_credits', 'client_request_id')) for row in rows)


def editable(job, journal):
    run = job.get('film_run_id')
    return (bool(re.fullmatch('[0-9a-f]{32}', run or '')) and journal.get('run_id') == run
            and journal.get('project_key', job.get('project_key')) == job.get('project_key')
            and not committed(job) and not committed(journal) and not journal.get('replacement')
            and not any(committed(event) or event.get('run_id', run) != run
                        or event.get('project_key', job.get('project_key')) != job.get('project_key')
                        or event.get('stage') in ('quote', 'submission', 'generation')
                        for event in journal.get('events', [])))


def editable_checkpoint(old):
    fields = old.get('core_fields', {})
    return (old.get('stage') == 'writing' and old.get('spent_credits') == 0
            and old.get('task_nos') == []
            and not set(fields).intersection(('quote_id', 'quote_fingerprint', 'generation_quote',
                'task_no', 'task_id')))


def can_resume_edit(old, job, journal):
    from film_writing import completed, ordinary
    return (editable_checkpoint(old) and not old.get('prepared_core_sha256')
            and editable(job, journal) and ordinary(job)
            and job.get('writing_version') == '0.2' and job.get('writing_policy_revision') == '92'
            and not any(job.get(k) for k in ('writing_stopped', 'draft_status', 'automation_paused',
                                            'paused', 'story_receipt', 'writing_recheck97'))
            and len(job.get('writing_rejected_drafts', [])) < 2
            and completed(job) < 6)


def recoverable(path, job):
    journal = path.with_name('.' + path.name + '.film-state.json')
    if not journal.is_file() or not editable(job, read(journal)):
        return False
    checkpoint = path.with_name('.' + path.name + '.film-handoff.json')
    if not checkpoint.exists():
        return True
    from film_handoff import digest
    old = read(checkpoint)
    binding = old.get('binding', {})
    return (old.pop('checksum', None) == digest(old) and editable_checkpoint(old)
            and binding.get('run_id') == job['film_run_id']
            and binding.get('project_key') == job.get('project_key'))


def backup(path, original):
    raw = path.read_bytes()
    if json.loads(raw.decode('utf-8-sig')) != original:
        raise ValueError('WRITING_INPUT_CHANGED')
    name = '.' + path.name + '.before-rebind-' + hashlib.sha256(raw).hexdigest() + '.bak'
    target = path.with_name(name)
    if target.exists():
        if target.read_bytes() != raw:
            raise ValueError('WRITING_BACKUP_CHANGED')
    else:
        with target.open('xb') as stream:
            stream.write(raw)
    return name


def rebind(path, job, rules, run_id):
    from quality91 import bind_policy
    original = read(path)
    if (original.get('film_run_id') != run_id or not recoverable(path, original)
            or original.get('writing_policy_revision') != '92'):
        raise ValueError('WRITING_POLICY_CHANGED: verify original run')
    candidate = dict(job, writing_steps=[], writing_policy_digest=rules.get('writing_policy_digest'))
    bind_policy(candidate, rules=rules)
    if 'content_rules' in original:
        embedded = original['content_rules']
        if (not isinstance(embedded, dict) or embedded.get('film_run_id', run_id) != run_id
                or (embedded.get('project_key') or 'default') != (job.get('project_key') or 'default')):
            raise ValueError('WRITING_POLICY_SNAPSHOT_MISMATCH')
        if embedded.get('writing_policy_digest') != candidate['writing_policy_digest']:
            # The compact sidecar is not a full rules response. Never relabel stale content.
            candidate.pop('content_rules')
    version = rules.get('version')
    if 'rules_version' in candidate and 'version' in rules:
        if (type(version) is not int or type(candidate['rules_version']) is not int
                or version < max(0, candidate['rules_version'])):
            raise ValueError('WRITING_POLICY_SNAPSHOT_MISMATCH')
        candidate['rules_version'] = version
    for key in ('quality91_review', 'story_review', 'story_receipt', 'writing_summary'):
        candidate.pop(key, None)
    candidate['writing_rebind97'] = dict(previous_digest=original.get('writing_policy_digest'),
                                         backup=backup(path, original), run_id=run_id)
    atomic(path, candidate)
    job.clear()
    job.update(candidate)


def retry_state(path, job):
    rejected = job.get('writing_rejected_drafts', [])
    if len(rejected) < 2:
        return 'normal'
    marker = job.get('writing_recheck97')
    if len(rejected) == 2 and isinstance(marker, dict) and marker.get('status') == 'passed':
        from quality91 import draft_sha256, sha256
        if (marker.get('run_id') == job.get('film_run_id')
                and marker.get('draft') == draft_sha256(job)
                and marker.get('review') == sha256(job.get('quality91_review'))):
            return 'passed'
    if (len(rejected) == 2 and 'writing_recheck97' not in job
            and job.get('writing_version') == '0.2' and job.get('writing_policy_revision') == '92'
            and len(set(rejected)) == 2 and all(re.fullmatch('[0-9a-f]{64}', d) for d in rejected)
            and recoverable(path, job)):
        return 'retry'
    return 'stopped'
