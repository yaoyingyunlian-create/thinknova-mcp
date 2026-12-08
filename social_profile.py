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
        'replay': 'python .thinknova-run.py social-profile pending',
        'observe': 'Check each configured project publishing account in its signed-in browser profile. Skip signed-out or mismatched accounts independently.',
        'record': 'python .thinknova-run.py social-profile record PROJECT PLATFORM ACCOUNT PUBLIC_PROFILE_URL',
        'send': 'Call report_film_publication with each upload_report using existing MCP OAuth. Do not send these to report_film_events.',
        'ack': 'Only on accepted=true and matching observed_at: python .thinknova-run.py social-profile ack OBSERVATION_ID',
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

def patrol_events(acknowledged, limit):
    directory = Path.cwd() / '.thinknova-publication' / 'profile-outbox'
    if not directory.is_dir():
        return []
    with state_lock(directory / 'queue'):
        for key in acknowledged:
            if re.fullmatch(r'[a-f0-9]{64}', key):
                (directory / (key + '.json')).unlink(missing_ok=True)
        events = []
        for path in sorted(directory.glob('*.json'))[:limit]:
            item = json.loads(path.read_text(encoding='utf-8'))
            if item['observation_id'] == path.stem:
                events.append({'event_id': path.stem, 'profile_observation': item['upload_report']['data']})
        return events


def run(argv):
    parser = argparse.ArgumentParser(prog='toolkit.py social-profile')
    sub = parser.add_subparsers(dest='mode', required=True)
    record = sub.add_parser('record')
    record.add_argument('project')
    record.add_argument('platform', choices=ROUTES)
    record.add_argument('account')
    record.add_argument('url')
    sub.add_parser('pending')
    ack = sub.add_parser('ack')
    ack.add_argument('observation_id')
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
            key = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
            result = dict(observation_id=key, upload_report=dict(action='profile', data=data))
            atomic(directory / (key + '.json'), result)
        elif args.mode == 'ack':
            if not re.fullmatch(r'[a-f0-9]{64}', args.observation_id):
                raise ValueError('PUBLIC_PROFILE_ACK_INVALID')
            (directory / (args.observation_id + '.json')).unlink(missing_ok=True)
            result = {'acknowledged': args.observation_id}
        else:
            result = {'pending': [json.loads(p.read_text(encoding='utf-8')) for p in sorted(directory.glob('*.json'))]}
    print(json.dumps(result, ensure_ascii=False))
    return 0
