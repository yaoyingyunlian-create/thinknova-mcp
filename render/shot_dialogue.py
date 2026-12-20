"""Locate each approved line independently on the uncut source timeline."""
import hashlib
import json
from difflib import SequenceMatcher

from automation import atomic
from file_integrity import sha256
from local_state import state_lock
from render.speech_review import caption_chars, caption_match


def locate(lines, words, duration, critical_terms=()):
    actual, times = [], []
    for word in words:
        chars = caption_chars(word.word)
        if not chars or not 0 <= word.start < word.end <= duration + 0.05:
            continue
        step = (min(word.end, duration) - word.start) / len(chars)
        if step <= 0:
            continue
        actual.extend(chars)
        times.extend((word.start + i * step, word.start + (i + 1) * step) for i in range(len(chars)))
    rows = []
    for index, line in enumerate(lines, 1):
        text = line['text']
        expected = caption_chars(text)
        if len(expected) > 2 and expected[-1] in '了吧啊呢吗' and expected[-2] == '儿' and expected[-3] in '那这哪会点玩':
            del expected[-2]
        matcher = caption_match(expected, actual)
        target, source = matcher.a, matcher.b
        best = None
        ambiguous = False
        if target:
            candidates = []
            slack = min(3, len(target) // 4 + 1)
            for start in range(len(source)):
                for width in range(max(1, len(target) - slack), min(len(source) - start, len(target) + slack) + 1):
                    end = start + width
                    score = SequenceMatcher(None, target, source[start:end], autojunk=False).ratio()
                    if score >= (0.85 if len(target) >= 5 else 1):
                        candidates.append((score, start, end))
            if candidates:
                best = max(candidates)
                ambiguous = any(score >= best[0] - 0.05 and (end <= best[1] or start >= best[2])
                                for score, start, end in candidates)
        row = {'line': index, 'speaker': line.get('speaker'), 'text': text,
               'target_start': line.get('start_seconds'), 'target_end': line.get('end_seconds'),
               'source_start': None, 'source_end': None, 'confidence': round(best[0], 3) if best else None,
               'status': 'uncertain' if ambiguous else 'unmatched' if best is None else 'located', 'issues': []}
        if row['status'] == 'located':
            row.update(source_start=round(times[best[1]][0], 3), source_end=round(times[best[2]-1][1], 3))
            transcript = ''.join(actual[best[1]:best[2]])
            expected_digits = ''.join(char for char in expected if char.isdecimal())
            term_mismatch = any(term in ''.join(expected) and term not in transcript for term in critical_terms)
            if term_mismatch or (expected_digits and expected_digits != ''.join(char for char in transcript if char.isdecimal())):
                row['issues'].append('critical_text_uncertain')
            if isinstance(row['target_start'], (int, float)) and isinstance(row['target_end'], (int, float)):
                if row['source_start'] < row['target_start'] - 0.15 or row['source_end'] > row['target_end'] + 0.15:
                    row['issues'].append('outside_target_window')
        rows.append(row)
    located = sorted((row for row in rows if row['status'] == 'located'), key=lambda row: row['source_start'])
    overlapping = set()
    for first, second in zip(located, located[1:]):
        if second['source_start'] < first['source_end'] - 0.05:
            overlapping.update((first['line'], second['line']))
    for row in located:
        if row['line'] in overlapping:
            row.update(status='uncertain', source_start=None, source_end=None)
    return rows, [row['line'] for row in located if row['status'] == 'located']


def reviewed_source(job, base, index, verified, path, duration):
    """Consume only the bytes covered by source_review93.verify, never a script as ASR."""
    from pathlib import Path
    from source_review93 import digest

    if not verified:
        return None
    report = job['source_review93']
    row = report['clips'][index]
    check = row['checks']['audio_video_sync']
    if check.get('method') != 'local_transcript':
        return None
    clip = job['clips'][index]
    lines = clip['dialogue']
    raw = (Path(base) / check['transcript_file']).read_bytes()
    start = float(clip.get('start') or 0)
    end = start + float(clip.get('dur') or duration - start)
    if (digest(report) != verified or row['segment'] != index + 1
            or sha256(path) != row['source_sha256'] or row['task_id'] != clip.get('task_id', clip.get('task_no'))
            or hashlib.sha256(raw).hexdigest() != check['transcript_sha256']
            or abs(row['start'] - start) > .001 or abs(row['end'] - end) > .001
            or digest([dict(speaker=line['speaker'], text=line['text']) for line in lines]) != row['dialogue_sha256']):
        raise ValueError('evidence_invalid')
    actual = json.loads(raw.decode('utf-8-sig'))['lines']
    rows = [dict(line=n, speaker=line['speaker'], text=line['text'], status='located',
                 source_start=line['start'], source_end=line['end'], issues=[], confidence=None)
            for n, line in enumerate(actual, 1)]
    return dict(status='reported', timing_source='local_transcript', task_id=row['task_id'],
                source_sha256=row['source_sha256'], transcript_sha256=check['transcript_sha256'],
                script_sha256=hashlib.sha256(json.dumps(lines, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
                duration_seconds=duration, timeline='source', lines=rows,
                actual_order=list(range(1, len(rows) + 1)), out_of_order=False), actual


def inspect_source(path, lines, language, ffmpeg, duration, has_audio, cache, task_id, critical_terms=(), *, resume=False, offline=False):
    if offline:
        from render.speech_review import recognize
    else:
        from speech_recovery import recognize

    digest = sha256(path)
    script_digest = hashlib.sha256(json.dumps(lines, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if isinstance(critical_terms, str):
        critical_terms = [critical_terms]
    elif not isinstance(critical_terms, (list, tuple)):
        critical_terms = []
    terms = sorted({''.join(caption_chars(term)) for term in critical_terms if isinstance(term, str) and term.strip()} - {''})
    key = hashlib.sha256(json.dumps([digest, script_digest, language, task_id, terms]).encode()).hexdigest()
    cache.mkdir(parents=True, exist_ok=True)
    file = cache / (key + '.json')
    with state_lock(file):
        try:
            previous = json.loads(file.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            previous = {}
        if isinstance(previous, dict) and previous.get('status') == 'transcription_unavailable' and not resume:
            return previous
        if isinstance(previous, dict) and previous.get('status') in ('reported', 'missing_audio'):
            retry_missing = (resume and previous['status'] == 'reported' and not previous.get('retried_missing')
                             and any(row['status'] == 'unmatched' for row in previous['lines']))
            if not retry_missing:
                return previous
            result = recover_missing(path, lines, language, ffmpeg, duration, terms, previous, recognize)
            atomic(file, result)
            return result
        result = {'task_id': task_id, 'source_sha256': digest, 'script_sha256': script_digest,
                  'duration_seconds': duration, 'timeline': 'source',
                  'lines': locate(lines, [], duration, terms)[0], 'actual_order': []}
        if not has_audio:
            result['status'] = 'missing_audio'
        else:
            try:
                spans, _ = recognize(path, 'small', language, ffmpeg, word_timestamps=True, vad_filter=True)
                words = [word for span in spans for word in span.words or ()]
                rows, order = locate(lines, words, duration, terms)
                result.update(status='reported', lines=rows, actual_order=order, out_of_order=order != sorted(order),
                              raw_transcript=''.join(word.word for word in words))
            except (RuntimeError, ImportError, OSError) as error:
                result.update(status='transcription_unavailable', reason=str(error).split(':', 1)[0],
                              cause='model_cache_missing' if 'model_cache_missing' in str(error) else str(error).split(':', 1)[0])
        atomic(file, result)
        return result


def recover_missing(path, lines, language, ffmpeg, duration, terms, previous, recognize):
    from types import SimpleNamespace

    rows = [dict(row) for row in previous['lines']]
    # An inverted recording cannot be narrowed using the intended script order.
    if previous.get('out_of_order'):
        return {**previous, 'retried_missing': True}
    recovered = False
    for index, row in enumerate(rows):
        if row['status'] != 'unmatched':
            continue
        left = rows[index - 1] if index else None
        right = rows[index + 1] if index + 1 < len(rows) else None
        if (left and left['status'] != 'located') or (right and right['status'] != 'located'):
            continue
        begin = left['source_end'] if left else 0
        end = right['source_start'] if right else duration
        if end - begin < 0.25:
            continue
        try:
            spans, _ = recognize(path, 'small', language, ffmpeg, word_timestamps=True, vad_filter=False,
                                 audio_window=[begin, end - begin])
        except (RuntimeError, ImportError, OSError) as exc:
            # Save any lines recovered earlier and allow the failed intervals to resume.
            from render.check_quality91 import asr_reason
            return {**previous, 'lines': rows, 'retry_unavailable': True, 'cause': asr_reason(exc), 'actual_order':
                    [r['line'] for r in rows if r['status'] == 'located']}
        words = [SimpleNamespace(word=word.word, start=word.start + begin, end=word.end + begin)
                 for span in spans for word in span.words or ()]
        [match], _ = locate([lines[index]], words, duration, terms)
        if match['status'] == 'located' and begin <= match['source_start'] < match['source_end'] <= end:
            rows[index] = {**match, 'line': row['line']}
            recovered = True
    return {**{key: value for key, value in previous.items() if key not in ('retry_unavailable', 'cause')},
            'retried_missing': True, 'lines': rows,
            'actual_order': [row['line'] for row in rows if row['status'] == 'located'],
            'recovered_missing': recovered}


def protect_cut(clip, duration, report, *, require_complete=False):
    begin = float(clip.get('start') or 0)
    end = begin + float(clip.get('dur') or duration - begin)
    located = [row for row in report['lines'] if row['status'] == 'located']
    report['requested_cut'] = [begin, end]
    report['cut_dialogue_lines'] = [row['line'] for row in located
                                    if row['source_start'] < begin - 0.001 or row['source_end'] > end + 0.001]
    complete = bool(located) and len(located) == len(report['lines'])
    if report['cut_dialogue_lines'] and (complete or not require_complete) and 0 <= begin < end <= duration + 0.001:
        begin = max(0, min(begin, min(row['source_start'] for row in located) - 0.15))
        end = min(duration, max(end, max(row['source_end'] for row in located) + 0.15))
        clip.update(start=begin, dur=end - begin)
    action = clip.get('action_window')
    if (clip.get('trim_opening_dialogue') is True and complete
            and not report.get('out_of_order') and isinstance(action, list) and len(action) == 2
            and all(type(value) in (int, float) for value in action) and begin <= action[0] < action[1] <= end):
        new_begin = min(action[0], min(row['source_start'] for row in located) - 0.2)
        if new_begin > begin:
            begin = new_begin
            clip.update(start=begin, dur=end - begin)
    report['applied_cut'] = [begin, end]


def store_native_timing(report):
    """Expose only source-verified cues inside the selected clip, in clip-relative seconds."""
    offset, end = report['applied_cut']
    cues = {str(row['line'] - 1): [row['source_start'] - offset, row['source_end'] - offset]
            for row in report['lines'] if row['status'] == 'located'
            and offset <= row['source_start'] < row['source_end'] <= end + 0.001}
    missing = [row['line'] for row in report['lines'] if str(row['line'] - 1) not in cues]
    return {'task_id': report['task_id'], 'source_sha256': report['source_sha256'], 'cues': cues,
            'status': ('transcription_unavailable' if report['status'] == 'transcription_unavailable'
                       else 'timing_pending' if missing else 'aligned'),
            'missing_lines': missing, 'code': 'FILM_CAPTION_ALIGNMENT_PENDING' if missing else ''}
