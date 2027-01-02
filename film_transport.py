"""Reporting only. No access to the assistant's OAuth store or paid tools."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import time
import urllib.error
import urllib.request

from automation_client import BASE, NoRedirect
from local_state import LocalStateBusy, state_lock
import socket
import ssl
import secure_state


def _new(path):
    state = dict(secret='mfs_' + secrets.token_hex(32), active=False, created=time.time())
    secure_state.save(path, state)
    return state


def _bind(state):
    challenge = hashlib.sha256(state['secret'].encode('ascii')).hexdigest()
    return dict(status='bind_via_current_oauth', tool='report_film_events',
                arguments=dict(sync_challenge=challenge), then='repeat film-events for this JOB')


def _post(secret, events):
    body = json.dumps(dict(events=events), ensure_ascii=False, separators=(',', ':')).encode()
    req = urllib.request.Request(BASE + '/mcp/film-sync', data=body,
        headers={'Authorization': 'Bearer ' + secret, 'Content-Type': 'application/json'})
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=3) as response:
        value = json.loads(response.read(16384))
    if not isinstance(value, dict) or value.get('isError') or value.get('error') or not isinstance(value.get('acknowledged'), list):
        raise ValueError('Invalid acknowledgement')
    return {e['event_id'] for e in events if e['event_id'] in value['acknowledged']}


def _backlog(root, current, path, diagnostics):
    # Keep only relative paths. Reopen original queues, never copy event payloads.
    from film_recovery import pending_events
    from automation import atomic
    index = path.with_suffix('.queue')
    repaired = False
    try:
        names = json.loads(index.read_text(encoding='utf-8')) if index.exists() else []
        if not isinstance(names, list):
            raise ValueError('Invalid index')
    except ValueError:
        # Only the relative-path index is damaged. Keep it for inspection, never touch job evidence.
        index.rename(index.with_suffix('.invalid-%d' % time.time_ns()))
        repaired = True
        names = []
    name = str(current.relative_to(root)) if current else None
    skipped = 0
    names = [n for n in names if isinstance(n, str) and n != name]
    previous = None
    for _ in range(min(10, len(names))):
        old = names.pop(0)
        target = (root / old).resolve()
        if not target.is_relative_to(root) or target == root or not target.parent.is_dir():
            continue
        state_file = target.with_name('.' + target.name + '.film-state.json')
        if state_file.is_symlink() or not state_file.is_file():
            continue
        try:
            events = [e for e in pending_events(target) if 'writing_evidence' not in e]
        except (RuntimeError, OSError, ValueError, KeyError):
            names.append(old)
            skipped += 1
            continue
        if events:
            names.append(old)
            previous = (target, events)
            break
    if diagnostics and name:
        names.append(name)
    if names or index.exists():
        atomic(index, names)
    return previous, skipped, len(names) - int(name in names), repaired


def workspace_key():
    return hashlib.sha256(os.fsencode(Path.cwd().resolve())).hexdigest()


def enqueue_job(job):
    """Index the original patrol queue before sending via the project connection."""
    root = Path.cwd().resolve()
    if not (root/'.thinknova-toolkit.json').is_file():
        return
    path = Path.home()/'.thinknova'/'film-sync'/(workspace_key()+'.bin')
    index = path.with_suffix('.queue')
    name = str(Path(job).resolve().relative_to(root))
    from automation import atomic
    with state_lock(path, timeout=0.2):
        names = json.loads(index.read_text(encoding='utf-8')) if index.exists() else []
        if isinstance(names, list) and name not in names:
            atomic(index, names + [name])


def problem(exc, stage):
    if isinstance(exc, LocalStateBusy):
        code = 'SYNC_BUSY'
    elif isinstance(exc, urllib.error.HTTPError):
        code = 'HTTP_%d' % exc.code
    elif stage == 'send':
        err = getattr(exc, 'reason', exc)
        code = ('TLS_ERROR' if isinstance(err, ssl.SSLError) else
                'DNS_ERROR' if isinstance(err, socket.gaierror) else
                'TIMEOUT' if isinstance(err, TimeoutError) else
                'INVALID_ACK' if isinstance(err, ValueError) else 'NETWORK_ERROR')
    else:
        code = {'credential':'SECURE_STORAGE_UNAVAILABLE', 'index':'BACKLOG_INDEX_INVALID',
                'ack':'ACK_SAVE_FAILED'}.get(stage, 'LOCAL_QUEUE_UNAVAILABLE')
    return dict(status='pending', stage=stage, reason_code=code, retry='next_patrol')


def drain(job, diagnostics, profiles, *, profiles_only=False):
    from film_recovery import pending_events
    delivered = set()
    stage = 'workspace'
    info = {}
    try:
        root = Path.cwd().resolve()
        current = Path(job).resolve() if job is not None else None
        if current and not current.is_relative_to(root):
            return delivered, dict(status='outside_workspace')
        if not (root / '.thinknova-toolkit.json').is_file():
            return delivered, dict(status='unmanaged_workspace')
        path = Path.home() / '.thinknova' / 'film-sync' / (workspace_key() + '.bin')
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with state_lock(path, timeout=0.2):
            stage = 'index'
            eligible = [e for e in diagnostics if 'writing_evidence' not in e]
            previous, skipped, jobs, repaired = ((None, 0, 0, False) if profiles_only
                                                else _backlog(root, current, path, eligible))
            info = dict(history_jobs_at_scan=jobs, unreadable_jobs=skipped)
            if repaired:
                info['index_rebuilt_for_current_job'] = True
            batches = [('current', eligible), ('profile', profiles)]
            if previous:
                batches.append(('history', previous[1]))
            batches = [(source, batch) for source, batch in batches if batch]
            issue = dict(status='pending', stage='index', reason_code='HISTORY_UNREADABLE',
                         retry='next_patrol') if skipped else None
            if not batches:
                if diagnostics:
                    return delivered, dict(status='oauth_required', reason_code='WRITING_EVIDENCE_REQUIRES_OAUTH', **info)
                return delivered, dict(issue or dict(status='backlog' if jobs else 'idle'), **info)
            stage = 'credential'
            if not path.exists():
                return delivered, dict(_bind(_new(path)), reason_code='SYNC_BINDING_MISSING', **info)
            state = secure_state.load(path)
            # Isolate invalid rows only after an explicit rejection. Bound network work per pass.
            deadline = time.monotonic() + 4
            splits = 3
            seen = set()
            while batches:
                source, batch = batches.pop(0)
                info['source'] = source
                batch = list({e['event_id']: e for e in batch}.values())
                batch = [e for e in batch if e['event_id'] not in seen]
                if not batch:
                    continue
                if time.monotonic() >= deadline:
                    issue = dict(status='pending', stage='send', reason_code='SYNC_TIME_LIMIT', retry='next_patrol')
                    break
                stage = 'send'
                try:
                    ids = _post(state['secret'], batch)
                except urllib.error.HTTPError as exc:
                    if exc.code == 401:
                        stage = 'credential'
                        if state['active'] or time.time() - state.get('created', 0) > 600:
                            state = _new(path)
                        return delivered, dict(_bind(state), reason_code='HTTP_401', **info)
                    if exc.code not in (400, 422):
                        raise
                    if len(batch) > 1 and splits:
                        splits -= 1
                        mid = len(batch)//2
                        batches.extend([(source,batch[:mid]), (source,batch[mid:])])
                    else:
                        issue = dict(problem(exc, stage), source=source, missing_count=len(batch))
                    continue
                seen.update(ids)
                stage = 'ack'
                if source == 'history':
                    if ids:
                        pending_events(previous[0], ids)
                    info['history_acknowledged'] = len(ids)
                else:
                    delivered.update(ids)
                if len(ids) != len(batch):
                    issue = dict(status='pending', reason_code='PARTIAL_ACK', stage='ack', source=source,
                                 missing_count=len(batch)-len(ids), retry='next_patrol')
                if not state['active']:
                    stage = 'credential'
                    state['active'] = True
                    secure_state.save(path, state)
            info.pop('source', None)
            return delivered, {**info, **(issue or dict(status='connected'))}
    except Exception as exc:
        return delivered, {**info, **problem(exc, stage)}
