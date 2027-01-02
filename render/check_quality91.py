"""Revision 91 only: fail-closed acoustic edits in source seconds."""
import math
import json
from decimal import Decimal
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace


ASR_ACTIONS = {
    'no_speech': 'Check the audio track and selected speech interval before continuing.',
    'component_missing': 'Restore faster-whisper and its local runtime dependencies.',
    'model_cache_missing': 'Restore the local faster-whisper small model cache.',
    'timeout': 'Check local CPU and memory, then retry the original audio.',
    'recognition_error': 'Check the local speech worker, audio decoder and speech language.',
    'timestamp_invalid': 'Verify ordered word timestamps against each source interval.',
    'confidence_invalid': 'Review word probabilities and speech confidence on the original audio.',
    'dialogue_mismatch': 'Listen to the original and compare the spoken lines with the approved dialogue.',
    'evidence_invalid': 'Recheck the original file, transcript digest, segment and mouth frames with film-source-review.',
}


def asr_reason(error):
    message = str(error)
    if 'SPEECH_AUDIO_MISSING' in message or 'empty word timestamps' in message:
        return 'no_speech'
    for reason in ASR_ACTIONS:
        if reason in message:
            return reason
    if isinstance(error, ImportError) or 'SPEECH_COMPONENT_MISSING' in message or 'ModuleNotFoundError:' in message:
        return 'component_missing'
    if isinstance(error, subprocess.TimeoutExpired) or 'SPEECH_WORKER_TIMEOUT' in message:
        return 'timeout'
    if 'timestamp' in message:
        return 'timestamp_invalid'
    if 'confidence' in message or 'unverified speech segment' in message:
        return 'confidence_invalid'
    return 'recognition_error'


def parse_silence(log, duration):
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('FILM_91_DETECTION_FAILED: invalid duration')
    intervals, opened = [], None
    for kind, value in re.findall(r'silence_(start|end):\s*(-?[\d.]+)', log):
        value = max(0.0, min(duration, float(value)))
        if kind == 'start':
            if opened is not None:
                raise ValueError('FILM_91_DETECTION_FAILED: overlapping silence events')
            opened = value
        else:
            if opened is None or value < opened:
                raise ValueError('FILM_91_DETECTION_FAILED: unpaired silence end')
            intervals.append((opened, value))
            opened = None
    # Some FFmpeg versions omit silence_end at EOF.
    if opened is not None:
        intervals.append((opened, duration))
    return intervals


def detect(ff, path, duration):
    try:
        result = subprocess.run([ff, '-nostdin', '-hide_banner', '-xerror', '-i', str(path),
                                 '-map', '0:a:0', '-af', 'silencedetect=noise=-35dB:d=0.15',
                                 '-f', 'null', '-'], capture_output=True, timeout=180)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError('FILM_91_DETECTION_FAILED: ' + str(exc)) from exc
    log = result.stderr.decode('utf-8', 'replace')
    if result.returncode or 'Audio:' not in log or 'time=' not in log:
        raise ValueError('FILM_91_DETECTION_FAILED: audio detection did not complete')
    return parse_silence(log, duration)


def unplanned_silence(intervals, planned, duration):
    if not isinstance(planned, list) or any(
            not isinstance(span, list) or len(span) != 2
            or not all(type(t) in (int, float) and math.isfinite(t) for t in span)
            or not 0 <= span[0] < span[1] <= duration + 0.3 for span in planned):
        raise ValueError('FILM_91_PROTECTION_INVALID: invalid planned silence')
    remaining = []
    for start, end in intervals:
        if start <= 0.05 and end >= duration - 0.05:
            raise ValueError('FILM_91_SILENCE_REMAINS: no audible track')
        for left, right in sorted(planned):
            if left >= end:
                break
            if left > start:
                remaining.append((start, left))
            start = max(start, right)
        if start < end:
            remaining.append((start, end))
    return remaining


def final_check(ff, path, duration, planned=None):
    intervals = detect(ff, path, duration)
    if any(end - start > 1.2 for start, end in unplanned_silence(intervals, [] if planned is None else planned, duration)):
        raise ValueError('FILM_91_SILENCE_REMAINS: final silence exceeds 1.2s (including edges and joins)')
    return intervals


def recognize91(path, language, ff, *, vad=True):
    # The legacy worker deliberately drops confidence fields. Keep its protocol
    # unchanged and isolate the confidence-preserving 91 worker here instead.
    result = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--asr-worker' if vad else '--asr-worker-no-vad'],
                            input=json.dumps([str(path), language, ff]), capture_output=True,
                            encoding='utf-8', errors='replace', timeout=180)
    if result.returncode:
        raise ValueError(asr_reason(result.stderr or ''))
    payload = json.loads(result.stdout)
    return [SimpleNamespace(text=segment['text'], no_speech_prob=segment['no_speech_prob'],
                            words=[SimpleNamespace(**word) for word in segment['words']])
            for segment in payload]


def _relative(seconds, offset):
    # Subtract decimal source times before comparing with clip-local ASR seconds.
    if not all(type(n) in (int, float) and math.isfinite(n) for n in (seconds, offset)):
        raise ValueError('timestamp_invalid')
    return float(Decimal(str(seconds)) - Decimal(str(offset)))


def transcript_segments(lines, offset):
    # Only actual word records can replace the confidence worker. Never divide a line into guessed words.
    segments = []
    for line in lines:
        if not isinstance(line.get('words'), list) or not line['words']:
            raise ValueError('timestamp_invalid')
        words = []
        for word in line['words']:
            if (not isinstance(word, dict) or not isinstance(word.get('word'), str) or not word['word'].strip()
                    or any(type(word.get(k)) not in (float, int) for k in ('start', 'end'))
                    or not line['start'] <= word['start'] < word['end'] <= line['end']):
                raise ValueError('timestamp_invalid')
            words.append(SimpleNamespace(word=word['word'], start=_relative(word['start'], offset),
                                         end=_relative(word['end'], offset), probability=word.get('probability')))
        segments.append(SimpleNamespace(text=line['text'], words=words, no_speech_prob=line.get('no_speech_prob')))
    return segments


def speech_windows(path, duration, ff, language, *, aligned=False, warnings=None, clip=None,
                   transcript=None, offset=0):
    def validate(segments, warnings):
        words = [word for segment in segments for word in (segment.words or []) if word.word.strip()]
        if not words:
            raise ValueError('empty word timestamps')
        for number, segment in enumerate(segments, 1):
            silence = getattr(segment, 'no_speech_prob', None)
            if segment.text.strip() and not any(w.word.strip() for w in segment.words or []):
                raise ValueError('empty word timestamps')
            if segment.text.strip() and (type(silence) not in (int, float) or not 0 <= silence <= 0.5):
                raise ValueError(f'unverified speech segment {number}')
        low = []
        for index, word in enumerate(words):
            start, end = getattr(word, 'start', None), getattr(word, 'end', None)
            confidence = getattr(word, 'probability', None)
            if (not all(type(n) in (int, float) and math.isfinite(n) for n in (start, end))
                    or not 0 <= start < min(end, duration) or end > duration + 0.05
                    or (index and start < words[index - 1].end - 0.001)):
                raise ValueError(f'invalid timestamp at word {index + 1}')
            if (type(confidence) not in (float, int) or not 0 <= confidence <= 1
                    or (confidence < 0.8 and not aligned)):
                raise ValueError(f'unverified confidence at word {index + 1}')
            if confidence < 0.8:
                low.append(index + 1)
        if transcript:
            from render.speech_review import normalize
            cursor = 0
            for line in transcript:
                start, end = _relative(line['start'], offset), _relative(line['end'], offset)
                if not 0 <= start < end <= duration + .001:
                    raise ValueError('timestamp_invalid')
                first = cursor
                while cursor < len(words) and words[cursor].start < end:
                    word = words[cursor]
                    if word.start < start or word.end > end:
                        raise ValueError('timestamp_invalid')
                    cursor += 1
                actual = normalize(''.join(w.word for w in words[first:cursor]))
                if not actual or actual != normalize(line['text']):
                    raise ValueError('dialogue_mismatch')
            if cursor != len(words):
                raise ValueError('dialogue_mismatch')
        if low and warnings is not None:
            warnings.append(dict(code='FILM_91_ASR_LOW_CONFIDENCE', severity='warning',
                                 clip=clip, words=low, message='Aligned low-confidence words protected from cuts.'))
        return [(w.start, min(duration, w.end)) for w in words]

    try:
        if transcript and any('words' in line for line in transcript):
            return validate(transcript_segments(transcript, offset), warnings)
        segments = recognize91(path, language, ff)
        try:
            return validate(segments, warnings)
        except ValueError as first:
            if asr_reason(first) != 'timestamp_invalid':
                raise
        # Retry the same audio once without VAD's time remapping. Never splice
        # passes, invent word boundaries or replace reviewed word evidence.
        from render.speech_review import normalize
        retry = recognize91(path, language, ff, vad=False)
        pending = []
        windows = validate(retry, pending)
        expected = normalize(''.join(s.text for s in segments))
        if not expected or any(
                normalize(''.join(s.text for s in batch)) != expected or
                normalize(''.join(w.word for s in batch for w in s.words or [])) != expected
                for batch in (segments, retry)):
            raise ValueError('dialogue_mismatch')
        if warnings is not None:
            warnings.extend(pending)
            warnings.append(dict(code='FILM_91_ASR_TIMESTAMP_REEXTRACTED', severity='warning',
                                 clip=clip, message='Word timing revalidated on the same audio without VAD.'))
        return windows
    except (RuntimeError, ImportError, OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError) as exc:
        detail = asr_reason(exc)
        if str(exc).startswith(('invalid timestamp at word ', 'unverified confidence at word ',
                                'unverified speech segment ', 'empty word timestamps')):
            detail = f'{exc}: {detail}'
        raise ValueError(f'FILM_91_ASR_UNVERIFIED: clip {clip}: {detail}') from exc


def protected_windows(clip, duration):
    """Action/explicit spans are source-bound, not whole-clip exemptions."""
    spans = list(clip.get('protected_intervals', []))
    offset = float(clip.get('start') or 0)
    if 'cutaway' in clip:
        cutaway = clip['cutaway']
        if (not isinstance(cutaway, dict) or not all(type(cutaway.get(key)) in (int, float)
                and math.isfinite(cutaway[key]) for key in ('at', 'dur'))
                or not 0 <= cutaway['at'] < cutaway['at'] + cutaway['dur'] <= duration):
            raise ValueError('FILM_91_PROTECTION_INVALID: cutaway interval')
        spans.append([offset + cutaway['at'], offset + cutaway['at'] + cutaway['dur']])
    if 'action_window' in clip:
        spans.append(clip['action_window'])
    for shot in clip.get('storyboard', []):
        if shot.get('necessary_action') is True or shot.get('protect_silence') is True:
            spans.append([shot['start_seconds'], shot['end_seconds']])
    # Existing product placement is an explicit visual interval as well.
    for overlay in clip.get('product_overlays', []):
        spans.append([overlay['start_seconds'], overlay['end_seconds']])
    result = []
    for span in spans:
        if (not isinstance(span, (list, tuple)) or len(span) != 2
                or not all(type(n) in (int, float) and math.isfinite(n) for n in span)
                or not 0 <= span[0] < span[1]):
            raise ValueError('FILM_91_PROTECTION_INVALID')
        start, end = max(0, span[0] - offset), min(duration, span[1] - offset)
        if start < end:
            result.append((start, end))
    return result


def long_pauses(intervals, boundaries, timeline):
    return [dict(timeline=timeline, start=a, end=b, seconds=round(b-a, 4),
                 clips=list(range(1 + sum(t <= a for t in boundaries), 2 + sum(t < b for t in boundaries))))
            for a, b in intervals if b - a > 1.2]


def plan_edits(intervals, duration, speech, protected, speed, *, pending=(), confirmed=()):
    if not speech:
        raise ValueError('FILM_91_ASR_UNVERIFIED: no reliable dialogue')
    groups = {'speech': speech, 'visual_action': protected,
              'pending_dialogue': pending, 'confirmed_dialogue': confirmed}
    barriers = sorted((max(0, a - 0.2), min(duration, b + 0.2), reason)
                      for reason, spans in groups.items() for a, b in spans)
    cuts, report = [], []
    for left, right in intervals:
        # Reserve less than half the final limit at each clip edge, so two
        # individually short edge pauses cannot become a long silent join.
        target = (0.45 if left < 0.05 or right >= duration - 0.05 else 1.0) * speed
        remaining = max(0.0, right - left - target)
        available = [(max(0.04, left + 0.04), min(duration - 0.04, right - 0.04))]
        reasons = set()
        for a, b, reason in barriers:
            if a < right and b > left:
                reasons.add(reason)
            available = [(x, y) for lo, hi in available for x, y in
                         ((lo, min(hi, a)), (max(lo, b), hi)) if y > x]
        removed = 0.0
        for a, b in available:
            take = min(remaining, b - a)
            if take > 0.001:
                cuts.append((a, a + take))
                removed += take
                remaining -= take
        report.append({'start': left, 'end': right, 'source_seconds': right - left,
                       'remaining_playback_seconds': (right - left - removed) / speed,
                       'reasons': sorted(reasons) if remaining > 0.001 else ['within_edit_target'],
                       'removed_seconds': removed, 'remaining_seconds': right - left - removed})
    return sorted(cuts), report


def asr_worker(vad=True):
    from speech_review import recognize_local
    path, language, ff = json.load(sys.stdin)
    segments, _ = recognize_local(path, 'small', language, ff, word_timestamps=True, vad_filter=vad)
    json.dump([{'text': segment.text, 'no_speech_prob': segment.no_speech_prob,
                'words': [{'word': word.word, 'start': word.start, 'end': word.end,
                           'probability': word.probability} for word in (segment.words or [])]}
               for segment in segments], sys.stdout)


if __name__ == '__main__' and sys.argv[1:] in (['--asr-worker'], ['--asr-worker-no-vad']):
    asr_worker(vad=sys.argv[1] == '--asr-worker')
