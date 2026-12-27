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
from local_state import state_lock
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
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=6) as response:
        value = json.loads(response.read(16384))
    if not isinstance(value, dict) or not isinstance(value.get('acknowledged'), list):
        raise ValueError('Invalid acknowledgement')
    return {e['event_id'] for e in events if e['event_id'] in value['acknowledged']}


def _backlog(root, current, path, diagnostics):
    # Keep only relative paths. Reopen original queues, never copy event payloads.
    from film_recovery import pending_events
    from automation import atomic
    index = path.with_suffix('.queue')
    names = json.loads(index.read_text(encoding='utf-8')) if index.exists() else []
    name = str(current.relative_to(root))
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
            continue
        if events:
            names.append(old)
            previous = (target, events)
            break
    if diagnostics:
        names.append(name)
    atomic(index, names)
    return previous


def drain(job, diagnostics, profiles):
    delivered = set()
    try:
        root = Path.cwd().resolve()
        if not Path(job).resolve().is_relative_to(root):
            return delivered, dict(status='outside_workspace')
        if not (root / '.thinknova-toolkit.json').is_file():
            return delivered, dict(status='unmanaged_workspace')
        key = hashlib.sha256(os.fsencode(root)).hexdigest()
        path = Path.home() / '.thinknova' / 'film-sync' / (key + '.bin')
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with state_lock(path, timeout=0.2):
            previous = _backlog(root, Path(job).resolve(), path, diagnostics)
            if not path.exists():
                return delivered, _bind(_new(path))
            state = secure_state.load(path)
            batches = [b for b in ([e for e in diagnostics if 'writing_evidence' not in e], profiles) if b]
            deferred = False
            expected = sum(map(len, batches))
            if previous:
                batches.append(previous[1])
            for batch in batches or [[]]:
                try:
                    ids = _post(state['secret'], batch)
                    if previous and batch is previous[1]:
                        from film_recovery import pending_events
                        if ids:
                            pending_events(previous[0], ids)
                        deferred |= len(ids) != len(batch)
                    else:
                        delivered.update(ids)
                except urllib.error.HTTPError as exc:
                    if exc.code == 401:
                        # Keep one pending challenge across concurrent patrols until the host binds it.
                        if state['active'] or time.time() - state.get('created', 0) > 600:
                            state = _new(path)
                        return delivered, _bind(state)
                    if exc.code in (400, 422):
                        deferred = True
                        continue
                    raise
                if not state['active']:
                    state['active'] = True
                    secure_state.save(path, state)
            return delivered, dict(status='pending' if deferred or len(delivered) < expected else 'connected')
    except Exception:
        # Never echo a bearer, a request body, a path or a platform-specific exception.
        return delivered, dict(status='pending')
