"""Local source samples and customer assistant attestations, never an automatic pass."""
import argparse
import bisect
import hashlib
import json
import math
import os
import secrets
from pathlib import Path
import subprocess
import tempfile

from file_integrity import sha256
from frame_sync import passthrough
from quality91 import source_clips, writing93

CHECKS = ('product_use', 'face_continuity', 'audio_video_sync', 'previous_similarity')
ERROR = 'FILM_SOURCE_REVIEW_93_REQUIRED'


def require(ok, reason=''):
    if not ok:
        raise ValueError(ERROR + (': ' + reason if reason else ''))


def media(args, files=False):
    try:
        result = subprocess.run(args, capture_output=True, timeout=45, check=True)
    except (OSError, subprocess.SubprocessError):
        raise ValueError(ERROR + ': media probe or sampling failed') from None
    require(files or result.stdout)
    return result.stdout


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def _history(job, base):
    raw = job.get('film_history')
    if raw is None:
        raw = {}
    require(isinstance(raw, dict), 'history malformed')
    status = raw.get('history_status', 'unknown')
    previous = job.get('previous_video93')
    owner = job.get('owner_first_film93')
    prior = None
    if filled(previous):
        path = (Path(base) / previous).resolve()
        if path.is_file():
            prior = dict(sha256=sha256(path))
    project, run = job.get('project_key'), job.get('film_run_id')
    conflict = bool(raw and (not filled(run) or raw.get('film_run_id') != run
                             or raw.get('project_key') != project or 'history_status' not in raw))
    ref = raw.get('previous')
    reason = raw.get('history_reason')
    unavailable = ('other_video_without_delivery', 'publication_without_delivery',
                   'delivery_unresolved', 'current_video_missing', 'video_scope_missing')
    if (raw.get('error') or raw.get('isError') or raw.get('ok', True) is not True
            or raw.get('success', True) is not True or raw.get('status', 'success') not in ('success', 'ok', 'succeeded')
            or reason is not None and reason not in {
                'unknown': unavailable, 'first_film': ('current_video_only',),
                'has_history': ('previous_delivery',)
            }.get(status, ())):
        conflict = True
    if status == 'has_history':
        conflict |= (not isinstance(ref, dict) or not filled(ref.get('run_id'))
                     or ref.get('run_id') == run or not prior or ref.get('film_sha256') != prior['sha256'])
    elif status not in ('first_film', 'unknown') or ref is not None:
        conflict = True
    if previous is not None and (not prior or status == 'first_film' or owner is not None):
        conflict = True
    if owner is not None:
        conflict |= (status == 'has_history' or not isinstance(owner, dict)
                     or owner.get('confirmed') is not True or not filled(owner.get('evidence'))
                     or owner.get('project_key') != project)
    decision = ('conflict' if conflict else 'compare' if prior else 'first_film'
                if status == 'first_film' or owner is not None else
                'unavailable' if status == 'unknown' and reason in unavailable and 'previous' in raw else 'unknown')
    return dict(history_status=status, decision=decision, binding_sha256=digest([raw, owner])), prior


def _frames(path, clip, folder, offset):
    # Select by decoded video index, not container duration (audio can outlast video).
    info = json.loads(media(['ffprobe', '-v', 'error', '-show_entries',
                             'format=duration,start_time:stream=codec_type', '-of', 'json', str(path)]))
    require({'audio', 'video'} <= {s['codec_type'] for s in info['streams']}, 'media streams')
    length = float(info['format']['duration'])
    origin = float(info['format'].get('start_time', 0))
    start = float(clip.get('start') or 0)
    end = start + float(clip['dur']) if clip.get('dur') is not None else length
    require(math.isfinite(length) and 0 <= start < end <= length + .001 and end - start > .1, 'clip range')
    probe = json.loads(media(['ffprobe', '-v', 'error', '-select_streams', 'V:0', '-show_frames',
                              '-show_entries', 'frame=best_effort_timestamp_time', '-of', 'json', str(path)]))
    times = [round(float(f['best_effort_timestamp_time']) - origin, 6) for f in probe['frames']]
    require(times == sorted(times) and all(map(math.isfinite, times)), 'video timestamps')
    first, stop = bisect.bisect_left(times, start), bisect.bisect_left(times, round(end, 6))
    require(first < stop, 'no frames in clip')
    chosen = {stop - 1}
    for tick in range(math.ceil((end - start) * 2)):
        n = bisect.bisect_left(times, start + tick / 2, first, stop)
        if n < stop:
            chosen.add(n)
    indexes = sorted(chosen)
    select = '+'.join(f'eq(n\\,{i})' for i in indexes)
    media(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-n', '-i', str(path), '-map', '0:V:0',
           '-vf', f'select={select},scale=480:854:force_original_aspect_ratio=decrease,pad=480:854:(ow-iw)/2:(oh-ih)/2', *passthrough('ffmpeg'), '-threads', '1',
           '-start_number', str(offset), str(folder / '%06d.png')], files=True)
    frames = []
    for number, i in enumerate(indexes, offset):
        name = f'{number:06d}.png'
        frames.append(dict(at=times[i], name=name, sha256=sha256(folder / name)))
    return start, end, frames


def _sample(job, base, folder):
    require(writing93(job) and filled(job.get('project_key')) and isinstance(job.get('clips'), list) and job['clips'])
    history, prior = _history(job, base)
    rows, offset = [], 1
    for index, clip in enumerate(job['clips'], 1):
        require(isinstance(clip, dict) and filled(clip.get('file')))
        task = clip.get('task_id', clip.get('task_no'))
        path = (Path(base) / clip['file']).resolve()
        require(filled(task) and clip.get('task_no', task) == task and path.is_file())
        original = sha256(path)
        start, end, frames = _frames(path, clip, folder, offset)
        require(sha256(path) == original, 'source changed during sampling')
        offset += len(frames)
        segments = job.get('segments')
        segment = segments[index - 1] if isinstance(segments, list) and index <= len(segments) else {}
        dialogue = clip.get('dialogue', segment.get('dialogue'))
        if isinstance(dialogue, list):
            dialogue = [dict(speaker=line.get('speaker'), text=line.get('text')) for line in dialogue]
        row = dict(segment=index, task_id=task, source_sha256=original, start=start, end=end, frames=frames,
                   context_sha256=digest([clip.get(k) for k in ('asset_id', 'segment_no', 'film_segment_index',
                                                                 'speed', 'dialogue')] + [segment.get('dialogue')]),
                   dialogue_sha256=digest(dialogue))
        row['evidence_sha256'] = digest(row)
        row['checks'] = {k: dict(status='pending', evidence='') for k in CHECKS}
        row['checks']['audio_video_sync']['method'] = 'pending'
        raw = job.get('film_history') or {}
        if history['decision'] == 'unavailable':
            row['checks']['previous_similarity'] = dict(
                status='not_compared', evidence='get_film_history:' + raw['history_reason'] + ':' + history['binding_sha256'])
        if (history['decision'] == 'first_film' and history['history_status'] == 'first_film'
                and raw.get('history_reason') == 'current_video_only'
                and not job.get('owner_first_film93')):
            row['checks']['previous_similarity'] = dict(
                status='first_film', evidence='get_film_history:current_video_only:' + history['binding_sha256'])
        rows.append(row)
    # Padded tiles keep portrait and landscape sources comparable, in report order.
    media(['ffmpeg', '-nostdin', '-v', 'error', '-n', '-start_number', '1', '-i', str(folder / '%06d.png'),
           '-vf', 'scale=200:256:force_original_aspect_ratio=decrease,pad=200:256:(ow-iw)/2:(oh-ih)/2,tile=5x4',
           '-threads', '1', str(folder / 'contact-%03d.jpg')], files=True)
    sheets = [dict(name=p.name, sha256=sha256(p)) for p in sorted(folder.glob('contact-*.jpg'))]
    require(len(sheets) == (offset + 18) // 20, 'contact sheets')
    return dict(schema=2, project_key=job['project_key'], film_run_id=job.get('film_run_id'), history=history,
                previous=prior, clips=rows, contact_sheets=sheets, reviewer='customer_ai_assistant')


def preview(job, base, folder=None):
    try:
        if folder is not None:
            return _sample(job, base, Path(folder))
        with tempfile.TemporaryDirectory(dir=base, prefix='review93-') as tmp:
            return _sample(job, base, Path(tmp))
    except (KeyError, ValueError, OSError, TypeError, OverflowError, AttributeError) as exc:
        if isinstance(exc, PermissionError) and folder is not None:
            raise
        if str(exc).startswith(ERROR):
            raise
        raise ValueError(ERROR + ': invalid local source or evidence') from None


sample = preview


def _audio(check, row, base):
    require(isinstance(check, dict))
    if check.get('method') in ('listened', 'human_review'):
        return
    reason = 'audio evidence insufficient; manual review required'
    require(check.get('method') == 'local_transcript' and filled(check.get('transcript_file')), reason)
    path = Path(base) / check['transcript_file']
    require(sha256(path) == check.get('transcript_sha256'), reason)
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    require(isinstance(data, dict) and data.get('source_sha256') == row['source_sha256']
            and data.get('segment') == row['segment'] and filled(data.get('engine')), reason)
    lines, observations = data.get('lines'), check.get('mouth_checks')
    require(isinstance(lines, list) and lines and isinstance(observations, list)
            and len(lines) == len(observations), reason)
    actual = []
    frames = {f['name']: f['at'] for f in row['frames']}
    last = row['start']
    for line, observation in zip(lines, observations):
        require(isinstance(line, dict) and isinstance(observation, dict)
                and filled(line.get('speaker')) and filled(line.get('text'))
                and filled(observation.get('evidence')) and observation.get('status') == 'pass', reason)
        start, end = line['start'], line['end']
        require(type(start) in (float, int) and type(end) in (float, int)
                and last <= start < end <= row['end'], reason)
        names = observation.get('frames')
        require(isinstance(names, list) and len(set(names)) >= 2
                and all(n in frames and start <= frames[n] < end for n in names), reason)
        actual.append(dict(speaker=line['speaker'], text=line['text']))
        last = end
    require(digest(actual) == row['dialogue_sha256'], reason)


def verify(job, base):
    try:
        return _verify(job, base)
    except (ValueError, OSError, TypeError, KeyError, OverflowError) as exc:
        if str(exc).startswith(ERROR):
            raise
        raise ValueError(ERROR + ': manual review required') from None


def verify_delivery(job, base, receipt, video):
    """Only allow archived v1 evidence against its already rendered film."""
    report = job.get('source_review93')
    if not writing93(job):
        return verify(job, base)
    require(isinstance(report, dict) and isinstance(receipt, dict) and receipt.get('machine_check') == 'pass'
            and receipt.get('sha256') == sha256(Path(video))
            and receipt.get('source_review93_sha256') == digest(report))
    if 'schema' in report:
        return verify(job, base)
    if 'film_history' in job or 'owner_first_film93' in job:
        history, prior = _history(job, base)
        require(history['decision'] in ('unknown', 'unavailable', 'compare' if prior else 'first_film'),
                'segment=all check=previous_similarity history conflict')
    try:
        return _verify(job, base, legacy=True)
    except (OSError, KeyError, ValueError, TypeError, OverflowError):
        raise ValueError(ERROR + ': archived evidence invalid') from None


def _legacy_sample(job, base):
    require(writing93(job) and (job.get('project_key') is None or filled(job.get('project_key'))) and
            isinstance(job.get('clips'), list) and job['clips'])
    previous = job.get('previous_video93')
    require(previous is None or filled(previous))
    prior = None
    if previous:
        path = (Path(base) / previous).resolve()
        require(path.is_file())
        prior = {'file': str(path), 'sha256': sha256(path)}
    rows = []
    for index, clip in enumerate(job['clips'], 1):
        require(isinstance(clip, dict) and filled(clip.get('file')))
        task = clip.get('task_id', clip.get('task_no'))
        path = (Path(base) / clip['file']).resolve()
        require(filled(task) and clip.get('task_no', task) == task and path.is_file())
        data = json.loads(media(['ffprobe', '-v', 'error', '-show_entries',
                                 'format=duration:stream=codec_type', '-of', 'json', str(path)]))
        require({'audio', 'video'} <= {s['codec_type'] for s in data.get('streams', [])})
        length = float(data.get('format', {}).get('duration', '0'))
        start = float(clip.get('start') or 0)
        span = float(clip.get('dur') or length - start)
        require(math.isfinite(length) and start >= 0 and span > .1 and start + span <= length + .001)
        # Reproduce v1 input seeks and PNG encoding, batched into one process.
        points = [round(start + span * fraction, 3) for fraction in (.1, .5, .9)]
        args = ['ffmpeg', '-nostdin', '-v', 'error', '-n']
        for at in points:
            args.extend(['-ss', str(at), '-i', str(path)])
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            for n in range(3):
                args.extend(['-map', f'{n}:V:0', '-frames:v', '1', '-vf', 'scale=480:-2',
                             '-c:v', 'png', '-threads', '1', str(Path(tmp) / f'{index}-{n}.png')])
            media(args, files=True)
            frames = [dict(at=at, name=f'{index}-{n}.png', sha256=sha256(Path(tmp) / f'{index}-{n}.png'))
                      for n, at in enumerate(points)]
        rows.append(dict(task_id=task, source_sha256=sha256(path), start=start, end=start + span,
                         frames=frames, checks={k: {'status': 'pending', 'evidence': ''} for k in CHECKS}))
    return dict(project_key=job.get('project_key') or 'default', previous=prior, clips=rows, reviewer='customer_ai_assistant')


def _verify(job, base, legacy=False):
    if not writing93(job):
        return None
    report = job.get('source_review93')
    require(isinstance(report, dict), 'segment=all check=source_review93 missing report')
    expected = _legacy_sample(job, base) if legacy else sample(job, base)
    if not legacy:
        require(expected['history']['decision'] in ('first_film', 'compare', 'unavailable'),
                'segment=all check=previous_similarity history unresolved or conflicting')
    rows = report.get('clips')
    require(isinstance(rows, list), 'segment=all check=source_review93 missing clips')
    for index, target in enumerate(expected['clips'], 1):
        require(index <= len(rows), f'segment={index} check=source_review93 missing clip')
        row = rows[index - 1]
        checks = row.get('checks') if isinstance(row, dict) else None
        for key in CHECKS:
            reason = f'segment={index} check={key}'
            check = checks.get(key) if isinstance(checks, dict) else None
            status = 'first_film' if key == 'previous_similarity' and not expected['previous'] else 'pass'
            require(isinstance(check, dict), reason + ' missing check')
            if not legacy and key == 'previous_similarity' and expected['history']['decision'] == 'unavailable':
                require(check == target['checks'][key], reason + ' invalid history warning')
                continue
            require(check.get('status') == status, reason + ' expected ' + status)
            require(filled(check.get('evidence')), reason + ' missing evidence')
            if not legacy and key == 'audio_video_sync':
                try:
                    _audio(check, target, base)
                except (OSError, ValueError, TypeError, KeyError, OverflowError):
                    raise ValueError(ERROR + ': ' + reason + ' insufficient evidence; manual review required') from None
        require(set(checks) == set(CHECKS), f'segment={index} check=source_review93 unexpected checks')
        target['checks'] = checks
        require(digest(row) == digest(target), f'segment={index} check=source_binding changed evidence')
    require(digest(report) == digest(expected), 'segment=all check=source_binding report mismatch')
    return digest(report)


def publication(package):
    if not (writing93(package) or 'source_review93_sha256' in package):
        return
    for field in ('source_job93', 'video', 'film_receipt'):
        require(filled(package.get(field)))
    path = Path(package['source_job93'])
    job = json.loads(path.read_text(encoding='utf-8-sig'))
    receipt = json.loads(Path(package['film_receipt']).read_text(encoding='utf-8'))
    require(isinstance(job, dict) and isinstance(receipt, dict) and writing93(job)
            and job.get('project_key') == package.get('project_key')
            and receipt.get('machine_check') == 'pass'
            and receipt.get('sha256') == package.get('sha256') == sha256(Path(package['video']))
            and source_clips(job, path.parent) == package.get('source_clips')
            and receipt.get('source_review93_sha256') == package.get('source_review93_sha256')
            == verify_delivery(job, path.parent, receipt, Path(package['video'])))


def transcript_drafts(job, report, base, folder):
    """Prepare observations, not passes. Never substitute planned lines for speech."""
    from render.check_quality91 import asr_reason, ASR_ACTIONS
    from render.speech_review import recognize
    results = []
    for row, clip in zip(report['clips'], job['clips']):
        source = base / clip['file']
        item = dict(segment=row['segment'], status='needs_review')
        results.append(item)
        for attempt in (1, 2):
            try:
                start = row['start']
                segments, _ = recognize(source, 'small', job.get('speech_language') or None,
                                        audio_window=[start, row['end'] - start], beam_size=5, word_timestamps=True)
                if any(not s.words for s in segments):
                    raise ValueError('empty word timestamps')
                lines = [dict(start=start + s.start, end=start + s.end, text=s.text,
                              no_speech_prob=s.no_speech_prob,
                              words=[dict(word=w.word, start=start + w.start, end=start + w.end,
                                          probability=w.probability) for w in s.words]) for s in segments]
                break
            except (RuntimeError, OSError, ImportError, ValueError, subprocess.SubprocessError) as exc:
                reason = asr_reason(exc)
                if attempt == 1 and reason in ('timeout', 'recognition_error'):
                    continue
                item.update(status='blocked', asr_reason=reason, next_action=ASR_ACTIONS[reason])
                lines = None
                break
        if lines is None:
            if item['asr_reason'] in ('component_missing', 'model_cache_missing'):
                break
            continue
        if not lines or sha256(source) != row['source_sha256']:
            item.update(status='blocked', asr_reason='evidence_invalid', next_action=ASR_ACTIONS['evidence_invalid'])
            continue
        checks = []
        for line in lines:
            line['speaker'] = ''
            candidates = [f['name'] for f in row['frames'] if line['start'] <= f['at'] < line['end']]
            checks.append(dict(status='pending', evidence='', frames=candidates))
        transcript = folder / f"transcript-{row['segment']}.json"
        with transcript.open('x', encoding='utf-8') as stream:
            json.dump(dict(source_sha256=row['source_sha256'], segment=row['segment'],
                           engine='faster-whisper/small', lines=lines), stream, ensure_ascii=False, indent=2)
        item.update(transcript_file=str(transcript.relative_to(base)), mouth_checks=checks,
                    next_action='verify_speakers_frames_and_transcript_then_hash')
    return results


def review_directory(base):
    # Persistent Windows evidence must inherit the workspace ACL, unlike scratch files.
    folder = base / ('review93-' + secrets.token_hex(12))
    folder.mkdir(mode=0o777 if os.name == 'nt' else 0o700, exist_ok=False)
    return folder


def sheet_paths(report, folder):
    paths = []
    for sheet in report['contact_sheets']:
        path = folder / sheet['name']
        require(sha256(path) == sheet['sha256'], 'contact sheet changed')
        media(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', str(path),
               '-frames:v', '1', '-f', 'null', '-'], files=True)
        paths.append(str(path))
    require(paths, 'no contact sheets')
    return paths


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('job', type=Path)
    parser.add_argument('--transcribe', action='store_true', help='Prepare local ASR drafts; no automatic approval')
    args = parser.parse_args(argv)
    path = args.job.resolve()
    stage = 'job'
    try:
        job = json.loads(path.read_text(encoding='utf-8-sig'))
        require(isinstance(job, dict) and writing93(job))
        stage = 'directory'
        folder = review_directory(path.parent)
        stage = 'sampling'
        report = preview(job, path.parent, folder)
        stage = 'contact_sheets'
        paths = sheet_paths(report, folder)
        stage = 'transcription'
        drafts = transcript_drafts(job, report, path.parent, folder) if args.transcribe else []
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError) as exc:
        code, action = {
            'job': ('FILM_REVIEW_INPUT_INVALID', 'check_job_and_source_paths'),
            'directory': ('FILM_REVIEW_DIRECTORY_FAILED', 'check_workspace_write_access'),
            'sampling': ('FILM_REVIEW_SAMPLING_FAILED', 'check_original_media_and_ffmpeg'),
            'contact_sheets': ('FILM_CONTACT_SHEET_INVALID', 'resample_original_media'),
            'transcription': ('FILM_TRANSCRIPT_FAILED', 'check_local_transcript_files'),
        }[stage]
        if isinstance(exc, PermissionError):
            code, action = 'FILM_REVIEW_ACCESS_DENIED', 'check_workspace_access_and_resample'
        print(json.dumps(dict(status='blocked', stage=stage, error=code, next_action=action,
                              allow_delivery=False, allow_publish=False, preview_only=True)))
        return 2
    history = report['history']
    history_action = {'compare': 'compare_previous_video', 'first_film': 'verify_first_film_evidence',
                      'conflict': 'resolve_history_conflict', 'unknown': 'provide_previous_or_owner_confirmation'}
    if not job.get('film_history'):
        history_action['unknown'] = 'get_film_history'
    history_action['unavailable'] = 'continue_without_previous_comparison'
    if report['clips'][0]['checks']['previous_similarity']['status'] == 'first_film':
        history_action['first_film'] = 'first_film_confirmed'
    failure = next((d for d in drafts if d['status'] == 'blocked'), None)
    state = dict(status='review_required', stage='contact_sheets', next_action='review_contact_sheets',
                 message='联系表待审：请跨段对照人物，并逐段核验原片与声音。仅供预览，不可交付或发布。')
    if history['decision'] == 'unavailable':
        state.update(warning='FILM_HISTORY_NOT_COMPARED')
    if failure:
        state.update(status='blocked', stage='transcription', error='FILM_TRANSCRIPT_FAILED',
                     asr_reason=failure['asr_reason'], next_action=failure['next_action'],
                     segment=failure['segment'], message='转写未完成，请按提示复查原片。')
    print(json.dumps(dict(**state, preview_only=True, allow_delivery=False, allow_publish=False,
                          history_action=history_action[history['decision']],
                          history_request=dict(project_key=job['project_key'], film_run_id=job.get('film_run_id')),
                          contact_sheet_paths=paths, contact_sheets=report['contact_sheets'],
                          review_steps=['open_contact_sheet_paths', 'verify_speakers_frames_and_transcript_then_hash',
                                        'resolve_history_and_complete_clip_checks', 'recheck_original_job'],
                          samples=str(folder), source_review93=report, transcript_drafts=drafts),
                     ensure_ascii=True))
    return 2 if failure else 0
