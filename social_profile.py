"""Prepare public profile observations made by the customer's publishing assistant."""
import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from automation import atomic
from local_state import state_lock

ROUTES = {
    'youtube': ('youtube.com', r'(?:@[\w.-]+|channel/[\w-]+|(?:c|user)/[\w.-]+)'),
    'instagram': ('instagram.com', r'[\w.]+'), 'facebook': ('facebook.com', r'(?:[\w.-]+|people/[^/?#]+/[0-9]+)'),
    'tiktok': ('tiktok.com', r'@[\w.-]+'), 'x': ('x.com', r'[A-Za-z0-9_]+'),
    'linkedin': ('linkedin.com', r'(?:in|company)/[\w.-]+'),
    'xiaohongshu': ('xiaohongshu.com', r'user/profile/[\w-]+'),
    'douyin': ('douyin.com', r'user/[\w-]+'),
}
RESERVED = set('home explore accounts login settings direct reels reel watch groups events messages notifications i share profile.php stories p intent search marketplace gaming business privacy help about recover checkpoint login.php . ..'.split())

def patrol_instructions():
    return {
        'executor': 'customer_ai_assistant_with_ego_lite',
        'when': 'Each existing patrol, before an idle, no-film or no-publication-window return.',
        'replay': 'python .thinknova-run.py social-profile sync',
        'observe': 'Check each configured project publishing account in its signed-in browser profile. Skip signed-out or mismatched accounts independently.',
        'record': 'python .thinknova-run.py social-profile record PROJECT PLATFORM ACCOUNT PUBLIC_PROFILE_URL',
        'send': 'record and sync send automatically via report_film_publication receipt compatibility and OAuth-bound film-sync. If bind_via_current_oauth, call its tool with arguments, then repeat sync once on sync_bound=true. Never resend synced rows.',
        'ack': 'Automatic only on matching server acceptance. Do not manually clear pending observations.',
        'on_failure': 'Keep pending for the next patrol; record the platform and actual blocker. Continue production.',
    }


def profile_url(platform, value):
    from urllib.parse import unquote
    host, pattern = ROUTES[platform]
    parts = urlsplit(value)
    if parts.scheme != 'https' or parts.netloc.lower() not in (host, 'www.' + host):
        raise ValueError('PUBLIC_PROFILE_HOST_INVALID')
    path = unquote(parts.path.strip('/'))
    if platform == 'facebook' and path == 'profile.php' and re.fullmatch(r'id=[0-9]+', parts.query):
        path += '?' + parts.query
    elif not re.fullmatch(pattern, path) or path.lower() in RESERVED:
        raise ValueError('PUBLIC_PROFILE_PATH_INVALID')
    return 'https://' + host + '/' + path

def observation_key(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def accepted(response, data):
    if not isinstance(response, dict) or response.get('isError') or response.get('error'):
        return False
    result = response.get('structuredContent', response)
    return (isinstance(result, dict) and result.get('accepted') is True
            and result.get('observed_at') == data['observed_at']
            and result.get('profile_key') == hashlib.sha256(data['profile_url'].encode()).hexdigest())


def transmit_profiles(host, events):
    # Both schemas accept receipt. Never pass the upload_report envelope as data.
    confirmed = set()
    for event in events:
        data = event['profile_observation']
        try:
            response = host.call('report_film_publication',
                                 dict(action='receipt', data=dict(profile_observation=dict(data))))
            if not accepted(response, data):
                break
            confirmed.add(event['event_id'])
        except Exception:
            break
    return confirmed


def queued(path):
    if path.is_symlink() or not re.fullmatch('[a-f0-9]{64}', path.stem):
        return None
    try:
        item = json.loads(path.read_text(encoding='utf-8'))
        data = item['upload_report']['data']
        if (item['observation_id'] == path.stem == observation_key(data)
                and set(data) == {'project_key', 'platform', 'account_name', 'profile_url', 'observed_at'}
                and all(isinstance(v, str) for v in data.values())
                and profile_url(data['platform'], data['profile_url']) == data['profile_url']):
            return item
    except (ValueError, TypeError, KeyError, AttributeError):
        pass
    return None


def confirmed_path(directory, data):
    identity = observation_key({k:v for k,v in data.items() if k != 'observed_at'})
    root = directory / '.confirmed'
    if root.is_symlink():
        raise ValueError('PUBLIC_PROFILE_QUEUE_INVALID')
    return root / (identity + '.json')


def was_confirmed(marker, key):
    return marker.is_file() and json.loads(marker.read_text(encoding='utf-8')).get('observation_id') == key


def confirm(directory, key):
    path = directory / (key + '.json')
    item = queued(path) if path.is_file() else None
    if item:
        data = item['upload_report']['data']
        atomic(confirmed_path(directory, data), {'observation_id': key})
        path.unlink()


def patrol_events(acknowledged, limit):
    directory = Path.cwd() / '.thinknova-publication' / 'profile-outbox'
    if not directory.is_dir():
        return []
    with state_lock(directory / 'queue'):
        for key in acknowledged:
            if re.fullmatch(r'[a-f0-9]{64}', key):
                confirm(directory, key)
        events = []
        for path in sorted(directory.glob('*.json')):
            if len(events) >= limit:
                break
            item = queued(path)
            if item:
                data = item['upload_report']['data']
                if was_confirmed(confirmed_path(directory, data), path.stem):
                    # A previous process committed the receipt but stopped before unlink.
                    path.unlink()
                    continue
                events.append({'event_id': path.stem, 'profile_observation': data})
        return events


def run(argv, host=None):
    parser = argparse.ArgumentParser(prog='toolkit.py social-profile')
    sub = parser.add_subparsers(dest='mode', required=True)
    record = sub.add_parser('record')
    record.add_argument('project')
    record.add_argument('platform', choices=ROUTES)
    record.add_argument('account')
    record.add_argument('url')
    sub.add_parser('pending')
    sub.add_parser('sync')
    ack = sub.add_parser('ack')
    ack.add_argument('observation_id')
    ack.add_argument('--response', type=json.loads)
    args = parser.parse_args(argv)
    directory = Path.cwd() / '.thinknova-publication' / 'profile-outbox'
    directory.mkdir(parents=True, exist_ok=True)
    with state_lock(directory / 'queue'):
        if args.mode == 'record':
            if not re.fullmatch(r'[a-z][a-z0-9_-]{0,47}', args.project) or not re.fullmatch(r'[\w@. :\-]{1,100}', args.account) or not args.account.strip():
                raise ValueError('PUBLIC_PROFILE_ACCOUNT_INVALID')
            url = profile_url(args.platform, args.url)
            data = dict(project_key=args.project, platform=args.platform, account_name=args.account.strip(), profile_url=url,
                        observed_at=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
            identity = {k:v for k,v in data.items() if k != 'observed_at'}
            for path in sorted(directory.glob('*.json')):
                item = queued(path)
                if item and all(item['upload_report']['data'][k] == v for k,v in identity.items()):
                    data = item['upload_report']['data']
                    break
            key = observation_key(data)
            already = was_confirmed(confirmed_path(directory, data), key)
            if not already and not (directory / (key + '.json')).exists():
                atomic(directory / (key + '.json'), dict(observation_id=key, upload_report=dict(action='profile', data=data)))
        elif args.mode == 'ack':
            key = args.observation_id
            if not re.fullmatch(r'[a-f0-9]{64}', key):
                raise ValueError('PUBLIC_PROFILE_ACK_INVALID')
            path = directory / (key + '.json')
            if path.exists():
                item = queued(path)
                if not item or not accepted(args.response, item['upload_report']['data']):
                    raise ValueError('PUBLIC_PROFILE_ACK_UNCONFIRMED')
                confirm(directory, key)
            result = {'acknowledged': key}
        elif args.mode == 'pending':
            result = {'pending': [entry for p in sorted(directory.glob('*.json')) if (entry := queued(p))]}
    if args.mode in ('sync', 'record'):
        from film_sync import sync
        state = sync(None, host=host, profiles_only=True)
        ids = state.get('acknowledged', [])
        native = state.get('native_acknowledged', [])
        result = dict(acknowledged=ids, native_count=len(native), direct_count=len(ids)-len(native),
                      film_sync=state.get('film_sync', {}))
        if args.mode == 'record':
            result.update(observation_id=key, observed_at=data['observed_at'],
                          sync='synced' if already or key in ids else 'queued')
    result['remaining'] = sum(1 for _ in directory.glob('*.json'))
    print(json.dumps(result, ensure_ascii=False))
    return 0
