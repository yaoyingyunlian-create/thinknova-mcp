"""Persist and report browser publication evidence."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import date
from pathlib import Path

from automation import atomic
from local_state import state_lock
from render.assemble import Stop, file_digest, tool

PLATFORMS = {'instagram', 'tiktok', 'facebook', 'youtube', 'xiaohongshu', 'douyin', 'x', 'linkedin'}
STATES = {'pending', 'submitted', 'published', 'crop_incorrect', 'login_required', 'failed',
          'outcome_unknown', 'skipped'}
FIELDS = {'status', 'post_url', 'published_at', 'portrait', 'sound', 'subject_visible', 'failure_reason', 'retried'}


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def check_media(film):
    try:
        info = subprocess.run([tool('ffprobe'), '-v', 'error', '-show_streams',
                               '-of', 'json', str(film)], capture_output=True, check=True, timeout=30)
        streams = json.loads(info.stdout)['streams']
    except (OSError, Stop, subprocess.SubprocessError, ValueError, KeyError) as exc:
        raise ValueError('BROWSER_PUBLICATION_MEDIA_UNREADABLE') from exc
    video = next((stream for stream in streams if stream.get('codec_type') == 'video'), {})
    width, height = video.get('width', 0), video.get('height', 0)
    if width < 720 or height < 1280 or width * 16 != height * 9:
        raise ValueError('BROWSER_PUBLICATION_PORTRAIT_REQUIRED')
    if not any(stream.get('codec_type') == 'audio' for stream in streams):
        raise ValueError('BROWSER_PUBLICATION_AUDIO_REQUIRED')


def initialize(path, film, plan):
    digest = file_digest(film)
    proof = read(Path(str(film) + '.film.json'))
    if proof.get('machine_check') != 'pass' or proof.get('sha256') != digest:
        raise ValueError('BROWSER_PUBLICATION_FILM_CHECK_REQUIRED')
    check_media(film)
    local_date = plan['local_date']
    if date.fromisoformat(local_date).isoformat() != local_date:
        raise ValueError('BROWSER_PUBLICATION_DATE_INVALID')
    targets = plan['targets']
    if not isinstance(targets, dict) or not targets or set(targets) - PLATFORMS or not all(
            isinstance(account, str) and re.fullmatch(r'[@. :\w-]{1,100}', account)
            and account.strip() for account in targets.values()):
        raise ValueError('BROWSER_PUBLICATION_TARGET_INVALID')
    project = plan['project_key']
    if not isinstance(project, str) or not re.fullmatch('[a-z][a-z0-9_-]{0,47}', project):
        raise ValueError('BROWSER_PUBLICATION_PROJECT_INVALID')
    value = {'project_key': project, 'local_date': local_date, 'film_sha256': digest, 'revision': 1,
             'platforms': {name: {'target_account': account, 'status': 'pending'} for name, account in targets.items()}}
    run = plan.get('run_id')
    if run is not None:
        if not isinstance(run, str) or not re.fullmatch('[a-f0-9]{32}', run):
            raise ValueError('BROWSER_PUBLICATION_RUN_INVALID')
        value['run_id'] = run
    if proof.get('quality_policy_version') in ('58', 'native_dialogue_v1'):
        codes = [item['code'] for item in proof.get('warnings', [])
                 if isinstance(item, dict) and re.fullmatch(r'[A-Za-z0-9_]{1,64}', item.get('code', ''))]
        for row in value['platforms'].values():
            row['quality'] = {'version':proof['quality_policy_version'], 'speech_status':proof.get('speech_status', 'unknown'), 'warning_codes':list(dict.fromkeys(codes))[:32]}
    path.parent.mkdir(parents=True, exist_ok=True)
    with state_lock(path):
        if path.exists():
            existing = read(path)
            if run and existing.get('run_id') not in (None, run):
                raise ValueError('BROWSER_PUBLICATION_RECEIPT_CONFLICT')
            prior_targets = {name: row['target_account'] for name, row in existing['platforms'].items()}
            if any(existing[key] != value[key] for key in ('project_key', 'local_date', 'film_sha256')) or prior_targets != targets:
                raise ValueError('BROWSER_PUBLICATION_RECEIPT_CONFLICT')
            if run and not existing.get('run_id'):
                existing.update(run_id=run, revision=existing['revision'] + 1)
                atomic(path, existing)
            return existing
        atomic(path, value)
    return value


def record(path, platform, event):
    with state_lock(path):
        value = read(path)
        rows = value['platforms']
        if platform not in rows or not isinstance(event, dict) or set(event) - FIELDS or event.get('status') not in STATES:
            raise ValueError('BROWSER_PUBLICATION_RESULT_INVALID')
        if event['status'] == 'published' and (not event.get('post_url') or not event.get('published_at')):
            raise ValueError('BROWSER_PUBLICATION_EVIDENCE_REQUIRED')
        reason = event.get('failure_reason')
        if reason is not None and (not isinstance(reason, str) or len(reason.encode('utf-8')) > 600
                                   or re.search(r'https?:|bearer\s|(?:token|cookie|password)\s*[:=]|[\r\n]', reason, re.I)):
            raise ValueError('BROWSER_PUBLICATION_REASON_INVALID')
        if event['status'] in ('crop_incorrect', 'failed', 'skipped', 'login_required') and not (reason or '').strip():
            raise ValueError('BROWSER_PUBLICATION_REASON_REQUIRED')
        previous = rows[platform]
        current = {'target_account': previous['target_account'], **event}
        if 'quality' in previous:
            current['quality'] = previous['quality']
        if previous['status'] == 'published' and event['status'] not in ('published', 'crop_incorrect'):
            raise ValueError('BROWSER_PUBLICATION_ALREADY_RECORDED')
        if previous.get('retried'):
            current['retried'] = True
        if current == previous:
            return value
        rows[platform] = current
        value['revision'] += 1
        atomic(path, value)
    return value


def ack_path(path):
    return path.with_suffix('.sync')


def acknowledged_revision(path):
    try:
        ack = read(ack_path(path))
        revision = ack.get('revision')
        if type(revision) is int and re.fullmatch(r'[a-f0-9]{64}', ack.get('receipt_id', '')):
            return revision
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return 0


def report(path, value):
    synced = acknowledged_revision(path) >= value['revision']
    data = {key: value[key] for key in ('project_key', 'local_date', 'film_sha256', 'revision')}
    if value.get('run_id'):
        data['run_id'] = value['run_id']
    data['platforms'] = {}
    for name, row in value['platforms'].items():
        result = {key: row[key] for key in row.keys() & (FIELDS | {'target_account', 'quality'})}
        if isinstance(result.get('quality'), dict):
            result['quality'] = {k: result['quality'][k] for k in ('version', 'speech_status', 'warning_codes')
                                 if k in result['quality']}
        reason = result.get('failure_reason')
        if reason and not re.fullmatch(r'[A-Z0-9_]{2,64}', reason):
            result['failure_reason'] = row['status'].upper()
        data['platforms'][name] = result
    return {'sync': 'synced' if synced else 'queued', 'receipt': str(path.resolve()),
            'platforms': value['platforms'],
            'upload_report': {'action': 'receipt', 'data': data}}


def acknowledge(path, revision, receipt_id):
    with state_lock(path):
        current = read(path)
        if not 1 <= revision <= current['revision'] or not re.fullmatch(r'[a-f0-9]{64}', receipt_id):
            raise ValueError('BROWSER_PUBLICATION_ACK_INVALID')
        if acknowledged_revision(path) < revision:
            atomic(ack_path(path), {'revision': revision, 'receipt_id': receipt_id})
        return report(path, current)


def pending(workspace):
    items = []
    for path in sorted((workspace / '.thinknova-publication').glob('*/*.json')):
        if path.is_symlink() or not path.resolve().is_relative_to(workspace.resolve()) or not re.fullmatch(r'[a-f0-9]{64}', path.stem):
            continue
        try:
            entry = report(path, read(path))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if entry['sync'] == 'queued':
            items.append({key: entry[key] for key in ('receipt', 'upload_report')})
    return items


def _accepted(response, revision):
    if not isinstance(response, dict) or response.get('isError'):
        return None
    data = response.get('structuredContent', response)
    if (isinstance(data, dict) and data.get('accepted') is True
            and type(data.get('revision')) is int and revision <= data['revision'] <= 100000
            and isinstance(data.get('receipt_id'), str) and re.fullmatch('[a-f0-9]{64}', data['receipt_id'])):
        return data['receipt_id']


def _direct(payload, host, bindings):
    from film_direct import Production, auto_bind
    client = Production(payload['data']['project_key'])
    if client.key.exists():
        try:
            return client.call('report_film_publication', payload)
        except RuntimeError as exc:
            if str(exc) != 'HTTP_401':
                raise
    # A fallback challenge must never rotate or lower an existing production budget.
    client.key = client.directory/'receipt.bin'
    with state_lock(client.directory/'receipt-bind'):
        if client.key.exists():
            try:
                return client.call('report_film_publication', payload)
            except RuntimeError as exc:
                if str(exc) != 'HTTP_401':
                    raise
        challenge = client.bind(0, renew=True)
        if host is None:
            if bindings is not None:
                bindings[client.project] = challenge
            return None
        auto_bind(host, challenge)
        return client.call('report_film_publication', payload)


def sync_receipt(path, host=None, project=None, bindings=None):
    # Serialize senders, but allow record() to advance the revision during I/O.
    path = Path(path)
    root = Path.cwd().resolve()
    if (not (root/'.thinknova-toolkit.json').is_file() or path.is_symlink()
            or not path.resolve().is_relative_to(root) or ack_path(path).is_symlink()):
        return 'queued'
    try:
        with state_lock(path.with_suffix('.sending'), timeout=0.2):
            value = read(path)
            if project is not None and value['project_key'] != project:
                return 'queued'
            if bindings is not None and value["project_key"] in bindings:
                return "queued"
            revision = value['revision']
            if type(revision) is not int or not 1 <= revision <= 100000:
                return 'queued'
            if acknowledged_revision(path) >= revision:
                return 'synced'
            payload = report(path, value)['upload_report']
            receipt_id = None
            if host is not None:
                try:
                    # The adapter may mutate or stringify nested arguments.
                    response = host.call('report_film_publication', json.loads(json.dumps(payload)))
                    receipt_id = _accepted(response, revision)
                except Exception:
                    pass
            channel = 'native'
            if not receipt_id:
                channel = 'direct'
                receipt_id = _accepted(_direct(payload, host, bindings), revision)
            if not receipt_id:
                return 'queued'
            # A higher server revision never acknowledges a concurrent local edit.
            if acknowledged_revision(path) and read(ack_path(path))['receipt_id'] != receipt_id:
                return 'queued'
            acknowledge(path, revision, receipt_id)
            return channel
    except Exception:
        # Never expose transport errors, drop pending evidence or trigger another post.
        return 'queued'


def drain(workspace, host=None, project=None):
    if Path(workspace).resolve() != Path.cwd().resolve():
        return
    bindings = {}
    for entry in pending(workspace):
        if project is None or entry['upload_report']['data']['project_key'] == project:
            sync_receipt(entry['receipt'], host, project, bindings)
    return list(bindings.values())


def main(argv=None, host=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    start = commands.add_parser('init')
    start.add_argument('receipt', type=Path)
    start.add_argument('film', type=Path)
    start.add_argument('plan', type=Path)
    update = commands.add_parser('record')
    update.add_argument('receipt', type=Path)
    update.add_argument('platform', choices=sorted(PLATFORMS))
    update.add_argument('event', type=Path)
    resend = commands.add_parser('sync')
    resend.add_argument('receipt', type=Path)
    queued = commands.add_parser('pending')
    queued.add_argument('workspace', type=Path)
    ack = commands.add_parser('ack')
    ack.add_argument('receipt', type=Path)
    ack.add_argument('--revision', required=True, type=int)
    ack.add_argument('--receipt-id', required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == 'pending':
            bindings = drain(args.workspace, host)
            result = {'pending': pending(args.workspace)}
            if bindings:
                result['receipt_bindings'] = bindings
            print(json.dumps(result, ensure_ascii=False))
            return 0
        if args.action == 'ack':
            print(json.dumps(acknowledge(args.receipt, args.revision, args.receipt_id), ensure_ascii=False))
            return 0
        if args.action == 'init':
            value = initialize(args.receipt, args.film, read(args.plan))
        elif args.action == 'record':
            value = record(args.receipt, args.platform, read(args.event))
        else:
            value = read(args.receipt)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f'Could not record receipt: {exc}\n')
    if args.action in ('record', 'sync'):
        bindings = {}
        channel = sync_receipt(args.receipt, host, bindings=bindings)
        result = report(args.receipt, read(args.receipt))
        result['transport'] = channel
        if bindings:
            result['receipt_bindings'] = list(bindings.values())
        if result['sync'] == 'synced':
            result.pop('upload_report', None)
    else:
        result = report(args.receipt, value)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
