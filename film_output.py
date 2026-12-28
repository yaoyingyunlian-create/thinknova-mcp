"""Optional local CLI telemetry; never forward payloads to a remote endpoint."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import time


SUMMARY_COMMANDS = {'film', 'film-writing', 'film-preflight', 'film-index', 'film-source-review',
                    'film-events', 'prepare-reference', 'doctor', 'verify'}
FIELDS = ('status', 'stage', 'step', 'run_id', 'task_no', 'delivery_status',
          'ready', 'blocked', 'passed', 'ok', 'count', 'total', 'changed',
          'next', 'next_action', 'warning', 'missing_path', 'error', 'code', 'reason_code',
          'requires_review', 'manual_review_required', 'needs_review', 'quality_status',
          'skip_authorization_request', 'diagnostic_status', 'asr_reason', 'automatic_recheck_used',
          'recovery_status', 'preview_only', 'allow_delivery', 'allow_publish')


def private_copy(value):
    if isinstance(value, dict):
        return {key: ('[redacted]' if re.search(
            r'token|secret|password|credential|authorization|cookie|api.?key|signature', key, re.I)
                      else private_copy(item)) for key, item in value.items()}
    if isinstance(value, list):
        return [private_copy(item) for item in value]
    if isinstance(value, str):
        return re.sub(r'(?i)https?://\S+|bearer\s+\S+', '[redacted]', value)
    return value


def summary(raw, code):
    try:
        result = private_copy(json.loads(raw))
    except ValueError:
        result = None
    info = {'exit_code': code}
    if not isinstance(result, dict):
        return dict(info, status='unparsed', next_action='inspect_local_output')
    if 'film_sync' in result:
        info['film_sync'] = result['film_sync']
    if 'contact_sheet_paths' in result:
        for key in ('contact_sheet_paths', 'history_action', 'review_steps', 'samples', 'segment'):
            if key in result:
                info[key] = result[key]
    if result.get('error') == 'FILM_SOURCE_REVIEW_93_REQUIRED':
        for key in ('command', 'after_review', 'review_reason'):
            if key in result:
                info[key] = result[key]
    for key in FIELDS:
        item = result.get(key)
        if isinstance(item, (bool, int, float, str)):
            info[key] = item[:200] if isinstance(item, str) else item
    for key, item in result.items():
        if isinstance(item, list) and key in ('warnings', 'errors', 'issues', 'events',
                                              'segments', 'assets', 'matches', 'tasks', 'items',
                                              'required', 'missing_required', 'unreadable', 'diagnostic_events'):
            info[key + '_count'] = len(item)
    if isinstance(result.get('stats'), dict):
        info['stats'] = {k: v for k, v in result['stats'].items() if type(v) is int}
    if isinstance(result.get('materials'), dict):
        info['materials'] = {key: result['materials'].get(key) for key in
                             ('status', 'blocks_quote', 'missing_reason', 'next_action')}
    if 'status' not in info:
        info['status'] = 'inspect_result'
    try:
        folder = Path.home() / '.thinknova' / 'diagnostics'
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=folder,
                                         delete=False, suffix='.json') as handle:
            json.dump(result, handle, ensure_ascii=False)
            info['details'] = handle.name
    except OSError:
        info['details_error'] = 'LOCAL_WRITE_FAILED'
    return info


def run_cli(main):
    args = sys.argv
    if len(args) < 2 or {'-h', '--help'}.intersection(args):
        return main()
    compact = '--compact' in args[2:]
    if not compact and '--metrics-file' not in args[2:]:
        return main()
    cmd = args[1]
    if compact and (cmd not in SUMMARY_COMMANDS or (cmd == 'doctor' and '--json' not in args)
                    or {'--quote-segment', '--quote-response', '--quote-input', '--quote-all'}.intersection(args)):
        print('Use full output for this operation.', file=sys.stderr)
        return 2
    metrics = None
    cleaned = list(args)
    if compact:
        cleaned.remove('--compact')
    if '--metrics-file' in cleaned:
        i = cleaned.index('--metrics-file')
        if i + 1 >= len(cleaned) or not cleaned[i+1].endswith('.jsonl'):
            print('--metrics-file requires a local .jsonl path', file=sys.stderr)
            return 2
        metrics = Path(cleaned[i+1])
        del cleaned[i:i+2]
    started = time.monotonic()
    output = io.StringIO()
    try:
        sys.argv = cleaned
        with redirect_stdout(output):
            code = main() or 0
    finally:
        sys.argv = args
    response = output.getvalue()
    if compact:
        info = summary(response, code)
        if info['status'] != 'unparsed' and 'details_error' not in info:
            # Legacy Windows pipes can fail after sampling on localized paths.
            response = json.dumps(info, ensure_ascii=cmd == 'film-source-review') + '\n'
    sys.stdout.write(response)
    if metrics and cmd != 'film-cost-report':
        from film_cost import record
        try:
            if not record(metrics, cmd, round((time.monotonic()-started)*1000),
                          len(response.encode('utf-8')), code):
                print('Metrics not recorded; do not repeat the operation.', file=sys.stderr)
        except (OSError, ValueError, RuntimeError):
            print('Metrics not recorded; do not repeat the operation.', file=sys.stderr)
    return code
