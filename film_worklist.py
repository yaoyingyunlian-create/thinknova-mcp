"""Read-only project worklist. A recommendation is never a spending permit."""
import argparse
import hashlib
import json
from cli_output95 import emit, poll_hint
import os
from pathlib import Path
import re
import stat

from film_handoff import STAGES, Blocked, check_job, digest, task_numbers
from film_recovery import PROJECT
from film_writing import check_ready
from draft_recovery97 import scoped_policy

SIDECARS = ('.film-state.json', '.film-handoff.json', '.rule-check.json')
LABELS = {'stopped': '已停稿', 'writing': '写稿中', 'ready': '已定稿待出片',
          'producing': '出片中', 'completed': '已完成', 'unknown': '状态不明'}
INVALID = (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError)


def require(condition):
    if not condition:
        raise ValueError('Invalid local evidence')


def regular(path, directory=False):
    info = path.lstat()
    if getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return False
    return stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1


def read(path):
    require(regular(path) and path.stat().st_size <= 16 * 1024 * 1024)
    raw = path.read_bytes()
    value = json.loads(raw.decode('utf-8-sig'))
    require(isinstance(value, dict))
    return value, raw


def sidecar(path, suffix):
    try:
        return read(path.with_name('.' + path.name + suffix))[0]
    except FileNotFoundError:
        return None


def local_media(base, name):
    # Do not probe absolute, network or traversal paths supplied by a JOB.
    relative = Path(name)
    if relative.anchor or '..' in relative.parts or not relative.parts:
        return False
    try:
        for folder in relative.parts[:-1]:
            base = base / folder
            if not regular(base, True):
                return False
        return regular(base / relative.name)
    except FileNotFoundError:
        return False


def default_binding(job, journal, rules):
    # Like film_writing.bind_snapshot, but never create a run or mutate hashed material.
    if not journal or journal.get('project_key', 'default') != 'default':
        return False
    run_id = journal['run_id']
    if not re.fullmatch('[a-f0-9]{32}', run_id) or job.get('film_run_id', run_id) != run_id:
        return False
    if rules is not None:
        scoped_policy(rules,'default',run_id,sidecar=True)
        return True
    embedded = job.get('content_rules') or {}
    return embedded.get('project_key') == 'default' and embedded.get('film_run_id') == run_id


def classify(path, job, raw, item, project, journal, rules):
    checkpoint = sidecar(path, '.film-handoff.json')
    run_id = job.get('film_run_id')
    if journal is not None:
        require(journal.get('run_id') and run_id in (None, journal['run_id']))
        run_id = journal['run_id']
    if run_id is not None:
        require(re.fullmatch('[a-f0-9]{32}', run_id))
    journal = journal or {}
    require(journal.get('project_key', project) == project)
    snapshot = None
    if rules is not None:
        scoped_policy(rules,project,run_id,sidecar=True)
        # The handoff checksum binds the original bytes, not normalized aliases.
        snapshot = rules.get('snapshot',rules)
    events = journal.get('events', [])
    require(isinstance(events, list))
    for event in events:
        require(event.get('project_key', project) == project and event.get('run_id', run_id) == run_id)
    rows = [job]
    for key in ('clips', 'segments'):
        require(isinstance(job.get(key, []), list))
        rows.extend(job.get(key, []))
    for row in rows:
        require(row.get('project_key', project) == project and row.get('film_run_id', run_id) == run_id)

    stage = None
    prior = []
    spent = 0
    if checkpoint is not None:
        require(checkpoint.pop('checksum') == digest(checkpoint))
        binding = checkpoint['binding']
        require(journal and binding['project_key'] == project and binding['run_id'] == run_id
                and binding['snapshot_sha256'] == digest(snapshot)
                and binding['rules_version'] == job.get('rules_version', binding['rules_version'])
                and (snapshot is None or snapshot['version'] == binding['rules_version'])
                and binding['revisions'] == {k: job[k] for k in ('script_rules_revision', 'film_rules_revision',
                                                               'quality_policy_revision') if k in job})
        stage, prior, spent = checkpoint['stage'], checkpoint['task_nos'], checkpoint['spent_credits']
        require(stage in STAGES and type(spent) is int and spent >= 0 and isinstance(prior, list))
    tasks = task_numbers(dict(job, project_key=project), journal, prior, [])
    item.update(run_id=run_id, task_nos=tasks)
    if journal.get('last_delivery_event_id'):
        require(re.fullmatch('[a-f0-9]{32}', journal['last_delivery_event_id']))
        return 'completed'
    if any((e.get('stage'), e.get('outcome'), e.get('code')) == ('delivery', 'passed', 'FILM_DELIVERED')
           for e in events):
        return 'completed'
    if checkpoint is not None:
        try:
            check_job(checkpoint, job, hashlib.sha256(raw).hexdigest())
        except Blocked as error:
            item['error'] = str(error)
            if item['error'] == 'JOB_CHANGED':
                item['changed_fields'] = error.fields
            return 'unknown'
    if tasks:
        return 'producing'
    if (spent or stage == 'generation' or journal.get('replacement')
            or any(e.get('stage') in ('generation', 'download') for e in events)
            or any(row.get(k) for row in rows for k in ('quote_id', 'quote_fingerprint', 'generation_quote',
                                                        'client_request_id', 'task_nos'))):
        item['verify_submission'] = True
        return 'unknown'
    if stage == 'assembly' or journal.get('operation') or journal.get('result') or any(
            row.get('file') and local_media(path.parent, row['file']) for row in rows):
        return 'producing'
    rejected = job.get('writing_rejected_drafts', [])
    require(isinstance(rejected, list))
    if job.get('writing_stopped') is True or job.get('draft_status') == 'stopped':
        return 'stopped'
    from quality_policy import ordinary_fiction
    if ordinary_fiction(job) and (job.get('clips') or job.get('segments')):
        return 'ready'
    from draft_recovery97 import retry_state
    retry = retry_state(path, job)
    if retry == 'stopped':
        return 'stopped'
    if retry == 'retry':
        item['next_action'] = 'recheck_original_draft_once'
        return 'writing'
    if stage == 'writing':
        return 'ready'
    if 'writing_version' in job or 'writing_steps' in job:
        try:
            check_ready(job)
        except ValueError:
            return 'writing'
        return 'ready'
    if any(key in job for key in ('writing_sources', 'shop_profile', 'writing_story', 'writing_choice')):
        return 'writing'
    return 'unknown'


def after_preflight(path, job, run_id):
    """Additional editorial votes never authorize a charge or reopen an accepted draft."""
    policy = dict(extra_script_review='advisory_only', repeat_review=False,
                  rewrite_for_opinion=False, retake_for_opinion=False, allow_charge=False,
                  reuse_originals_first=True)
    if any(job.get(k) for k in ('paused', 'automation_paused', 'writing_stopped')) or job.get('draft_status') == 'stopped':
        return dict(policy, next_action='paused')
    project = job.get('project_key') or 'default'
    item = {}
    try:
        raw = path.read_bytes()
        original = json.loads(raw.decode('utf-8-sig'))
        from store_storyboard import use_quoted_revision
        use_quoted_revision(original)
        require(original == job)
        journal = sidecar(path, '.film-state.json') or {}
        stage = classify(path, job, raw, item, project, journal or None, sidecar(path, '.rule-check.json'))
        require(not run_id or item.get('run_id') in (None, run_id))
        if stage == 'completed':
            return dict(policy, next_action='check_delivery_receipt')
        if item.get('error'):
            return dict(policy, next_action='film-resume')
        if stage == 'stopped':
            return dict(policy, next_action='paused')
        from film_direct import edit_job
        edit = path.with_name(path.stem + '.direct.json')
        clips = job.get('clips') or job.get('segments') or []
        if not path.name.endswith('.direct.json') and (edit.is_file() or edit.is_symlink()):
            require(regular(edit))
            _, saved = edit_job(path, job)
            clips = saved['clips']
        tasks = task_numbers(dict(project_key=project, clips=clips), {}, item.get('task_nos', []), [])
        files = [c.get('file') for c in clips if c.get('file')]
        if clips and len(files) == len(clips) and all(local_media(path.parent, f) for f in files):
            return dict(policy, next_action='resume_assembly')
        if tasks:
            return dict(policy, next_action='use_original_snapshot',
                        task_batches=[tasks[i:i+10] for i in range(0, len(tasks), 10)])
        if files or stage == 'producing' or item.get('verify_submission'):
            return dict(policy, next_action='verify_submission')
    except INVALID:
        return dict(policy, next_action='verify_submission')
    return policy


def fail_scan(error):
    raise error


def scan(root, project):
    for base, dirs, names in os.walk(root, onerror=fail_scan):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and regular(Path(base, d), True))
        marked = {name[1:-len(s)] for name in names for s in SIDECARS
                  if name.startswith('.') and name.endswith(s)}
        for name in sorted(names):
            if name.startswith('.') or not (name in marked or name.lower().endswith('.json')):
                continue
            path = Path(base, name)
            try:
                job, raw = read(path)
            except INVALID:
                continue  # Never disclose a path without an attributable project.
            legacy = project == 'default' and job.get('project_key') in (None, '')
            if not legacy and job.get('project_key') != project:
                continue
            if (name.lower() == 'rules.json' or job.get('source') == 'get_content_rules'
                    or 'effective_rules' in job or 'rule_sources' in job):
                continue
            if name not in marked and name.lower() != 'job.json' and not any(k in job for k in (
                    'writing_version', 'writing_steps', 'writing_sources', 'writing_stopped',
                    'writing_rejected_drafts', 'writing_story', 'clips', 'segments', 'task_no', 'task_id',
                    'generation_quote', 'quote_id', 'quote_fingerprint', 'film_profile',
                    'draft_status', 'writing_choice', 'client_request_id')):
                continue
            item = dict(job=path.relative_to(root).as_posix(), task_nos=[])
            bound = not legacy
            try:
                journal = sidecar(path, '.film-state.json')
                rules = sidecar(path, '.rule-check.json')
                if legacy:
                    bound = default_binding(job, journal, rules)
                    if not bound:
                        continue
                status = classify(path, job, raw, item, project, journal, rules)
                from production_day import resolve
                day,source = resolve(path,job)
                item.update(day=day.isoformat() if day else None,date_source=source)
            except INVALID:
                if not bound:
                    continue
                status = 'unknown'
            item.update(status=status, label=LABELS[status])
            yield item


def run(root, project_key, intent='continue'):
    root = Path(root).absolute()
    require(PROJECT.fullmatch(project_key) and intent in ('continue', 'new') and regular(root, True))
    items = list(scan(root, project_key))
    groups = ('producing', 'unknown', 'ready', 'writing')
    def priority(item):
        if item['status'] == 'producing' and item['task_nos']:
            return 0
        return groups.index(item['status']) + 1 if item['status'] in groups else 5

    items.sort(key=priority)
    candidates = []
    action = 'new_draft'
    if intent == 'continue' and items and priority(items[0]) < 5:
        candidates = [i for i in items if priority(i) == priority(items[0])]
        first = candidates[0]
        if len(candidates) > 1:
            action = 'choose_job'
        elif first.get('error'):
            action = 'film-resume'
        elif first['task_nos']:
            first['task_batches'] = [first['task_nos'][i:i+10] for i in range(0, len(first['task_nos']), 10)]
            action = 'get_tasks_status' if len(first['task_nos']) > 1 else 'get_task'
        else:
            action = {'producing': 'verify_existing_media', 'unknown': 'verify_submission',
                      'ready': 'film-preflight', 'writing': 'film-writing'}[first['status']]
    return dict(status='ok', project_key=project_key, intent=intent, items=items,
                candidates=[i['job'] for i in candidates], next_action=action,
                allow_new_draft=action == 'new_draft', allow_overwrite=False,
                allow_create=False, allow_charge=False, creates_task=False, reserves_credits=False)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='film-worklist', allow_abbrev=False)
    parser.add_argument('root', type=Path)
    parser.add_argument('--project-key', required=True)
    parser.add_argument('--intent', choices=('continue', 'new'), default='continue')
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code
    try:
        result = run(args.root, args.project_key, args.intent)
    except INVALID:
        emit(dict(status='blocked', error='FILM_WORKLIST_UNAVAILABLE',
                  allow_create=False, allow_charge=False, allow_overwrite=False))
        return 2
    if args.intent == 'continue':
        result['patrol_command'] = ['python','.thinknova-run.py','film-recover','.', '--project-key',args.project_key]
    if result['next_action'] in ('get_task', 'get_tasks_status'):
        result['poll_hint'] = poll_hint()
    emit(result)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
