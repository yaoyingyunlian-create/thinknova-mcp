"""Offline, segment-bound get_balance requests and video cost estimates."""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

import automation
import film_handoff
import quality91


def _credits(value):
    return value if type(value) is int and value >= 0 else None


def _expiry(quote):
    values = [quote[k] for k in ('quote_expires_at', 'expires_at') if k in quote]
    if isinstance(quote.get('legacy_creation'), dict):
        values.append(quote['legacy_creation'].get('expires_at'))
    if not values:
        return None
    dates = []
    for value in values:
        if not isinstance(value, str):
            raise ValueError('MCP_QUOTE_EXPIRY_INVALID')
        try:
            date = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            raise ValueError('MCP_QUOTE_EXPIRY_INVALID') from None
        if date.tzinfo is None:
            raise ValueError('MCP_QUOTE_EXPIRY_INVALID')
        dates.append(date)
    return min(dates)


def _materials(job, path, args):
    # A copied checkpoint may lack the initialized lock that film-handoff normally leaves.
    checkpoint = path.with_name('.' + path.name + '.film-handoff.json')
    lock = checkpoint.with_name('.' + checkpoint.name + '.lock')
    if checkpoint.is_file() and (not lock.is_file() or not lock.stat().st_size):
        if 'reviewed_materials' in film_handoff.read(checkpoint):
            raise ValueError('HANDOFF_LOCK_UNAVAILABLE')
    return film_handoff.preflight_materials(job, path, args)


def _segment(job, path, field, inputs, responses, row):
    key = str(row['segment'])
    if field.get('recovery_only'):
        row.update(status='recovery_only')
        return
    warnings = []
    request = quality91.video_request(job, field, inputs.get(key, {}), warnings=warnings)
    if warnings:
        row['prompt_warnings'] = warnings
    args = request['quote_request']['arguments']
    materials = _materials(job, path, args)
    row['segment_materials'] = materials
    if materials['blocks_quote'] is not False:
        raise ValueError('FILM_MATERIAL_UNVERIFIED')
    row['get_balance'] = request
    if key not in responses:
        row.update(status='missing')
        return
    response = responses[key]
    if not isinstance(response, dict) or response.get('isError'):
        raise ValueError('MCP_QUOTE_INVALID_RESPONSE')
    data = response.get('structuredContent', response)
    if not isinstance(data, dict):
        raise ValueError('MCP_QUOTE_INVALID_RESPONSE')
    quote = data.get('generation_quote', data)
    amount = automation.verify_generation_quote('animate_image', args, quote,
                                                 require_duration=True, guided=True)
    expiry = _expiry(quote)
    row['quote_check'] = dict(segment=row['segment'], estimated_credits=amount,
                              expires_at=expiry.isoformat() if expiry else None)
    if expiry is None:
        row.update(status='expiry_unknown')
    elif expiry <= datetime.now(timezone.utc):
        row.update(status='expired')
    else:
        row.update(status='verified', estimated_credits=amount)


def batch(job, job_path, fields, inputs, responses):
    """Only verified, unexpired quotes count. Recovery segments are never requoted."""
    job = deepcopy(job)  # versioned video_request may bind policy defaults
    clips = job.get('segments', job.get('clips'))
    if (not isinstance(clips, list) or not clips or not isinstance(fields, list)
            or len(fields) != len(clips) or not isinstance(inputs, dict) or not isinstance(responses, dict)):
        raise ValueError('FILM_QUOTE_BATCH_INVALID')
    path = Path(job_path).resolve()
    rows = []
    for i, (clip, field) in enumerate(zip(clips, fields), 1):
        row = dict(segment=i, status='blocked', charged_credits=_credits(clip.get('charged_credits')),
                   estimated_credits=None)
        rows.append(row)
        try:
            if type(field.get('film_segment_number')) is not int or field['film_segment_number'] != i:
                raise ValueError('FILM_QUOTE_SEGMENT_INVALID')
            _segment(job, path, field, inputs, responses, row)
        except (ValueError, RuntimeError, OSError, TypeError, KeyError, IndexError, AttributeError, OverflowError) as exc:
            row['error'] = str(exc) if isinstance(exc, (ValueError, RuntimeError)) else 'FILM_QUOTE_INPUT_INVALID'

    states = {row['status'] for row in rows}
    subtotal = sum(row['estimated_credits'] for row in rows if row['status'] == 'verified')
    complete = states <= {'verified', 'recovery_only'}
    spent = _credits(job.get('spent_credits'))
    if 'spent_credits' not in job:
        charges = [row['charged_credits'] for row in rows if row['status'] == 'recovery_only'
                   or 'charged_credits' in clips[row['segment'] - 1]]
        if charges and None not in charges:
            spent = sum(charges)
    return dict(status='blocked' if 'blocked' in states else 'ready' if complete else 'needs_quote',
                segments=rows, spent_credits=spent, verified_subtotal_credits=subtotal,
                estimated_remaining_credits=subtotal if complete else None,
                creates_task=False, reserves_credits=False, allow_charge=False)
