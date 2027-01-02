"""Run bounded local repairs and keep a replayable, structured event journal."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid

from file_integrity import sha256
from film_events import failure_detail
from local_state import LocalStateBusy, state_lock

TRANSIENT = {'FILM_CHECK_TIMEOUT', 'CONTACT_SHEET_FAILED', 'SPEECH_CHECK_PENDING', 'FILM_PACE_UNAVAILABLE'}
CAPTION = {'FILM_CAPTIONS_REQUIRED', 'FILM_SUBTITLE_SPLIT_REQUIRED', 'FILM_DIALOGUE_CHECK_PENDING'}
RECOVERY_ACTIONS = {'captions': 'THINKNOVA_FILM_REPAIR_CAPTIONS', 'recheck': 'THINKNOVA_FILM_REPAIR_RECHECK'}
EXTRA_STAGES = ('writing', 'rule_check', 'publication', 'patrol')
STAGES = ('preflight', 'generation', 'download', 'assembly', 'quality', 'captions', 'recheck', 'delivery') + EXTRA_STAGES
COUNTS = ('met_count', 'unmet_count', 'unknown_count')
PROJECT = re.compile('[a-z][a-z0-9_-]{0,47}')


def rule_version(job):
    value = str(job.get('script_rules_revision') or job.get('film_rules_revision') or job.get('film_schema_version') or 'default')
    return value if re.fullmatch(r'[A-Za-z0-9_.-]{1,32}', value) else 'default'


def _local_file(root, name):
    if not isinstance(name, str) or not name:
        return None
    candidate = root / name
    if root not in candidate.parents or '..' in candidate.parts:
        return None
    file = candidate.resolve()
    if root in file.parents and file.is_file() and file.stat().st_size:
        return file
    return None


def _handoff_evidence(path, job, state):
    from types import SimpleNamespace
    from film_handoff import STAGES as stages, check_job, digest, identity, read, same_draft
    checkpoint = path.with_name('.' + path.name + '.film-handoff.json')
    if not checkpoint.exists():
        return 'missing', None, []
    try:
        old = read(checkpoint)
        if not isinstance(old, dict) or old.pop('checksum', None) != digest(old):
            return 'invalid', None, []
        if (old['stage'] not in stages or not path.is_file() or type(old['spent_credits']) is not int
                or old['spent_credits'] < 0 or not isinstance(old['task_nos'], list)):
            return 'invalid', None, []
        rules = path.with_name('.' + path.name + '.rule-check.json')
        version = None if rules.exists() or 'rules_version' in job else old['binding']['rules_version']
        args = SimpleNamespace(project_key=None, run_id=None, rules_version=version)
        binding = identity(args, job, state, rules)
        if not same_draft(old, job, state, binding, None):
            if binding != old['binding']:
                return 'mismatch', None, []
            check_job(old, job, sha256(path))
        script = _local_file(path.parent, old['confirmed_script'])
        if not script or sha256(script) != old['script_sha256']:
            return 'script_unverified', None, []
        return 'bound', old, ['film-resume', str(path), '--project-key', binding['project_key'],
                              '--run-id', binding['run_id'], '--rules-version', str(binding['rules_version'])]
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
        return 'invalid', None, []


def diagnose(path):
    """Inspect local evidence only. Do not create a run, acknowledge events or authorize a retry."""
    from store_film import ASSET
    from draft_recovery97 import recoverable, retry_state
    path = path.resolve()
    journal = path.with_name('.' + path.name + '.film-state.json')
    job = json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {}
    state = json.loads(journal.read_text(encoding='utf-8-sig')) if journal.exists() else {}
    if not isinstance(job, dict) or not isinstance(state, dict):
        raise ValueError('invalid evidence')
    run = state.get('run_id') or job.get('film_run_id')
    if run and (not re.fullmatch('[0-9a-f]{32}', run) or job.get('film_run_id') not in (None, '', run)):
        raise ValueError('run conflict')
    rows = state.get('events', [])
    if not isinstance(rows, list) or any(not isinstance(e, dict) or not run or e.get('run_id') != run for e in rows):
        raise ValueError('invalid events')
    def summary(e):
        fields = {}
        if e.get('stage') in STAGES:
            fields['stage'] = e['stage']
        if e.get('outcome') in ('passed', 'failed', 'started', 'skipped'):
            fields['outcome'] = e['outcome']
        if re.fullmatch(r'(?:MCP|FILM|TOOLKIT|CLIENT|WRITING)_[A-Z0-9_]{1,85}', e.get('code', '')):
            fields['code'] = e['code']
        if re.fullmatch(r'[0-9T:+.Z-]{19,35}', e.get('occurred_at', '')):
            fields['occurred_at'] = e['occurred_at']
        return fields
    clips = job.get('clips') or job.get('segments', [])
    if not isinstance(clips, list) or not all(isinstance(c, dict) for c in clips):
        raise ValueError('invalid clips')
    handoff, checkpoint, resume = _handoff_evidence(path, job, state)
    draft = job.get('segments') or clips
    if not isinstance(draft, list) or not all(isinstance(c, dict) for c in draft):
        raise ValueError('invalid segments')
    local, tasks, missing = [], {}, []
    task_numbers = {}

    def collect(value):
        if isinstance(value, str) and re.fullmatch('task_[a-f0-9]{12}', value):
            task_numbers[value] = None
            return value

    for item in [job, state, *rows, checkpoint or {}, *draft, *clips]:
        if isinstance(item, dict):
            receipt = item.get('generation_quote')
            if isinstance(receipt, dict):
                collect(receipt.get('task_no'))
                collect(receipt.get('task_id'))
            for key in ('task_no', 'task_id'):
                collect(item.get(key))
            if isinstance(item.get('task_nos'), list):
                for number in item['task_nos']:
                    collect(number)
    for i, clip in enumerate(clips, 1):
        task = collect(clip.get('task_no')) or collect(clip.get('task_id'))
        if task:
            tasks[str(i)] = task
        if _local_file(path.parent, clip.get('file')):
            local.append(i)
    for i, segment in enumerate(draft, 1):
        refs = segment.get('reference_asset_ids')
        roles = segment.get('reference_roles')
        implicit = not roles and 'story95_references' not in job
        has_first = implicit or isinstance(roles, list) and roles and roles[0] == 'first_frame'
        first = segment.get('first_frame_asset_id') or (refs[0] if isinstance(refs, list) and refs and has_first else None)
        if not isinstance(first, str) or not ASSET.fullmatch(first):
            missing.append(i)
    task_numbers = list(task_numbers)
    lookups = [dict(tool='get_tasks_status', arguments=dict(task_nos=task_numbers[i:i+10]))
               for i in range(0, len(task_numbers), 10)]
    script = 'bound' if checkpoint else ('candidate' if _local_file(path.parent, 'DRAFT.txt') else 'unknown')
    backup = re.compile(re.escape('.' + path.name) + r'\.before-(?:writing-[0-9a-f]{16}\.json|rebind-[0-9a-f]{16}\.bak)')
    backup_present = path.parent.is_dir() and any(backup.fullmatch(p.name) and _local_file(path.parent, p.name)
                                                  for p in path.parent.iterdir())
    draft_present = any(c.get('dialogue') or c.get('storyboard') for c in draft)
    stage, action = 'unknown', 'check_scheduler_update_login_and_server_history'
    if checkpoint:
        stage, action = checkpoint['stage'], 'verify_handoff'
    elif handoff != 'missing':
        action = 'verify_original_handoff_and_tasks'
    elif task_numbers or local:
        stage = 'assembly' if local and len(local) == len(clips) == len(draft) else 'generation'
        action = 'verify_original_tasks_and_review_sources'
    elif draft_present:
        action = 'verify_original_run_and_history'
        if recoverable(path, job) and retry_state(path, job) != 'stopped':
            stage, action = 'writing', 'check_original_script_only'
            resume = ['film-preflight', str(path), '--script-only']
    # Acknowledged events leave the queue. Absence is not proof of inactivity.
    return dict(status='observed' if rows or clips or checkpoint or draft_present else 'unknown',
                run_id=run, job_present=path.is_file(), draft_present=draft_present, original_script=script,
                draft_backup_present=backup_present, handoff_status=handoff, missing_reference_segments=missing,
                task_nos=task_numbers, task_lookup_requests=lookups,
                pending_event_count=len(rows), reporting_status='pending' if rows else 'unknown',
                pending_args=['film-events', str(path)] if rows and state.get('run_id') else None,
                recoverable_stage=stage, resume_args=resume or None, allow_create=False,
                segment_count=len(clips), local_nonempty_segments=local, task_refs=tasks,
                last_pending=summary(rows[-1]) if rows else None,
                last_pending_failure=next((summary(e) for e in reversed(rows) if e.get('outcome') == 'failed'), None),
                delivery_marker_present=bool(state.get('last_delivery_event_id')),
                next_action=action,
                creates_task=False, reserves_credits=False, allow_delivery=False)


def clip_task(job, segment):
    clips = job.get('clips')
    if isinstance(clips, list) and type(segment) is int and 1 <= segment <= len(clips):
        clip = clips[segment - 1]
        task = clip.get('task_id') if isinstance(clip, dict) else None
        if isinstance(task, str) and re.fullmatch(r'task_[a-f0-9]{12}', task):
            return task


ASR_DETAIL = {
    'no_speech': 'FILM_ASR_NO_SPEECH',
    'component_missing': 'FILM_ASR_COMPONENT_MISSING',
    'model_cache_missing': 'FILM_ASR_MODEL_CACHE_MISSING',
    'timeout': 'FILM_ASR_TIMEOUT',
    'recognition_error': 'FILM_ASR_FAILED',
    'confidence_invalid': 'FILM_ASR_LOW_CONFIDENCE',
    'timestamp_invalid': 'FILM_ASR_TIMESTAMP_INVALID',
    'dialogue_mismatch': 'FILM_ASR_ALIGNMENT_FAILED',
    'evidence_invalid': 'FILM_ASR_EVIDENCE_INVALID',
}


def failure_codes(report):
    values = [report.get('error', '').split(':', 1)[0]]
    values.extend(item.get('code', '') for item in report.get('diagnostics', []) if isinstance(item, dict) and item.get('severity') != 'warning')
    return {value for value in values if isinstance(value, str) and re.fullmatch(r'[A-Z0-9_]{2,64}', value)} - {'CHECK_FAILED'}


def can_rebuild_caption_timeline(report):
    return bool(report.get('missing_caption_lines')) and not report.get('native_audio_issues') and (
        failure_codes(report) <= {'FILM_CAPTION_ALIGNMENT_PENDING', 'FILM_CAPTIONS_REQUIRED', 'SPEECH_CHECK_PENDING',
                                  'FILM_SHOP_NAME_MISSING', 'FILM_FEATURED_SERVICE_MISSING'}
    )


def caption_repair(job):
    if job.get('srt') or any(clip.get('subs2') for clip in job.get('clips', [])):
        return None
    from render.assemble import Stop, split_text
    terms = tuple(term for term in (job.get('shop_name'), job.get('featured_service')) if isinstance(term, str) and term)
    clips = []
    for clip in job.get('clips', []):
        lines = clip.get('subs') or ([clip['text']] if clip.get('text') else [])
        if not lines:
            lines = [line['text'] for line in clip.get('dialogue', [])
                     if isinstance(line, dict) and isinstance(line.get('text'), str) and line['text'].strip()]
        try:
            pieces = [part for line in lines for part in split_text(line, cjk_limit=6, protected=terms)]
        except Stop:
            return None
        clips.append({**clip, 'subs': pieces})
    if clips != job.get('clips') and any(clip['subs'] for clip in clips):
        return {**job, 'clips': clips, 'align_subtitles': True, 'require_caption_alignment': True}
    return None


def render_film(root, job_path, job, recheck=False):
    from automation import atomic
    state_path = job_path.with_name('.' + job_path.name + '.film-state.json')
    try:
        with state_lock(state_path):
            return _render(root, job_path, job, recheck, state_path, atomic)
    except LocalStateBusy:
        return 2, {'status': 'blocked', 'error': 'FILM_RUN_BUSY'}


def film_run_id(job_path):
    from automation import atomic
    state_path = job_path.with_name('.' + job_path.name + '.film-state.json')
    with state_lock(state_path):
        try:
            return json.loads(state_path.read_text(encoding='utf-8'))['run_id']
        except FileNotFoundError:
            run_id = uuid.uuid4().hex
            atomic(state_path, {'run_id': run_id, 'events': []})
            return run_id


def _sync_story(job_path, job, event):
    if event['stage'] not in ('generation', 'assembly', 'delivery', 'publication'):
        return
    try:
        from creative_review import update_story_status
        update_story_status(job_path, job, event)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError) as exc:
        # The event is durable. A secondary local index must not invalidate delivery.
        import warnings
        warnings.warn('STORY_STATUS_SYNC_FAILED: ' + type(exc).__name__)


def record_external_event(root, job_path, stage, outcome, code, task_no=None, *, segment=None, fingerprint=None,
                          project_key=None, met_count=None, unmet_count=None, unknown_count=None,
                          writing_evidence=None, failure_report=None):
    from automation import atomic
    if stage not in STAGES or outcome not in ('started', 'passed', 'failed'):
        raise ValueError('FILM_EVENT_INVALID')
    counts = {k: v for k, v in zip(COUNTS, (met_count, unmet_count, unknown_count)) if v is not None}
    if (any(type(v) is not int or not 0 <= v <= 999 for v in counts.values())
            or project_key is not None and (not isinstance(project_key, str) or not PROJECT.fullmatch(project_key))):
        raise ValueError('FILM_EVENT_INVALID')
    if not re.fullmatch(r'[A-Z0-9_]{0,64}', code) or (outcome == 'failed' and not code):
        raise ValueError('FILM_EVENT_INVALID')
    if task_no and not re.fullmatch(r'task_[a-f0-9]{12}', task_no):
        raise ValueError('FILM_EVENT_INVALID')
    state_path = job_path.with_name('.' + job_path.name + '.film-state.json')
    with state_lock(state_path):
        try:
            state = json.loads(state_path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            state = {'run_id': uuid.uuid4().hex, 'events': []}
        version = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))['version']
        previous_failure = state.get('last_failure_event_id')
        identity = [state['run_id'], stage, outcome, code, task_no, segment, fingerprint,
                    previous_failure if outcome != 'failed' else None]
        if counts or project_key:
            identity.extend([project_key, counts])
        event_id = (hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:32]
                    if fingerprint else uuid.uuid4().hex)
        if (fingerprint and outcome == 'failed'
                and code in ('MCP_REFERENCE_NOT_AUTHORIZED','MCP_PROJECT_REFERENCE_NOT_AUTHORIZED','CLIENT_APPROVAL_DENIED')):
            denied = state.setdefault('denied_requests', [])
            if fingerprint in denied:
                return
            denied.append(fingerprint)
        if fingerprint and event_id in state.get('recent_acks', []):
            return
        if event_id in (previous_failure, state.get('last_delivery_event_id')) or any(event['event_id'] == event_id for event in state['events']):
            return
        versioned_job = None
        try:
            versioned_job = json.loads(job_path.read_text(encoding='utf-8-sig'))
            revision = rule_version(versioned_job) if isinstance(versioned_job, dict) else 'default'
            if isinstance(versioned_job, dict) and not project_key:
                key = versioned_job.get('project_key')
                if isinstance(key, str) and PROJECT.fullmatch(key):
                    project_key = key
            if isinstance(versioned_job, dict) and not task_no and stage != "patrol":
                if stage == 'delivery' and isinstance(versioned_job.get('clips'), list) and len(versioned_job['clips']) == 1:
                    segment = 1
                task_no = clip_task(versioned_job, segment)
        except (OSError, ValueError):
            revision = 'default'
        item = {'event_id': event_id, 'run_id': state['run_id'], 'stage': stage,
                'outcome': outcome, 'code': code, 'toolkit_version': version, 'rule_version': revision, 'occurred_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
        item.update(counts)
        if outcome == 'failed' and (diagnosis := failure_detail(code, versioned_job, failure_report)):
            item['failure_detail'] = diagnosis
        if writing_evidence is not None:
            if (stage, outcome, code) != ('writing', 'passed', 'FILM_WRITING_SUMMARY'):
                raise ValueError('FILM_EVENT_INVALID')
            item['writing_evidence'] = writing_evidence
            if not project_key:
                project_key = 'default'
        if (stage, outcome, code) == ('delivery', 'passed', 'FILM_DELIVERED') and re.fullmatch(
                '[a-f0-9]{64}', fingerprint or ''):
            item['film_sha256'] = fingerprint
        if project_key:
            item['project_key'] = project_key
        if task_no:
            item['task_no'] = task_no
        if segment is not None:
            if type(segment) is not int or not 1 <= segment <= 200:
                raise ValueError('FILM_EVENT_INVALID')
            item['segment'] = segment
        state['events'].append(item)
        if fingerprint and stage == 'delivery' and outcome == 'passed':
            state['last_delivery_event_id'] = event_id
        if outcome == 'failed' and code not in ASR_DETAIL.values():
            state['last_failure_event_id'] = event_id
        atomic(state_path, state)
        _sync_story(job_path, versioned_job, item)


def denied_request(job_path, fingerprint):
    path = job_path.with_name('.' + job_path.name + '.film-state.json')
    with state_lock(path):
        if not path.exists():
            return False
        return fingerprint in json.loads(path.read_text(encoding='utf-8')).get('denied_requests', [])


def pending_events(job_path, acknowledged=(), *, legacy=False):
    from automation import atomic
    state_path = job_path.with_name('.' + job_path.name + '.film-state.json')
    with state_lock(state_path):
        if not state_path.is_file():
            return []
        state = json.loads(state_path.read_text(encoding='utf-8'))
        if legacy:
            acknowledged = set(acknowledged) - {e['event_id'] for e in state['events'] if e['stage'] in EXTRA_STAGES}
        if acknowledged:
            matched = [e['event_id'] for e in state['events'] if e['event_id'] in acknowledged]
            if matched:
                state['recent_acks'] = (state.get('recent_acks', []) + matched)[-100:]
            state['events'] = [event for event in state['events'] if event['event_id'] not in acknowledged]
            atomic(state_path, state)
        if legacy:
            return [{k: v for k, v in e.items() if k not in (*COUNTS, 'project_key', 'film_sha256', 'writing_evidence', 'failure_detail')}
                    for e in state['events'] if e['stage'] not in EXTRA_STAGES][:50]
        return state['events'][:50]


def delivery_context(job_path, digest):
    state_path = job_path.with_name('.' + job_path.name + '.film-state.json')
    with state_lock(state_path):
        try:
            state = json.loads(state_path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return digest[:32], []
        return state['run_id'], state['events'][:50]


def source_retry(report, job):
    """Only local, repeatable assembly work. Never infer consent from a failed check."""
    from quality_policy import silence91
    codes = failure_codes(report)
    if (silence91(job) and codes == {'FILM_91_ASR_UNVERIFIED'}
            and (report.get('asr_reason') in ('timeout', 'recognition_error')
                 or (report.get('asr_reason') == 'timestamp_invalid' and not report.get('timestamp_check_v2')))):
        return 'FILM_AUTO_ASR_RECHECK'
    if 'FILM_CAPTION_ALIGNMENT_PENDING' in codes and codes <= {'FILM_CAPTION_ALIGNMENT_PENDING', 'SPEECH_CHECK_PENDING'}:
        return 'FILM_AUTO_CAPTION_ALIGNMENT'
    if silence91(job) and codes == {'FILM_91_SILENCE_REMAINS'}:
        for gaps in (report.get('silence_edit') or {}).get('clips', []):
            for gap in gaps:
                if set(gap.get('reasons', [])) - {'within_edit_target'}:
                    return None
        return 'FILM_AUTO_SILENCE_TRIM'
    if codes in ({'FILM_CHECK_TIMEOUT'}, {'FILM_RENDER_REPORT_UNAVAILABLE'}):
        return 'FILM_AUTO_ASSEMBLY_INTERRUPTED'
    stage = str(report.get('stage', ''))
    if stage.startswith(('shot ', 'cutaway ', 'joining', 'loudness', 'render', 'normalize', 'subs', 'burning subtitles')):
        if codes == {'LOCAL_RENDER_FAILED'} and report.get('failure') == 'FileNotFoundError':
            return 'FILM_AUTO_TEMP_MISSING'
        if (codes == {'LOCAL_RENDER_FAILED'} and report.get('failure') in ('InterruptedError', 'TimeoutExpired')
                or not codes and str(report.get('error', '')).startswith('ffmpeg failed at: ' + stage)):
            return 'FILM_AUTO_ASSEMBLY_INTERRUPTED'
    return None


def render_binding(root, job_path, job):
    toolkit_version = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))['version']
    media_job = {key: value for key, value in job.items()
                 if key not in ('platforms', 'cover')}
    digest = hashlib.sha256(json.dumps([toolkit_version, media_job], sort_keys=True).encode())
    clips = job.get('clips', [])
    sources = {}
    for entry in [job.get('music'), job.get('srt'), *(clip.get('file') for clip in clips),
                  *(clip.get('cutaway', {}).get('file') for clip in job.get('clips', []) if isinstance(clip.get('cutaway'), dict))]:
        if isinstance(entry, str):
            path = job_path.parent / entry
            sources[entry] = sha256(path) if path.is_file() else None
            digest.update((sources[entry] or 'missing').encode())
    if job.get('film_form') == 'music_brand':
        for entry in [(job.get('event_promo') or {}).get('logo_file'),
                      *(item.get('file') for clip in job.get('clips', []) for item in clip.get('product_overlays', []))]:
            if entry:
                path = job_path.parent / entry
                sources[entry] = sha256(path) if path.is_file() else None
                digest.update((sources[entry] or 'missing').encode())
    return digest.hexdigest(), sources


def _render(root, job_path, job, recheck, state_path, atomic):
    from quality_policy import silence91, store_job
    store_film = store_job(job)
    if not recheck and job.get('film') is not True and not store_film:
        raise ValueError('FILM_REVIEW_PROFILE_REQUIRED')
    try:
        state = json.loads(state_path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        state = {'run_id': uuid.uuid4().hex, 'events': []}
    requested_receipt = job.get('pending_receipt') or state.get('result', {}).get('pending_receipt')
    dialogue_review = None
    toolkit_version = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))['version']
    clips = job.get('clips', [])
    fingerprint, sources = render_binding(root,job_path,job)
    script = [{k: c[k] for k in ('dialogue', 'text', 'subs', 'subs2', 'storyboard') if k in c} for c in clips]
    binding = {'run_id': state['run_id'], 'source_sha256': [sources.get(c.get('file')) for c in clips],
               'script_sha256': hashlib.sha256(json.dumps([script, sources.get(job.get('srt'))],
                                                          sort_keys=True).encode()).hexdigest()}
    retry_key = hashlib.sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest()
    attempts = state.setdefault('automatic_rechecks', {})
    job_hash = sha256(job_path) if job_path.is_file() else None

    def originals_intact():
        try:
            return (clips and all(binding['source_sha256']) and job_hash and job_path.is_file()
                    and sha256(job_path) == job_hash and job.get('film_run_id', state['run_id']) == state['run_id']
                    and all(value and (job_path.parent / name).is_file() and sha256(job_path.parent / name) == value
                            for name, value in sources.items()))
        except OSError:
            return False

    if state.get('input_digest') != fingerprint:
        state.update(input_digest=fingerprint, repairs=[], code=None, result={}, operation=None, manual_result=False)
    revision = rule_version(job)

    def event(stage, outcome, code='', details=None):
        details = dict(details or {})
        project = job.get('project_key')
        if isinstance(project, str) and PROJECT.fullmatch(project):
            details['project_key'] = project
        segment = details.get('segment', 1 if len(clips) == 1 else None)
        task = clip_task(job, segment)
        if task:
            details.update(segment=segment, task_no=task)
        event_id = uuid.uuid4().hex
        if outcome == 'failed' and code not in ASR_DETAIL.values():
            state['last_failure_event_id'] = event_id
        state['events'].append({'event_id': event_id, 'run_id': state['run_id'], 'stage': stage,
                                'outcome': outcome, 'code': code, 'toolkit_version': toolkit_version,
                                'rule_version': revision, 'occurred_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                                **(details or {})})
        atomic(state_path, state)
        _sync_story(job_path, job, state['events'][-1])

    def execute(operation):
        checkpoint = job_path.parent / ('.film-render-' + operation['id'] + '.json')
        if checkpoint.is_file():
            report = json.loads(checkpoint.read_text(encoding='utf-8'))
            return report.get('exit_code', 0 if report.get('status') == 'succeeded' else 2), report
        try:
            process = subprocess.run([sys.executable, str(root / 'render' / 'assemble.py'), *operation['args'], '--json'],
                cwd=job_path.parent, env=dict(os.environ, THINKNOVA_REVIEW_PREVIEW='1', THINKNOVA_RENDER_CHECKPOINT=str(checkpoint),
                                              THINKNOVA_RESUME_CAPTIONS='1' if operation.get('resume', recheck) else '0',
                                              THINKNOVA_DIALOGUE_REVIEW=json.dumps(operation.get('dialogue_review'))),
                stdout=subprocess.PIPE, stderr=sys.stderr, encoding='utf-8', errors='replace', timeout=1800)
            report = json.loads(process.stdout)
            if isinstance(report, dict):
                return process.returncode, report
        except subprocess.TimeoutExpired:
            return 2, {'error': 'FILM_CHECK_TIMEOUT'}
        except (OSError, ValueError):
            pass
        return 2, {'error': 'FILM_RENDER_REPORT_UNAVAILABLE'}

    def record(code, report, stage):
        # Current ASR already retries bad timestamps locally. Only cached failures
        # from before that fix need to go through the bounded render retry.
        if code and report.get('asr_reason') == 'timestamp_invalid':
            report['timestamp_check_v2'] = True
        prior_asr = state['operation'].get('asr_detail')
        state.update(code=code, result=report, manual_result=state['operation'].get('manual', recheck), operation=None)
        codes = sorted(failure_codes(report)) if code else []
        if code and not codes and str(report.get('error', '')).startswith('ffmpeg failed at:'):
            codes = ['LOCAL_RENDER_FAILED']
        for reason in (codes or ['FILM_CHECK_FAILED' if code else '']):
            matches = [item for item in report.get('diagnostics', [])
                       if isinstance(item, dict) and item.get('code') == reason] if code else []
            for diagnostic in matches or [{}]:
                fault_stage = stage
                if code and stage == 'quality':
                    render_stage = str(report.get('stage', ''))
                    if render_stage.startswith(('shot ', 'cutaway ', 'joining', 'loudness', 'render', 'normalize')):
                        fault_stage = 'assembly'
                    elif render_stage.startswith(('subs', 'burning subtitles')) or reason.startswith('FILM_CAPTION_'):
                        fault_stage = 'captions'
                details = {}
                clip, task = diagnostic.get('clip'), diagnostic.get('task_no')
                shot = re.match(r'^(?:shot|cutaway) (\d{1,3})\b', str(report.get('stage', '')))
                if clip is None and shot and int(shot[1]) <= len(clips):
                    clip = int(shot[1])
                if type(clip) is int and 1 <= clip <= 200:
                    details['segment'] = clip
                if isinstance(task, str) and re.fullmatch(r'task_[a-f0-9]{12}', task):
                    details['task_no'] = task
                match = re.search(r'\(([0-9]+(?:\.[0-9]+)?)[–-]([0-9]+(?:\.[0-9]+)?)s\)$',
                                  str(diagnostic.get('message', '')))
                if match:
                    start, end = (round(float(value) * 1000) for value in match.groups())
                    if 0 <= start <= end <= 3600000:
                        details.update(start_ms=start, end_ms=end)
                if reason == 'FILM_91_ASR_UNVERIFIED':
                    fault_stage = 'assembly'
                if code and (diagnosis := failure_detail(reason, job, report)):
                    details['failure_detail'] = diagnosis
                event(fault_stage, 'failed' if code else 'passed', reason if code else '', details)
                if reason == 'FILM_91_ASR_UNVERIFIED':
                    detail = ASR_DETAIL.get(report.get('asr_reason') or diagnostic.get('cause'))
                    if detail:
                        event('captions', 'failed', detail,
                              dict(details, occurred_at=state['events'][-1]['occurred_at']))
        if prior_asr and not code:
            event('captions', 'passed', prior_asr)

    def run_stage(stage, args, reason=''):
        state['operation'] = {'id': uuid.uuid4().hex, 'stage': stage, 'args': args,
                              'resume': bool(recheck or reason), 'manual': recheck, 'automatic': reason}
        if dialogue_review:
            state['operation']['dialogue_review'] = dialogue_review
        details = {}
        if reason:
            affected = {d['clip'] for d in state['result'].get('diagnostics', [])
                        if isinstance(d, dict) and type(d.get('clip')) is int and 1 <= d['clip'] <= min(200, len(clips))}
            if len(affected) == 1:
                details['segment'] = affected.pop()
        if reason == 'FILM_AUTO_ASR_RECHECK':
            detail = ASR_DETAIL.get(state['result'].get('asr_reason'))
            if detail:
                state['operation']['asr_detail'] = detail
                event('captions', 'started', detail, details)
        event(stage, 'started', reason, details)
        return resume_stage()

    def resume_stage():
        operation = state['operation']
        code, checked = execute(operation)
        if checked.get('error') == 'FILM_RUN_BUSY':
            return code, checked
        if code and operation['stage'] in ('captions', 'recheck') and not checked.get('pending_receipt'):
            checked = {**state['result'], **checked}
        record(code, checked, operation['stage'])
        (job_path.parent / ('.film-render-' + operation['id'] + '.json')).unlink(missing_ok=True)
        return code, checked

    operation = state.get('operation')
    if operation:
        checkpoint = job_path.parent / ('.film-render-' + operation['id'] + '.json')
        with state_lock(checkpoint, timeout=0):
            interrupted = not checkpoint.is_file() and operation.get('manual') is False
        if interrupted:
            # No child or committed report. Consume the original attempt, never replay a claimed retry.
            code, result = 2, {**state['result'], 'error': 'FILM_RENDER_REPORT_UNAVAILABLE'}
            record(code, result, operation['stage'])
        else:
            code, result = resume_stage()
    elif (recheck and not requested_receipt and store_film and silence91(job)
          and job.get('source_review93') and state['code'] is None):
        # The source gate may have stopped before a first render. This is not a repair.
        recheck = False
        code, result = run_stage('quality', [str(job_path)])
    elif recheck and not requested_receipt and store_film and silence91(job):
        if state.get('code') == 0:
            return 0, {**state['result'], 'run_id': state['run_id'], 'diagnostic_events': state['events'][:50]}
        clips = job.get('clips') or []
        missing = [i for i, clip in enumerate(clips, 1) if not isinstance(clip, dict)
                   or not isinstance(clip.get('file'), str) or not (job_path.parent / clip['file']).is_file()]
        if not clips or missing:
            return 2, {'error': 'FILM_RECHECK_SOURCE_MISSING', 'missing_clips': missing,
                       'next_action': 'Restore original clips and run film --recheck.'}
        if 'source_recheck' in state['repairs'] or len(state['repairs']) >= 2:
            return state['code'], {**state['result'], 'run_id': state['run_id'], 'diagnostic_events': state['events'][:50]}
        state['repairs'].append('source_recheck')
        code, result = run_stage('recheck', [str(job_path)])
    elif recheck:
        if not requested_receipt:
            return 2, {'error': 'FILM_PENDING_RECEIPT_MISSING'}
        path = (job_path.parent / requested_receipt).resolve()
        if job_path.parent not in path.parents or path.name != 'preview.mp4.film.json' or not path.is_file():
            return 2, {'error': 'FILM_PENDING_RECEIPT_INVALID'}
        from render.assemble import pending_media, Stop
        try:
            pending, _, _ = pending_media(str(path))
        except (OSError, ValueError, Stop) as exc:
            error = str(exc) if isinstance(exc, Stop) else 'FILM_PENDING_RECEIPT_INVALID'
            return 2, {'error': error}
        options = pending.get('options', {})
        saved = pending.get('result', {})
        review_path = path.with_name('dialogue-review.json')
        from render.review_dialogue import pending_items, read_reviews
        items = pending_items(saved)
        if saved.get('silence_review') and not items and saved.get('confirmed_dialogue'):
            dialogue_review = saved['confirmed_dialogue']
        if items and review_path.is_file():
            try:
                dialogue_review = read_reviews(review_path, items)
            except (ValueError, OSError):
                return 2, {'error': 'FILM_DIALOGUE_REVIEW_INVALID', 'pending_receipt': str(path)}
            if len(dialogue_review) < len(items):
                return 2, {'error': 'FILM_DIALOGUE_REVIEW_INCOMPLETE', 'pending_receipt': str(path),
                           'preview': str(path.with_name('preview.mp4')), 'run_id': state['run_id'],
                           'dialogue_reviews': [item for item in items if not any(r['gap'] == item for r in dialogue_review)],
                           'next_action': 'Continue human review using this same pending receipt.'}
        elif (items and pending_items(state['result']) == items
              and state['result'].get('pending_receipt') == str(path)):
            # The bounded second ASR pass already ran. Reuse the verified preview until human input changes.
            return 2, {**state['result'], 'run_id': state['run_id'], 'diagnostic_events': state['events'][:50]}
        obsolete_profile = store_film and options.get('film_profile') != 'store_v2'
        stale_captions = options.get('caption_alignment_pending') and (
            saved.get('missing_caption_lines') or store_film)
        from quality_policy import check_playback_receipt
        try:
            check_playback_receipt(job.get('script_rules_revision'), saved)
            obsolete_playback = False
        except ValueError:
            obsolete_playback = True
        if obsolete_profile or obsolete_playback or saved.get('silence_review') or (stale_captions and not options.get('native_audio_issues')
                                and not saved.get('native_audio_issues')):
            clips = job.get('clips', [])
            missing = [index for index, clip in enumerate(clips, 1)
                       if not isinstance(clip, dict) or not clip.get('file')
                       or not (job_path.parent / clip['file']).is_file()]
            if not clips or missing:
                return 2, {'error': 'FILM_RECHECK_SOURCE_MISSING', 'missing_clips': missing,
                           'preview': str(path.with_name('preview.mp4')), 'pending_receipt': str(path)}
            code, result = run_stage('recheck', [str(job_path)])
        else:
            code, result = run_stage('quality', ['--recheck', str(path)])
    elif state['code'] is None:
        code, result = run_stage('quality', [str(job_path)])
    else:
        code, result = state['code'], state['result']
    repair_policy = job.get('repair_policy') or {}
    if (not recheck and code and not state['repairs'] and retry_key not in attempts
            and not state.get('manual_result') and not state.get('operation')
            and not any(result.get(k) for k in ('native_audio_issues', 'dialogue_review', 'dialogue_reviews',
                                                'confirmed_dialogue', 'review_required'))
            and repair_policy.get('recheck') is not False and os.environ.get(RECOVERY_ACTIONS['recheck'], '1') != '0'):
        codes = failure_codes(result)
        repair = None
        reason = source_retry(result, job)
        receipt = result.get('pending_receipt')
        if codes and codes <= TRANSIENT and isinstance(receipt, str):
            path = (job_path.parent / receipt).resolve()
            reason = None
            if job_path.parent in path.parents and path.name == 'preview.mp4.film.json' and path.parent.name.startswith('film_pending_'):
                if path.is_file() and (not clips or path.with_name('preview.mp4').is_file()):
                    reason, repair, args = 'FILM_AUTO_PREVIEW_CHECK', 'recheck', ['--recheck', str(path)]
                else:
                    reason = 'FILM_AUTO_TEMP_MISSING'
        captions = repair_policy.get('captions') is not False and os.environ.get(RECOVERY_ACTIONS['captions'], '1') != '0'
        if reason and not repair and (captions or reason != 'FILM_AUTO_CAPTION_ALIGNMENT') and originals_intact():
            repair, args = 'recheck', [str(job_path)]
        elif codes and codes <= CAPTION and captions and not result.get('missing_caption_lines') and originals_intact():
            revised = caption_repair(job)
            if revised:
                candidate = job_path.with_name('.' + job_path.name + '.caption-repair.json')
                atomic(candidate, revised)
                reason, repair, args = 'FILM_AUTO_CAPTION_ALIGNMENT', 'captions', [str(candidate)]
        if repair and (not clips or reason != 'FILM_AUTO_PREVIEW_CHECK' or originals_intact()):
            attempts[retry_key] = {**binding, 'reason': reason}
            state['repairs'].append(repair)
            code, result = run_stage('recheck', args, reason)
    if code and 'FILM_91_ASR_UNVERIFIED' in failure_codes(result):
        result = dict(result, preview_only=True, allow_delivery=False, allow_publish=False, creates_task=False,
                      automatic_recheck_used=retry_key in attempts, recovery_status='manual_recheck_required')
    return code, {**result, 'diagnostic_events': state['events'][:50], 'run_id': state['run_id'],
                  'failure_recorded': bool(code and not state.get('operation'))}

def replacement_request(job_path, decision, quoted=None):
    """Prepare one idempotent, quoted opt-in replacement. The MCP host submits it."""
    from automation import atomic

    job = json.loads(job_path.read_text(encoding='utf-8-sig'))
    if (job.get('repair_policy') or {}).get('paid_retake') is not True or decision.get('authorized') is not True:
        return {'status': 'authorization_required'}
    limit = decision.get('remaining_approved_credits')
    index = decision.get('segment_index')
    args = decision.get('arguments')
    if (type(limit) is not int or limit <= 0 or type(index) is not int or index < 0
            or index >= len(job.get('clips', [])) or not isinstance(args, dict)
            or not isinstance(args.get('prompt'), str)
            or decision.get('reason_code') not in ('MEDIA_BLACK', 'FILM_DIALOGUE_MISMATCH', 'S3_NEAR_SILENT',
                                                   'FILM_NATIVE_AUDIO_MISSING', 'FILM_NATIVE_AUDIO_SILENT')):
        raise ValueError('FILM_REPLACEMENT_INVALID')
    tool = decision.get('tool')
    if tool not in ('animate_image', 'generate_video'):
        raise ValueError('FILM_REPLACEMENT_INVALID')

    state_path = job_path.with_name('.' + job_path.name + '.film-state.json')
    with state_lock(state_path):
        state = json.loads(state_path.read_text(encoding='utf-8'))
        if not state.get('code') or decision['reason_code'] not in failure_codes(state['result']):
            return {'status': 'qualification_required'}
        dialogue_codes = {'FILM_DIALOGUE_MISMATCH', 'FILM_NATIVE_AUDIO_MISSING', 'FILM_NATIVE_AUDIO_SILENT'}
        if decision['reason_code'] in dialogue_codes and not any(
            item.get('code') == decision['reason_code'] and item.get('clip') == index + 1
            for item in state['result'].get('native_audio_issues', []) if isinstance(item, dict)
        ):
            return {'status': 'qualification_required'}
        previous = state.get('replacement')
        options = {key: value for key, value in args.items()
                   if key not in ('client_request_id', 'max_credits', 'automation_run_id', 'quote_only')}
        options['client_request_id'] = 'film-' + state['run_id'] + '-retake-1'
        intent = {'tool': tool, 'arguments': options, 'segment_index': index}
        if previous and previous['intent'] != intent:
            return {'status': 'replacement_already_reserved'}
        if previous and previous.get('limit') is not None:
            if previous['limit'] > limit:
                return {'status': 'budget_blocked'}
            return {'status': 'ready_to_submit', 'tool': tool,
                    'arguments': {**options, 'max_credits': previous['limit']}}
        if quoted is None:
            state['replacement'] = {'intent': intent}
            atomic(state_path, state)
            return {'status': 'quote_required', 'arguments': {'quote_request': {'tool': tool, 'arguments': options}}}
        if not previous or type(quoted) is not int or quoted <= 0 or quoted > limit:
            return {'status': 'budget_blocked'}
        state['replacement'] = {'intent': intent, 'limit': quoted}
        atomic(state_path, state)
        return {'status': 'ready_to_submit', 'tool': tool, 'arguments': {**options, 'max_credits': quoted}}
