"""Validation shared by preflight and rendering for revision 81."""

import math
import re
from quality_policy import EXP_SCRIPT, experimental_store

WRITING_SECONDS = (6, 7, 8, 9, 10, 15)


def writing_seconds(source):
    options = source.get('supported_options')
    if not isinstance(options, dict) or 'duration_seconds' not in options:
        return WRITING_SECONDS
    values = options['duration_seconds']
    if not isinstance(values, list):
        return ()
    return tuple(n for n in WRITING_SECONDS if any(type(v) is int and v == n for v in values))


def quoted92(clip):
    quote = clip.get('generation_quote')
    if not isinstance(quote, dict) or quote.get('writing_policy_revision') != '92':
        return False
    spec = quote.get('configured_video_specification') or quote.get('specification') or quote
    return (isinstance(spec, dict) and type(spec.get('duration_seconds')) is int
            and spec['duration_seconds'] == clip.get('duration_seconds', clip.get('planned_seconds')))



def _error(field, segment=None, shot=None):
    location = f' segment {segment}' if segment is not None else ''
    location += f' shot {shot}' if shot is not None else ''
    raise ValueError(f'FILM_81_{field.upper()}_INVALID:{location}')


def check_quote96(record, new, count):
    if record and (new or record.get('writing_review_revision') == '96'):
        if (not new or record.get('writing_review_revision') != '96'
                or record.get('writing_policy_revision') != '92'
                or type(record.get('film_segment_count')) is not int or record['film_segment_count'] != count):
            _error('quote_revision')


def use_quoted_revision(job):
    """A saved receipt can identify either the compatible or the storyboard contract."""
    experimental = experimental_store(job)
    if job.get('script_rules_revision') == 81:
        job['script_rules_revision'] = '81'
    clips = job.get('clips', job.get('segments'))
    if not isinstance(clips, list) or not clips:
        return
    records = [clip.get('generation_quote', {}) if isinstance(clip, dict) else {} for clip in clips]
    if any(not isinstance(record, dict) for record in records):
        _error('quote_revision')
    for record in records:
        check_quote96(record, job.get('writing_review_revision') == '96', len(clips))
        if record and ('writing_policy_revision' in job or 'writing_policy_revision' in record):
            if (record.get('writing_policy_revision') != '92' or job.get('writing_policy_revision') != '92'
                    or not job.get('writing_policy_digest') or record.get('writing_policy_digest') != job['writing_policy_digest']):
                _error('writing_policy')
        if record and experimental_store(record) != experimental:
            _error('quote_revision')
        if record and (job.get('film_form') == 'music_brand' or record.get('film_form') == 'music_brand'):
            if (job.get('film_form') != 'music_brand' or record.get('film_form') != 'music_brand'
                    or record.get('audio_mode') != 'natural_sound_local_music'):
                _error('quote_film_form')
    versions = [record['script_rules_revision'] for record in records if 'script_rules_revision' in record]
    if not versions:
        return
    if any(version not in ('64', '65', '81', EXP_SCRIPT) for version in versions) or len(set(versions)) != 1:
        _error('quote_revision')
    if len(versions) != len(clips) and job.get('script_rules_revision') != versions[0]:
        _error('quote_revision')
    job['script_rules_revision'] = versions[0]


def render_validation_clips(job):
    """Local render only. Never persist these defaults or feed them into a quote request."""
    clips = job.get('clips')
    if (job.get('writing_review_revision') != '96' or not isinstance(clips, list)
            or not any(isinstance(c, dict) and isinstance(q := c.get('generation_quote'), dict)
                       and q and not {'writing_review_revision', 'film_segment_count'} <= q.keys() for c in clips)):
        return clips
    from quality91 import writing96
    if (not writing96(job) or job.get('script_rules_revision') not in ('81', 81)
            or job.get('quality_policy_revision') != '91' or not 3 <= len(clips) <= 12
            or not job.get('project_key') or not job.get('film_run_id')):
        _error('quote_revision')
    segments = job.get('segments', clips)
    if not isinstance(segments, list) or len(segments) != len(clips):
        _error('quote_revision')
    result, tasks = [], set()
    draft = job.get('writing_draft_sha256')
    for i, clip in enumerate(clips, 1):
        segment = segments[i - 1]
        if not isinstance(clip, dict) or not isinstance(segment, dict):
            _error('quote_revision', i)
        task = clip.get('task_id', clip.get('task_no'))
        quote = clip.get('generation_quote', segment.get('generation_quote', {}))
        seconds = clip.get('duration_seconds', clip.get('planned_seconds',
                           segment.get('duration_seconds', segment.get('planned_seconds'))))
        if (not isinstance(task, str) or not task.strip() or task in tasks
                or not isinstance(clip.get('file'), str) or not clip['file'].strip()
                or type(seconds) is not int or seconds not in WRITING_SECONDS
                or not isinstance(quote, dict) or quote and not quoted92(
                    dict(generation_quote=quote, duration_seconds=seconds))):
            _error('quote_revision', i)
        tasks.add(task)
        saved = segment.get('generation_quote', {})
        if not isinstance(saved, dict) or any(saved[k] != quote[k] or type(saved[k]) is not type(quote[k])
                                              for k in saved.keys() & quote.keys()):
            _error('quote_revision', i)
        expected = dict(task_id=task, task_no=task, project_key=job['project_key'], film_run_id=job['film_run_id'],
                        script_rules_revision='81', quality_policy_revision='91', writing_policy_revision='92',
                        writing_policy_digest=job.get('writing_policy_digest'), writing_review_revision='96',
                        film_segment_number=i, film_segment_count=len(clips),
                        duration_seconds=seconds, planned_seconds=seconds)
        if 'film_form' in job:
            expected['film_form'] = job['film_form']
        for key in ('asset_id', 'quote_fingerprint', 'dialogue', 'storyboard'):
            if key in clip:
                expected[key] = clip[key]
        for source in (clip, quote, segment, saved):
            if 'writing_draft_sha256' in source:
                if draft is None:
                    draft = source['writing_draft_sha256']
                if not isinstance(draft, str) or not draft or draft != source['writing_draft_sha256']:
                    _error('quote_revision', i)
            for key in ('configured_video_specification', 'specification'):
                if key in source:
                    spec = source[key]
                    if (not isinstance(spec, dict) or 'duration_seconds' in spec and (
                            type(spec['duration_seconds']) is not int or spec['duration_seconds'] != seconds)):
                        _error('quote_revision', i)
            for key, value in expected.items():
                if key in source and (type(source[key]) is not type(value) or source[key] != value):
                    _error('quote_revision', i)
        if quote:
            quote = dict(quote)
            quote.setdefault('writing_review_revision', '96')
            quote.setdefault('film_segment_count', len(clips))
            clip = dict(clip, generation_quote=quote)
        result.append(clip)
    return result


def resolve_film_profile(job):
    clips = render_validation_clips(job)
    if clips is job.get('clips'):
        use_quoted_revision(job)
    else:
        validation = dict(job, clips=clips)
        use_quoted_revision(validation)
        job['script_rules_revision'] = validation['script_rules_revision']
    if job.get('script_rules_revision') in ('81', EXP_SCRIPT):
        if job.get('film_profile', 'store_v2') != 'store_v2':
            raise ValueError('FILM_81_PROFILE_CONFLICT: use store_v2 for the quoted revision')
        job.update(film=True, film_profile='store_v2')


def validate_segment(clip, segment, language, duration=15, *, experimental=False):
    flexible = clip.get('writing_policy_revision') == '92'
    shots = clip.get('storyboard')
    lines = clip.get('dialogue')
    if (clip.get('planned_seconds') != duration or not isinstance(shots, list) or not 1 <= len(shots) <= 15
            or not isinstance(lines, list) or not 1 <= len(lines) <= 15):
        _error('storyboard', segment)
    for line in lines:
        if not isinstance(line, dict) or any(not isinstance(line.get(k), str) or not line[k].strip()
                                            for k in ('speaker', 'text')):
            _error('dialogue', segment)
        if not flexible and not experimental and language == 'zh' and len(re.findall(r'[\u3400-\u9fff]', line['text'])) > 16:
            _error('dialogue', segment)
    cursor = 0
    next_line = 1
    for index, shot in enumerate(shots, 1):
        if not isinstance(shot, dict):
            _error('storyboard', segment, index)
        start, end = shot.get('start_seconds'), shot.get('end_seconds')
        ids = shot.get('dialogue_indexes')
        if (any(type(x) not in (int, float) or not math.isfinite(x) for x in (start, end))
                or abs(start - cursor) > 0.001 or not start < end <= duration
                or any(not isinstance(shot.get(k), str) or not shot[k].strip() or len(shot[k]) > 240
                       or re.search(r'[\x00-\x1f\x7f-\x9f]', shot[k]) for k in ('framing', 'action', 'sound'))
                or not isinstance(ids, list) or any(type(x) is not int for x in ids)
                or ids != list(range(next_line, next_line + len(ids)))
                or next_line + len(ids) > len(lines) + 1
                or (segment == index == 1 and not ids)):
            _error('storyboard', segment, index)
        next_line += len(ids)
        cursor = end
    if abs(cursor - duration) > 0.001 or next_line != len(lines) + 1:
        _error('storyboard', segment)
    if flexible:
        from store_film import check_dialogue_capacity
        check_dialogue_capacity(clip, segment, language, duration=duration, revision='92')
        return
    text = ' '.join(line['text'] for line in lines)
    cjk = len(re.findall(r'[\u3400-\u9fff]', text))
    if language in ('zh', 'en', None, '') or cjk:
        switches = sum(a['speaker'] != b['speaker'] for a, b in zip(lines, lines[1:]))
        words = len(re.findall(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)*", text))
        if cjk / 4.6 + words / 2.8 + switches * 0.25 + 0.4 > duration - 1:
            _error('dialogue_capacity', segment)


def validate_experimental_segment(clip, index, language):
    from story_plan import effective_line
    validate_segment(clip, index, language, duration=10, experimental=True)
    shots = clip['storyboard']
    lines = {effective_line(line['text']) for line in clip['dialogue']}
    pairs = {(effective_line(shot['framing']), effective_line(shot['action'])) for shot in shots}
    last_end = 0
    for shot in shots:
        for number in shot['dialogue_indexes']:
            line = clip['dialogue'][number - 1]
            if 'start_seconds' not in line and 'end_seconds' not in line:
                continue
            start, end = line.get('start_seconds'), line.get('end_seconds')
            if (any(type(value) not in (int, float) or not math.isfinite(value) for value in (start, end))
                    or not max(last_end, shot['start_seconds']) <= start < end <= shot['end_seconds']):
                _error('dialogue_timing', index)
            last_end = end
    if (len(lines - {''}) < 2 or len(shots) not in (2, 3) or len(pairs) != len(shots)
            or any(not framing or not action for framing, action in pairs)
            or type(clip['planned_seconds']) is not int or type(clip.get('duration_seconds', 10)) is not int
            or clip.get('duration_seconds', 10) != 10 or shots[-1]['end_seconds'] != 10
            or any(shot['start_seconds'] != (shots[i-1]['end_seconds'] if i else 0) for i, shot in enumerate(shots))):
        _error('storyboard', index)


def validate_film(clips, language, reversals, *, experimental=False):
    if not isinstance(clips, list) or not all(isinstance(c, dict) for c in clips):
        _error('segments')
    revisions = []
    for clip in clips:
        quote = clip.get('generation_quote')
        quoted = quote.get('writing_review_revision') if isinstance(quote, dict) else None
        revisions.append(clip.get('writing_review_revision', quoted))
        if isinstance(quote, dict):
            check_quote96(quote, revisions[-1] == '96', len(clips))
    new = '96' in revisions
    if new and (experimental or any(v != '96' for v in revisions)):
        _error('quote_revision')
    counts = range(5, 8) if experimental else range(3, 13) if new else (3, 4)
    if len(clips) not in counts:
        _error('segments')
    total = 0
    source_seconds = 0
    current = any(isinstance(c, dict) and c.get('writing_policy_revision') == '92' for c in clips)
    cast = set()
    last_dialogue_shot = 0
    for index, clip in enumerate(clips, 1):
        if not isinstance(clip, dict):
            _error('storyboard', index)
        if current or new:
            seconds = clip.get('duration_seconds', clip.get('planned_seconds'))
            if (experimental or clip.get('writing_policy_revision') != '92' or type(seconds) is not int
                    or not (seconds in WRITING_SECONDS or not new and quoted92(clip) and 10 <= seconds <= 15)):
                _error('duration', index)
            source_seconds += seconds
            if new:
                clip = dict(clip, writing_review_revision='96')
            validate_segment(clip, index, language, duration=seconds)
        elif experimental:
            validate_experimental_segment(clip, index, language)
        else:
            validate_segment(clip, index, language)
        cast.update(line['speaker'].strip().casefold() for line in clip['dialogue'])
        for shot in clip['storyboard']:
            total += 1
            if shot['dialogue_indexes']:
                last_dialogue_shot = total
    if new and source_seconds > 75:
        _error('duration')
    if new and len({c.get('location', '').strip().casefold() for c in clips if isinstance(c.get('location'), str)}) > 3:
        _error('locations')
    if len(cast) < 2 or new and len(cast) > 4:
        _error('cast')
    if experimental:
        validate_overlays(clips, duration=10)
    # Exp1 uses the existing ordered slots for three escalations and the product solution.
    if (not isinstance(reversals, list) or (len(reversals) != 4 if experimental or current else len(reversals) < 2) or any(
            not isinstance(item, dict) or type(item.get('shot')) is not int
            or not 1 <= item['shot'] < last_dialogue_shot
            or not isinstance(item.get('result'), str) or not item['result'].strip() for item in reversals)
            or sorted(set(item['shot'] for item in reversals)) != [item['shot'] for item in reversals]):
        _error('reversals')


def add_event_logo(job, report=None):
    event = job.get('event_promo')
    if event is None:
        return
    clips = job['clips']
    if not isinstance(event, dict) or (len(clips) != 3 and not (job.get('film_form') == 'music_brand' and len(clips) == 4)):
        _error('event_promo')
    if not event.get('logo_file'):
        return
    for clip, key, kind, width in ((clips[0], 'opening_review', 'detail', 180),
                                   (clips[-1], 'closing_review', 'closing', 360)):
        review = event.get(key)
        if review is None:
            if report is not None:
                report.append(dict(clip=1 if kind == 'detail' else len(clips), status='skipped',
                                   reason='placement_review_unavailable', placement=key))
            continue
        if not isinstance(review, dict):
            _error(key)
        overlay = dict(kind=kind, shape='original', file=event['logo_file'], width=width,
                       corner='top_right', start_seconds=review.get('start_seconds'),
                       end_seconds=review.get('end_seconds'), placement_review=review)
        overlays = clip.setdefault('product_overlays', [])
        if not isinstance(overlays, list):
            _error('overlay')
        if overlay not in overlays:
            overlays.append(overlay)


def validate_overlays(clips, *, duration=15):
    counts = {'detail': 0, 'closing': 0}
    for index, clip in enumerate(clips, 1):
        overlays = clip.get('product_overlays', [])
        if not isinstance(overlays, list):
            _error('overlay', index)
        for item in overlays:
            if not isinstance(item, dict):
                _error('overlay', index)
            start, end = item.get('start_seconds'), item.get('end_seconds')
            kind = item.get('kind')
            review = item.get('placement_review')
            if (kind not in ('detail', 'closing')
                    or (kind == 'closing' and index != len(clips))
                    or any(type(x) not in (int, float) or not math.isfinite(x) for x in (start, end))
                    or not 0 <= start < end <= (clip['planned_seconds'] if clip.get('writing_policy_revision') == '92' else duration)
                    or item.get('corner') not in ('top_left', 'top_right', 'bottom_left', 'bottom_right')
                    or type(item.get('width')) is not int or not 160 <= item['width'] <= 400
                    or item.get('shape') not in ('circle', 'rounded', 'original')
                    or not isinstance(item.get('file'), str) or not item['file'].strip()
                    or not isinstance(item.get('text', ''), str) or len(item.get('text', '')) > 32
                    or (review is not None and not isinstance(review, dict))):
                _error('overlay', index)
            counts[kind] += 1
    if counts['detail'] > 2 or counts['closing'] > 1:
        _error('overlay_count')


def select_topics(payload):
    """Use the caller's project-local date and editor-approved cards."""
    from datetime import date

    def day(value):
        if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            _error('topic_date')
        return date.fromisoformat(value)

    if not isinstance(payload, dict):
        _error('topics')
    today = day(payload.get('date'))
    cards = payload.get('cards', [])
    candidates = payload.get('candidates', [])
    previous = payload.get('previous') or {}
    if not isinstance(cards, list) or not isinstance(previous, dict) or not isinstance(candidates, list) or len(candidates) not in (0, 3):
        _error('topics')
    valid = {}
    seen = set()
    for card in cards:
        fields = ('id', 'summary', 'source', 'selling_point')
        if (not isinstance(card, dict) or card.get('category') not in ('peer', 'meme', 'public_news', 'local')
                or any(not isinstance(card.get(field), str) or not card[field].strip() for field in fields)
                or card['id'] in seen):
            _error('topic_card')
        seen.add(card['id'])
        published, expires = day(card.get('source_date')), day(card.get('expires_on'))
        if card.get('editorial_check') == 'pass' and published <= today <= expires:
            valid[card['id']] = card
    eligible = []
    for item in candidates:
        fields = ('audience', 'scene', 'concern', 'selling_point', 'opening', 'story')
        if (not isinstance(item, dict) or type(item.get('grid_cell')) is not int or not 1 <= item['grid_cell'] <= 9
                or any(not isinstance(item.get(field), str) or not item[field].strip() for field in fields)):
            _error('topic_candidate')
        if any(str(item[field]).strip().casefold() == str(previous.get(field, '')).strip().casefold()
               for field in ('grid_cell', 'scene', 'opening')):
            continue
        if item.get('card_id') is not None and not isinstance(item['card_id'], str):
            _error('topic_candidate')
        if item.get('card_id') not in valid:
            continue
        eligible.append(dict(item))
    last = payload.get('last_successful_refresh')
    last_day = day(last) if last else None
    if last_day and last_day > today:
        _error('topic_date')
    refresh_due = not valid or not last_day or (today - last_day).days >= 7
    return {'refresh_due': refresh_due, 'status': ('collect_topics' if not valid else 'ready' if eligible else 'revise_candidates'), 'selected': eligible[0] if eligible else None,
            'eligible': eligible, 'active_cards': list(valid.values())}
