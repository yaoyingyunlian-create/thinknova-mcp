"""Read-only local spoken-term audit. ASR agreement never certifies pronunciation."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache
from types import SimpleNamespace
from pathlib import Path


def normalize(text):
    return re.sub(r"[\W_]", "", text, flags=re.UNICODE).casefold()


@lru_cache(maxsize=1)
def caption_converter():
    try:
        from opencc import OpenCC
        return OpenCC('t2s').convert
    except ImportError:
        return str


def caption_chars(text):
    converted = caption_converter()(unicodedata.normalize('NFKC', text)).casefold()
    return [char for char in converted if unicodedata.category(char)[0] in 'LN']


def caption_match(expected, actual):
    try:
        from pypinyin import Style, lazy_pinyin
    except ImportError:
        expected_keys, actual_keys = expected, actual
    else:
        expected_keys, actual_keys = (
            lazy_pinyin(''.join(chars), style=Style.TONE3, errors=list) for chars in (expected, actual)
        )
    return SequenceMatcher(None, expected_keys, actual_keys, autojunk=False)


def caption_agreement(expected, actual):
    return caption_match(caption_chars(expected), caption_chars(actual)).ratio()


UNIT_DIGIT = {
    **{word: str(index) for index, word in enumerate(
        ('zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine'))},
    'oh': '0', **dict(zip('零一二三四五六七八九', '0123456789')), '〇': '0', '两': '2', '兩': '2',
}
DIGIT_TOKEN = r'(?:[0-9零〇一二两兩三四五六七八九]|\b(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)\b)'
UNIT_PREFIX = r'(?:\#|\bunit(?:\s+number)?\b|单位号|單位號|单元号|單元號)'
UNIT_PATTERN = re.compile(UNIT_PREFIX + r'\s*(' + DIGIT_TOKEN + r'\s*' + DIGIT_TOKEN
                          + r')\s*(?:[-–—]|dash|hyphen)?\s*(' + DIGIT_TOKEN + r'\s*'
                          + DIGIT_TOKEN + r')(?![0-9零〇一二两兩三四五六七八九]|\s*' + DIGIT_TOKEN + r')', re.I)
UNIT_EXPECTED = re.compile(r'^\s*#\s*([0-9]{2})\s*[-–—]\s*([0-9]{2})\s*$')


def unit_tokens(transcript):
    matches = UNIT_PATTERN.findall(unicodedata.normalize('NFKC', transcript))
    return sorted({'-'.join(''.join(UNIT_DIGIT.get(token.casefold(), token)
                                   for token in re.findall(DIGIT_TOKEN, group, re.I))
                            for group in match) for match in matches})


def evaluate(segments, required):
    transcript = "".join(segment['text'] for segment in segments)
    tokenized_transcript = " ".join(segment['text'] for segment in segments)
    normalized = normalize(transcript)
    units = unit_tokens(tokenized_transcript)
    checks = []
    for term in required:
        expected = UNIT_EXPECTED.fullmatch(unicodedata.normalize('NFKC', term))
        if expected:
            unit = '-'.join(expected.groups())
            state = ('matched' if units == [unit] else 'different_unit_transcribed' if len(units) == 1
                     else 'inconclusive')
            checks.append({'term': term, 'type': 'unit', 'result': state, 'observed_units': units})
        else:
            checks.append({'term': term, 'type': 'literal',
                           'result': 'matched' if normalize(term) in normalized else 'inconclusive'})
    missing = [check['term'] for check in checks if check['result'] != 'matched']
    different = any(check['result'] == 'different_unit_transcribed' for check in checks)
    action = ('check_only_the_conflicting_source_interval' if different else
              'record_advisory_and_continue_existing_handoff' if missing else 'continue_existing_handoff')
    return {'status': 'term_not_matched' if missing else 'term_matched',
            'missing_terms': missing, 'checks': checks, 'segments': segments,
            'pronunciation_verified': False, 'advisory_only': True, 'publication_blocking': False,
            'next_action': action}


def ensure_runtime(model_name='small'):
    import numpy
    from faster_whisper import WhisperModel
    return WhisperModel(model_name, device='cpu', compute_type='int8', local_files_only=True)


def decode_audio(path, ffmpeg=None, audio_window=None):
    import numpy as np
    import os
    ffmpeg = ffmpeg or os.getenv('FFMPEG') or 'ffmpeg'
    try:
        selection = ['-ss', str(audio_window[0]), '-t', str(audio_window[1])] if audio_window else []
        result = subprocess.run([ffmpeg, '-v', 'error', *selection, '-i', str(path), '-vn', '-ac', '1',
                                 '-ar', '16000', '-f', 'f32le', 'pipe:1'],
                                check=True, capture_output=True, timeout=120)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError('SPEECH_WORKER_TIMEOUT') from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError('SPEECH_DECODE_FAILED') from exc
    if not result.stdout:
        raise RuntimeError('SPEECH_AUDIO_MISSING')
    return np.frombuffer(result.stdout, dtype=np.float32).copy()


def recognize_local(path, model_name, language, ffmpeg=None, audio_window=None, **options):
    print("SPEECH_PHASE:model_load", file=sys.stderr, flush=True)
    try:
        model = ensure_runtime(model_name)
    except ImportError as exc:
        raise RuntimeError('SPEECH_COMPONENT_MISSING') from exc
    except Exception as exc:
        if isinstance(exc, FileNotFoundError) or type(exc).__name__ == 'LocalEntryNotFoundError':
            raise RuntimeError('SPEECH_MODEL_UNAVAILABLE: model_cache_missing') from exc
        raise RuntimeError('SPEECH_MODEL_UNAVAILABLE: prepare faster-whisper and the local model cache') from exc
    print("SPEECH_PHASE:audio_decode", file=sys.stderr, flush=True)
    audio = decode_audio(path, ffmpeg, audio_window) if audio_window else decode_audio(path, ffmpeg)
    print("SPEECH_PHASE:transcription", file=sys.stderr, flush=True)
    try:
        segments, info = model.transcribe(audio, language=language, **options)
        return list(segments), info
    except Exception as exc:
        raise RuntimeError('SPEECH_TRANSCRIPTION_FAILED: inspect audio and language settings') from exc


def recognize(path, model_name, language, ffmpeg=None, **options):
    payload = json.dumps([str(path), model_name, language, ffmpeg, options])
    try:
        run = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--worker'],
                             input=payload, capture_output=True, encoding='utf-8', errors='replace', timeout=150)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError('SPEECH_WORKER_TIMEOUT') from exc
    if run.returncode < 0 or run.returncode >= 128:
        phases = re.findall(r'^SPEECH_PHASE:(model_load|audio_decode|transcription)$', run.stderr, re.M)
        phase = phases[-1] if phases else 'startup'
        raise RuntimeError(f'SPEECH_WORKER_CRASH: {phase}, exit code {run.returncode}')
    try:
        result = json.loads(run.stdout)
    except ValueError as exc:
        raise RuntimeError(f'SPEECH_WORKER_FAILED: exit code {run.returncode}') from exc
    if run.returncode:
        raise RuntimeError(result.get('error', 'SPEECH_WORKER_FAILED'))
    segments = []
    for segment in result['segments']:
        segment['words'] = [SimpleNamespace(**word) for word in segment['words']]
        segments.append(SimpleNamespace(**segment))
    return segments, SimpleNamespace(language=result['language'])


def worker():
    path, model, language, ffmpeg, options = json.load(sys.stdin)
    try:
        segments, info = recognize_local(path, model, language, ffmpeg, **options)
        result = {'language': info.language, 'segments': [
            {'start': segment.start, 'end': segment.end, 'text': segment.text,
             'no_speech_prob': getattr(segment, 'no_speech_prob', None),
             'words': [{'start': word.start, 'end': word.end, 'word': word.word,
                        'probability': getattr(word, 'probability', None)}
                       for word in (segment.words or [])]}
            for segment in segments
        ]}
        code = 0
    except (RuntimeError, ImportError) as exc:
        result, code = {'error': str(exc)}, 2
    print(json.dumps(result))
    return code



def speech_intervals(segments, end=None):
    spans = []
    for segment in segments:
        if not segment.text.strip():
            continue
        times = segment.words or [segment]
        spans.extend((max(0, t.start), min(t.end, end) if end is not None else t.end)
                     for t in times if end is None or t.start < end)
    merged = []
    for start, stop in sorted(spans):
        if stop <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(stop, merged[-1][1]))
        else:
            merged.append((start, stop))
    return merged


def speech_pace(segments, language, end=None):
    spans = [segment for segment in segments if segment.text.strip() and (end is None or segment.start < end)]
    if not spans:
        raise RuntimeError('FILM_PACE_SPEECH_MISSING')
    language = (language or '').split('-')[0]
    if language not in ('zh', 'en'):
        raise RuntimeError('FILM_PACE_LANGUAGE_UNSUPPORTED')
    # With timestamps, exclude words belonging to any closing card.
    words = [word for segment in spans for word in (segment.words or [])
             if end is None or word.end <= end]
    text = ' '.join(word.word for word in words) if words else ' '.join(segment.text for segment in spans)
    count = (len(re.findall(r'[\u3400-\u9fff]', text)) if language == 'zh'
             else len(re.findall(r"[A-Za-z]+(?:['’][A-Za-z]+)?", text)))
    duration = sum(stop - start for start, stop in speech_intervals(spans, end))
    if count == 0 or duration <= 0:
        raise RuntimeError('FILM_PACE_SPEECH_MISSING')
    return count / duration


def pace_factor(rate, language):
    low, high, target = (4.0, 5.2, 4.6) if language == 'zh' else (2.6, 3.0, 2.8)
    return max(0.8, min(1.25, target / rate)) if not low <= rate <= high else 1.0



def transcribe(path, model_name='small', language='zh', window=None):
    offset = window[0] if window else 0
    options = {'audio_window': [offset, window[1] - offset]} if window else {}
    segments, _ = recognize(path, model_name, language, beam_size=5, **options)
    return [{'start': round(segment.start + offset, 2), 'end': round(segment.end + offset, 2),
             'text': segment.text} for segment in segments]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('media', type=Path)
    parser.add_argument('--required', action='append', required=True, help='Exact intended spoken term; repeat for several terms')
    parser.add_argument('--model', default='small')
    parser.add_argument('--lang', default='zh')
    parser.add_argument('--window', type=float, nargs=2, metavar=('START', 'END'), help='Audit only this source interval, in seconds')
    args = parser.parse_args()
    if args.window and (not all(map(math.isfinite, args.window)) or not 0 <= args.window[0] < args.window[1]):
        parser.error('--window requires finite source times with 0 <= START < END')
    if any(not normalize(term) for term in args.required): parser.error('required terms must contain letters or numbers')
    try:
        digest = hashlib.sha256(args.media.read_bytes()).hexdigest()
        report = evaluate(transcribe(args.media, args.model, args.lang, args.window), args.required)
        report['source_sha256'] = digest
        if args.window:
            report['source_window_seconds'] = args.window
        print(json.dumps(report,ensure_ascii=False))
        return 0
    except (Exception, SystemExit) as exc:
        print(json.dumps({'status':'not_checked','pronunciation_verified':False,'advisory_only':True,
                          'publication_blocking': False, 'error_code':'SPEECH_REVIEW_UNAVAILABLE','failure':type(exc).__name__,
                          'next_action':'Check FFmpeg, faster-whisper and its local model cache. No model is downloaded automatically.'}))
        return 3

if __name__ == '__main__': raise SystemExit(worker() if sys.argv[1:] == ['--worker'] else main())
