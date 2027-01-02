# -*- coding: utf-8 -*-
"""ThinkNova 工具包本地维护命令。不会读取 MCP Token、不会生成或发布内容。"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import importlib.util
import re
from datetime import datetime
from pathlib import Path
from cli_output95 import emit, utf8_stdout
from local_state import LocalStateBusy, state_lock
from file_integrity import manifest_mismatches
from quality_policy import EXP_SCRIPT, experimental_store, silence91

ROOT = Path(__file__).resolve().parent
MEMORY = ROOT / "memory.md"
TEMPLATE = ROOT / "memory.template.md"
ARCHIVE = ROOT / "memory_archive"
MANIFEST = ROOT / "manifest.json"
JOB_NAME = "thinknova-toolkit-metrics"


def init() -> int:
    with state_lock(MEMORY): return _init()


def _init() -> int:
    if MEMORY.exists():
        print("memory.md already exists; it was not changed.")
        return 0
    shutil.copyfile(TEMPLATE, MEMORY)
    print("Created memory.md from memory.template.md.")
    return 0


def archive(max_lines: int = 300, max_chars: int = 15000) -> int:
    if not MEMORY.exists(): return init()
    with state_lock(MEMORY): return _archive(max_lines, max_chars)


def _archive(max_lines: int = 300, max_chars: int = 15000) -> int:
    if not MEMORY.exists():
        return init()
    text = MEMORY.read_text(encoding="utf-8")
    lines = text.splitlines()
    if len(lines) <= max_lines and len(text) <= max_chars:
        print("memory.md is within the archive threshold.")
        return 0
    marker = "## 历史事件"
    keep_from = text.find(marker)
    ARCHIVE.mkdir(exist_ok=True)
    target = ARCHIVE / ("memory_%s.md" % datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    with target.open('x', encoding='utf-8') as stream: stream.write(text)
    if keep_from < 0:
        print("Legacy memory snapshot saved to %s; content preserved in full. Add a history section before automatic compaction." % target)
        return 0
    protected = text[:keep_from]
    history = text[keep_from + len(marker):].splitlines()
    updated = protected + marker + "\n\n> 完整历史快照：memory_archive/" + target.name + "\n" + "\n".join(history[-60:]) + "\n"
    temporary = MEMORY.with_name('.memory.md.tmp')
    temporary.write_text(updated, encoding='utf-8')
    temporary.replace(MEMORY)
    print("Archived history to %s; all active sections were retained." % target)
    return 0


def migrate_memory() -> int:
    if not MEMORY.exists(): return init()
    with state_lock(MEMORY):
        original = MEMORY.read_text(encoding='utf-8')
        template = TEMPLATE.read_text(encoding='utf-8')
        sections = re.findall(r'(?ms)^## [^\n]+\n.*?(?=^## |\Z)', template)
        missing = [section.rstrip() for section in sections if section.splitlines()[0] not in original.splitlines() and not section.startswith('## 历史事件\n')]
        if not missing and '## 历史事件' in original: return 0
        ARCHIVE.mkdir(exist_ok=True)
        backup = ARCHIVE / ('memory_migration_%s.md' % datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
        with backup.open('x', encoding='utf-8') as stream: stream.write(original)
        before, marker, after = original.partition('## 历史事件')
        updated = before.rstrip() + '\n\n' + '\n\n'.join(missing) + '\n\n## 历史事件' + after
        temporary = MEMORY.with_name('.memory.md.tmp')
        temporary.write_text(updated.rstrip() + '\n', encoding='utf-8')
        temporary.replace(MEMORY)
        print('Memory migration added missing sections only; prior content is retained and backed up in %s.' % backup)
    return 0


def verify() -> int:
    if not MANIFEST.exists():
        print("manifest.json is unavailable; download a fresh toolkit package through MCP.", file=sys.stderr)
        return 2
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    bad = manifest_mismatches(ROOT, manifest)
    if bad:
        print("Toolkit verification failed: " + ", ".join(bad), file=sys.stderr)
        return 2
    print("Toolkit verification passed for version %s." % manifest.get("version", "unknown"))
    return 0


def metrics_command() -> list[str]:
    return [sys.executable, str(ROOT / "toolkit.py"), "maintenance"]


def maintenance() -> int:
    init()
    archive()
    pending = [line for line in MEMORY.read_text(encoding='utf-8').splitlines() if line.lstrip().startswith('- [ ]')]
    (ROOT / 'reminders.txt').write_text('Local pending work / 本机待办\n' + '\n'.join(pending) + '\n', encoding='utf-8')
    print('Read-only maintenance finished. See reminders.txt. No AI session, generation or publication was started.')
    return 0


def doctor() -> int:
    from health import report, display
    result = report()
    display(result)
    return 0 if result['local_ready'] else 2


def install_schedule() -> int:
    from delivery_boundary import handoff, SCHEDULING_MOVED
    emit(handoff(SCHEDULING_MOVED))
    return 2


def uninstall_schedule() -> int:
    system = platform.system()
    if system == "Windows":
        subprocess.run(["schtasks", "/Delete", "/F", "/TN", JOB_NAME], check=False)
    elif system == "Darwin":
        plist = Path.home() / "Library" / "LaunchAgents" / (JOB_NAME + ".plist")
        subprocess.run(["launchctl", "unload", str(plist)], check=False)
        plist.unlink(missing_ok=True)
    else:
        subprocess.run(["systemctl", "--user", "disable", "--now", JOB_NAME + ".timer"], check=False)
        for suffix in (".timer", ".service"):
            (Path.home() / ".config" / "systemd" / "user" / (JOB_NAME + suffix)).unlink(missing_ok=True)
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
    print("Removed the local metrics task.")
    return 0


def film_review(job_path, recheck=False, existing=False):
    from file_integrity import sha256
    from automation import atomic
    from publish.dispatch import PLATFORMS
    job_path = job_path.resolve()
    job = json.loads(job_path.read_text(encoding='utf-8-sig'))
    from store_storyboard import resolve_film_profile
    resolve_film_profile(job)
    from quality_policy import check_film_audio_inputs, thermal_review_decision, thermal_review_failure
    check_film_audio_inputs({**job, 'film': True})
    from source_review93 import verify, verify_delivery
    review93 = None if existing else verify(job, job_path.parent)
    if recheck or existing:
        for index, clip in enumerate(job.get('clips', []), 1):
            if not isinstance(clip, dict) or not isinstance(clip.get('shot_review'), dict) or clip['shot_review'].get('scope') != 'thermal':
                continue
            source = job_path.parent / clip.get('file', '')
            decision = thermal_review_decision(clip, sha256(source) if source.is_file() else None)
            if decision and decision['status'] == 'hold_segment':
                raise ValueError(thermal_review_failure(index, decision))
    variants = job.get('platforms') or {}
    review = {}
    copy_pending = []
    if not isinstance(variants, dict):
        copy_pending.append('unknown')
        variants = {}
    for platform_name, copy in variants.items():
        if platform_name not in PLATFORMS or not isinstance(copy, dict):
            copy_pending.append(platform_name)
            continue
        title = copy.get('title')
        body = copy.get('description') or copy.get('caption') or copy.get('body')
        tags = copy.get('tags', copy.get('topics', []) if silence91(job) else [])
        if (not all(isinstance(value, str) and value.strip() for value in (title, body))
                or not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags)):
            copy_pending.append(platform_name)
            continue
        review[platform_name] = {
            'title': title, 'description': body, 'tags': tags,
            'target_account': copy.get('target_account') or copy.get('expected_channel_id'),
            'publish_time': copy.get('publishAt') or copy.get('schedule'),
            'status': 'platform_rules_pending' if copy.get('platform_rules_status') == 'draft' else 'platform_review_required',
        }
        if silence91(job):
            for field in ('body', 'topics', 'quality91_publication_review'):
                if field in copy:
                    review[platform_name][field] = copy[field]
    from film_recovery import delivery_context, render_film
    if existing:
        video = (job_path.parent / job['out']).resolve()
        proof_path = Path(str(video) + '.film.json')
        sheet = video.with_name(video.stem + '_sheet.jpg')
        result = {'output': str(video), 'film_receipt': str(proof_path),
                  'contact_sheet': str(sheet) if sheet.is_file() else None}
    else:
        code, result = render_film(ROOT, job_path, job, recheck)
        if code or result.get('machine_check') != 'pass' or not result.get('film_receipt'):
            return {**result, 'status': 'blocked',
                    'delivery_status': 'preview_available' if result.get('preview') else 'technical_fix_required'}
    video = Path(result['output'])
    if not video.is_file() or not Path(result['film_receipt']).is_file():
        raise ValueError('FILM_REVIEW_OUTPUT_OR_RECEIPT_MISSING')
    receipt = json.loads(Path(result['film_receipt']).read_text(encoding='utf-8'))
    digest = sha256(video)
    if receipt.get('machine_check') != 'pass' or receipt.get('sha256') != digest:
        raise ValueError('FILM_REVIEW_RECEIPT_INVALID')
    if existing:
        review93 = verify_delivery(job, job_path.parent, receipt, video)
    if receipt.get('source_review93_sha256') != review93:
        raise ValueError('FILM_SOURCE_REVIEW_93_REQUIRED: render with current source review')
    from quality_policy import check_playback_receipt
    check_playback_receipt(job.get('script_rules_revision'), receipt)
    if existing:
        result['run_id'], result['diagnostic_events'] = delivery_context(job_path, digest)
    supplied_cover = job.get('cover')
    cover = job_path.parent / supplied_cover if isinstance(supplied_cover, str) else None
    if cover is None or not cover.is_file():
        cover = video.with_name(video.stem + '.' + digest[:12] + '.cover.jpg')
        ff = shutil.which('ffmpeg')
        if ff and not cover.is_file():
            try:
                subprocess.run([ff, '-nostdin', '-v', 'error', '-n', '-i', str(video),
                                '-frames:v', '1', str(cover)], capture_output=True, timeout=30)
            except (OSError, subprocess.TimeoutExpired):
                pass
    speech_warnings = [item for item in receipt.get('warnings', []) if isinstance(item, dict)
                       and item.get('code') in {'SPEECH_CHECK_PENDING', 'FILM_DIALOGUE_REVIEW_REQUIRED',
                                                'FILM_CAPTION_ALIGNMENT_PENDING'}]
    speech = receipt.get('speech_status', 'unknown')
    package = {'status': 'awaiting_review', 'delivery_status': 'delivered', 'machine_check': 'pass',
               'publication_status': 'copy_required' if copy_pending or not review else 'authorization_and_review_pending',
               'review_requirements': {'speech_status': speech, 'speech_items': speech_warnings,
                                       'visual_review': 'pending', 'copy_required_for': copy_pending},
               'next_action': ('deliver_film_and_add_publication_copy' if copy_pending or not review
                               else 'deliver_film_and_check_existing_review_and_publication_consent'),
               'film_receipt': str(Path(result['film_receipt'])), 'video': str(video), 'sha256': digest,
               'cover': str(cover) if cover.is_file() else None,
               'contact_sheet': result.get('contact_sheet'), 'platforms': review, 'run_id': result['run_id'], 'project_key': job.get('project_key')}
    from quality_policy import unavailable_shot_advice
    advice = [dict(note, segment=i) for i, clip in enumerate(job.get('clips', []), 1)
              if (note := unavailable_shot_advice(clip))]
    if advice:
        package['shot_review_advice'] = advice
    if silence91(job):
        package['quality_policy_revision'] = job['quality_policy_revision']
        for field in ('asset_sha256', 'task_sha256', 'required_identifiers', 'privacy_requirements', 'film_run_id'):
            if field in job:
                package[field] = job[field]
        from quality91 import source_clips
        package['source_clips'] = source_clips(job, job_path.parent)
        package['privacy_publication_check'] = ('authenticated_get_result_required_before_publication'
                                                if package.get('privacy_requirements') is not None
                                                else 'no_applicable_privacy_requirements')
    if review93:
        package.update(writing_policy_revision='92', writing_checks_revision='93',
                       source_job93=str(job_path), source_review93_sha256=review93)
    if receipt.get('script_rules_revision'):
        package['script_rules_revision'] = receipt['script_rules_revision']
    output = video.with_name(video.stem + '.review-package.json')
    if receipt.get('film_form') == 'music_brand':
        package.update(film_form='music_brand', music_sha256=receipt['music_sha256'])
    if 'edit_timeline' in result:
        package['edit_timeline'] = result['edit_timeline']
    if 'native_dialogue' in result:
        package['native_dialogue'] = result['native_dialogue']
    if 'source_dialogue_timing' in result:
        package['source_dialogue_timing'] = result['source_dialogue_timing']
    for field in ('toolkit_version', 'script_rules_revision', 'story_narrative', 'final_playback_rate', 'story_cadence', 'story_timing'):
        if field in receipt:
            package[field] = receipt[field]
    atomic(output, package)
    from creative_review import review as creative_review
    creative_review(job_path, job, package.get('toolkit_version'), delivered=True)
    return {**package, 'review_package': str(output), 'diagnostic_events': result.get('diagnostic_events', []), 'run_id': result['run_id']}


def prepare_reference(source: Path, output: Path, min_edge: int = 256, max_edge: int = 5760) -> dict:
    """Prepare a derived image without modifying or uploading the original."""
    from io import BytesIO
    from PIL import Image, ImageOps

    formats = {'.png': 'PNG', '.jpg': 'JPEG', '.jpeg': 'JPEG', '.webp': 'WEBP'}
    max_bytes = 10 * 1024 * 1024
    if not 1 <= min_edge <= max_edge <= 5760:
        raise ValueError('INVALID_REFERENCE_EDGE_LIMITS')
    if source.resolve() == output.resolve() or output.exists():
        raise ValueError('REFERENCE_OUTPUT_EXISTS')
    with Image.open(source) as original:
        if original.format not in formats.values() or getattr(original, 'n_frames', 1) != 1:
            raise ValueError('REFERENCE_IMAGE_UNSUPPORTED')
        image = ImageOps.exif_transpose(original)
        width, height = image.size
        result = {'status': 'ready', 'source': str(source.resolve()), 'original_width': width, 'original_height': height}
        if min_edge <= min(width, height) and max(width, height) <= max_edge and source.stat().st_size <= max_bytes:
            return {**result, 'path': str(source.resolve()), 'width': width, 'height': height, 'derived': False}
        if max(width, height) > max_edge:
            raise ValueError('REFERENCE_EDGE_TOO_LARGE')
        if min(width, height) >= min_edge:
            raise ValueError('REFERENCE_UPLOAD_TOO_LARGE')
        size = tuple((edge * min_edge + min(width, height) - 1) // min(width, height) for edge in (width, height))
        if max(size) > max_edge:
            raise ValueError('REFERENCE_ASPECT_RATIO_CANNOT_BE_PRESERVED')
        encoding = formats.get(output.suffix.lower())
        if not encoding:
            raise ValueError('REFERENCE_OUTPUT_FORMAT_INVALID')
        image = image.resize(size, Image.Resampling.LANCZOS)
        if encoding == 'JPEG':
            image = image.convert('RGB')
        buffer = BytesIO()
        image.save(buffer, format=encoding)
        if buffer.tell() > max_bytes:
            raise ValueError('REFERENCE_UPLOAD_TOO_LARGE')
        with output.open('xb') as stream:
            stream.write(buffer.getvalue())
        return {**result, 'path': str(output.resolve()), 'width': size[0], 'height': size[1], 'derived': True}


def prepare_video_tail(source: Path, output: Path, min_edge: int = 256, max_edge: int = 5760) -> dict:
    """Extract the last decoded video frame as a center-cropped portrait JPEG."""
    import hashlib
    import tempfile
    from PIL import Image
    from file_integrity import sha256

    if output.suffix.lower() not in ('.jpg', '.jpeg'):
        raise ValueError('REFERENCE_OUTPUT_FORMAT_INVALID')
    if source.resolve() == output.resolve() or output.exists():
        raise ValueError('REFERENCE_OUTPUT_EXISTS')
    if not 1 <= min_edge <= 720 <= 1280 <= max_edge <= 5760:
        raise ValueError('INVALID_REFERENCE_EDGE_LIMITS')
    ffmpeg = os.environ.get('FFMPEG') or shutil.which('ffmpeg')
    if not ffmpeg:
        raise ValueError('REFERENCE_FFMPEG_UNAVAILABLE')
    source_digest = sha256(source)
    from frame_sync import passthrough
    with tempfile.TemporaryDirectory(prefix='thinknova-tail-') as temp:
        frame = Path(temp) / 'tail.jpg'
        command = [ffmpeg, '-nostdin', '-y', '-hide_banner', '-loglevel', 'info', '-nostats', '-xerror']
        arguments = ['-copyts', '-start_at_zero', '-i', str(source.resolve()), '-map', '0:V:0', '-an',
                     '-vf', 'scale=720:1280:force_original_aspect_ratio=increase:force_divisible_by=2,'
                            'crop=720:1280,setsar=1,showinfo',
                     *passthrough(ffmpeg), '-update', '1', str(frame)]
        try:
            trial = subprocess.run([*command, '-sseof', '-2', *arguments], capture_output=True,
                                   encoding='utf-8', errors='replace', timeout=60)
            if trial.returncode and frame.is_file():
                raise ValueError('REFERENCE_VIDEO_TAIL_UNAVAILABLE')
            if not frame.is_file():
                trial = subprocess.run([*command, *arguments], capture_output=True,
                                       encoding='utf-8', errors='replace', timeout=60)
        except subprocess.TimeoutExpired as exc:
            raise ValueError('REFERENCE_VIDEO_TAIL_TIMEOUT') from exc
        timestamps = re.findall(r'\bpts_time:([0-9]+(?:\.[0-9]+)?)(?=\s)', trial.stderr)
        if trial.returncode or not frame.is_file() or not timestamps:
            raise ValueError('REFERENCE_VIDEO_TAIL_UNAVAILABLE')
        with Image.open(frame) as image:
            if image.format != 'JPEG' or image.size != (720, 1280):
                raise ValueError('REFERENCE_VIDEO_TAIL_UNAVAILABLE')
            image.verify()
        data = frame.read_bytes()
    if sha256(source) != source_digest:
        raise ValueError('REFERENCE_VIDEO_SOURCE_CHANGED')
    with output.open('xb') as stream:
        stream.write(data)
    return {'status': 'ready', 'source': str(source.resolve()), 'path': str(output.resolve()), 'width': 720,
            'height': 1280, 'derived': True, 'source_sha256': source_digest,
            'timestamp_ms': round(float(timestamps[-1]) * 1000), 'sha256': hashlib.sha256(data).hexdigest()}


local_tools = {
    'film-direct': 'film_direct',
    'film-source-review': 'source_review93', 'film-review-audit': 'film_review_audit',
    'film-index': 'film_index', 'film-handoff': 'film_handoff', 'film-worklist': 'film_worklist', 'film-recover': 'film_recover',
    'film-resume': 'film_handoff', 'film-cost-report': 'film_cost',
}


def main(oauth_get_result=None, oauth_host=None, *, offline_trial=False) -> int:
    if os.name == 'nt' and os.environ.get('LOCALAPPDATA'):
        git_bin = Path(os.environ['LOCALAPPDATA']) / 'ThinkNova/runtime/mingit/cmd'
        if (git_bin / 'git.exe').is_file():
            os.environ['PATH'] = str(git_bin) + os.pathsep + os.environ.get('PATH', '')
        media_bin = Path(os.environ['LOCALAPPDATA']) / 'ThinkNova/runtime/ffmpeg-bin'
        if (media_bin / 'ffmpeg.exe').is_file() and (media_bin / 'ffprobe.exe').is_file():
            os.environ['PATH'] = str(media_bin) + os.pathsep + os.environ.get('PATH', '')
    if sys.argv[1:2] and sys.argv[1] in local_tools:
        from importlib import import_module
        command = sys.argv[1]
        arguments = sys.argv[1:] if command in ('film-handoff', 'film-resume') else sys.argv[2:]
        try:
            if command in ('film-direct','film-recover'):
                return import_module(local_tools[command]).main(arguments, host=oauth_host)
            return import_module(local_tools[command]).main(arguments)
        except (ValueError, OSError, RuntimeError) as error:
            emit({'status': 'blocked', 'error': str(error)})
            return 2
    if sys.argv[1:2] in (['film-writing'], ['film-step-context']):
        from film_writing import run, step_context_cli
        try:
            if sys.argv[1] == 'film-step-context':
                return step_context_cli(sys.argv[2:])
            return run(sys.argv[2:], host=oauth_host)
        except (OSError, ValueError, RuntimeError, TypeError, AttributeError) as error:
            from film_writing import writing_field_issue
            from story_plan import script_error
            issue = writing_field_issue(error)
            if isinstance(error, (OSError, json.JSONDecodeError, UnicodeDecodeError)):
                issue = script_error(error)
            emit({'status': 'blocked', 'detail': str(error), **issue})
            return 2
    if sys.argv[1:2] == ['social-profile']:
        from social_profile import run
        try:
            return run(sys.argv[2:], host=oauth_host)
        except (OSError, ValueError, RuntimeError) as error:
            emit({'status':'error','message':str(error)})
            return 2
    if sys.argv[1:2] == ['publication-receipt']:
        from browser_receipt import main as receipt_main
        return receipt_main(sys.argv[2:], host=oauth_host)
    if sys.argv[1:2] == ['enable-production']:
        from automation import assistant_schedule
        emit(assistant_schedule())
        return 0
    if len(sys.argv)>1 and (sys.argv[1] in ('install-schedule','enable-youtube') or '--install-schedules' in sys.argv):
        from delivery_boundary import handoff, SCHEDULING_MOVED
        emit(handoff(SCHEDULING_MOVED if sys.argv[1] != 'enable-youtube' else 'PUBLICATION_MOVED_TO_ASSISTANT_EGO'))
        return 2
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    parser.epilog = 'Append --metrics-file FILE.jsonl or --compact (see LOW_USAGE.md).'
    for name in local_tools:
        sub.add_parser(name, help='Local workflow: ' + name + ' --help')
    sub.add_parser("init"); sub.add_parser("verify"); doctor_parser = sub.add_parser("doctor"); doctor_parser.add_argument('--json', action='store_true'); doctor_parser.add_argument('--online', action='store_true'); sub.add_parser("migrate-memory"); sub.add_parser("maintenance"); sub.add_parser("uninstall-schedule")
    archive_parser = sub.add_parser("archive"); archive_parser.add_argument("--max-lines", type=int, default=300); archive_parser.add_argument("--max-chars", type=int, default=15000)
    topic_parser = sub.add_parser('film-topics', help='Select from three new local shop-film topics and discard expired cards')
    topic_parser.add_argument('input', type=Path)
    reference_parser = sub.add_parser("prepare-reference", help="Resize a reference image or prepare a video tail as a new portrait JPEG")
    reference_parser.add_argument("source", type=Path)
    reference_parser.add_argument("--output", required=True, type=Path)
    reference_parser.add_argument("--video-tail", action="store_true", help="Extract the original video’s last frame as a 9:16 JPEG")
    reference_parser.add_argument("--min-edge", type=int, default=256)
    reference_parser.add_argument("--max-edge", type=int, default=5760)
    sub.add_parser("film-diagnose", help="Read local JOB evidence without resubmission").add_argument("job", type=Path)
    intake_parser = sub.add_parser("film-intake", help="Check shop facts, rights and budget before writing (read only)")
    intake_parser.add_argument("job", type=Path)
    intake_parser.add_argument("--rules", type=Path)
    intake_parser.add_argument("--script-only", action="store_true")
    film_events_parser = sub.add_parser("film-events", help="List pending film diagnostics or acknowledge delivered events")
    film_events_parser.add_argument("job", type=Path)
    film_events_parser.add_argument("--ack", action="append", default=[])
    film_events_parser.add_argument("--segment", type=int)
    # A launcher upgrading an incomplete checkout must still parse unrelated commands.
    if 'film-events' in sys.argv[1:]:
        from film_recovery import STAGES, COUNTS
        film_events_parser.add_argument("--record-stage", choices=[stage for stage in STAGES if stage != "delivery"])
        film_events_parser.add_argument("--project-key")
        film_events_parser.add_argument("--checkpoint", choices=("startup", "update", "rules", "quote"),
                                        help="Queue a client observation for this JOB, never a delivery receipt")
        for field in COUNTS:
            film_events_parser.add_argument("--" + field.replace("_", "-"), type=int)
        film_events_parser.add_argument("--legacy", action="store_true", help="List only legacy-compatible events; keep new stages queued")
    film_events_parser.add_argument("--outcome", choices=("started", "passed", "failed"))
    film_events_parser.add_argument("--code", default="")
    film_events_parser.add_argument("--task-no")
    film_events_parser.add_argument("--request-context", type=Path, help="Local JSON of asset scope, input and consent version for a denied request")
    replacement_parser = sub.add_parser("film-replacement", help="Prepare one authorized, quoted replacement request")
    replacement_parser.add_argument("job", type=Path)
    replacement_parser.add_argument("decision", type=Path)
    replacement_parser.add_argument("--quoted-credits", type=int)
    sub.add_parser("social-profile", help="Queue public publishing account observations")
    handoff_parser = sub.add_parser("publication-handoff", help="Prepare an authorized Ego Lite browser handoff")
    handoff_parser.add_argument("workspace", type=Path)
    handoff_parser.add_argument("plan", type=Path)
    handoff_parser.add_argument("--package", type=Path)
    handoff_parser.add_argument("--platform")
    handoff_parser.add_argument("--observed-account")
    handoff_parser.add_argument("--verified-absent", action="store_true")
    sub.add_parser("publication-receipt", help="Record browser results and queue MCP OAuth receipt sync")
    editorial_parser = sub.add_parser("editorial-confirmation", help="Record an unverified rule conflict once without blocking production")
    editorial_parser.add_argument("input", type=Path)
    review_template_parser = sub.add_parser('film-review-template', help='Print a draft-bound 90/91 review template; no semantic review')
    review_template_parser.add_argument('job', type=Path)
    audience = sub.add_parser('film-audience-context', help='Print only visible shots and spoken lines for a fresh AI viewer')
    audience.add_argument('job', type=Path)
    context_parser = sub.add_parser('film-review-context', help='Print only the 91 draft, necessary facts, restrictions and checklist')
    context_parser.add_argument('job', type=Path)
    publication_check_parser = sub.add_parser('publication-preflight', help='Local 91 copy check before Ego Lite handoff; no upload')
    publication_check_parser.add_argument('package', type=Path)
    publication_check_parser.add_argument('--platform', required=True)
    film_preflight_parser = sub.add_parser("film-preflight", help="Test local rendering, captions and speech before creating paid jobs")
    film_preflight_parser.add_argument('job', type=Path, nargs='?', help='Film job path for queuing diagnostic events')
    film_preflight_parser.add_argument('--creative-review-report', type=Path, help='Save the completed review against its current fingerprint')
    film_preflight_parser.add_argument('--quote-segment', type=int, help='Build get_balance arguments for one guided video segment (1-based)')
    film_preflight_parser.add_argument('--quote-all', action='store_true', help='Prepare all quotes, with optional input/response maps keyed by segment number')
    film_preflight_parser.add_argument('--quote-input', type=Path, help='Segment prompt, references and original request ID JSON')
    film_preflight_parser.add_argument('--quote-response', type=Path, help='Verify an existing get_balance response locally')
    film_preflight_parser.add_argument('--script-only', action='store_true', help='Check draft dialogue and segment durations without a media or network probe')
    film_parser = sub.add_parser("film", help="Render and prepare a local film for review")
    film_parser.add_argument("job", type=Path)
    film_mode = film_parser.add_mutually_exclusive_group()
    film_mode.add_argument("--recheck", action="store_true")
    film_mode.add_argument("--existing", action="store_true", help="Package the existing checked output without rendering")
    daily_film_parser = sub.add_parser("daily-film", help="Controlled device only: use the authorized server store-film plan")
    daily_film_parser.add_argument("--project", required=True)
    daily_film_parser.add_argument("--date", required=True)
    daily_film_parser.add_argument("--work-slot", type=int, choices=range(1, 6), default=1)
    run_day_parser = sub.add_parser("run-day", description="Controlled device only: run an approved schema_version=1 day plan JSON with date, project_key, rules_version, opening, segments and platforms. Uses --max-credits as the budget cap. Exit 2 if blocked.")
    run_day_parser.add_argument("plan", type=Path)
    run_day_parser.add_argument("--max-credits", required=True, type=int)
    sub.add_parser("authorization", description="Legacy publication authorization hint. Use Ego Lite for platform checks.")
    sub.add_parser("assistant-schedule", help="Describe how to schedule production through the existing MCP connection")
    sub.add_parser("platform-capabilities", description="Print JSON showing ordinary publishing, unattended scheduling, and receipt verification by platform.")
    week_parser = sub.add_parser("validate-week", description="Validate weekly rotation, opening and supplied platform copy. JSON: {schema_version: 3, rows: [...], history: [...], shop_profile: {...}, platforms: {...}}. Exit 2 if invalid.")
    week_parser.add_argument("input", type=Path)
    args = parser.parse_args()
    if args.command == "film-intake":
        from film_intake97 import intake
        try:
            job = json.loads(args.job.read_text(encoding='utf-8-sig'))
            rules = json.loads(args.rules.read_text(encoding='utf-8-sig')) if args.rules else job.get('content_rules', {})
            if not isinstance(job, dict) or not isinstance(rules, dict):
                raise ValueError()
            if args.script_only:
                job['script_only'] = True
            result = intake(job, rules)
        except (AttributeError, TypeError, ValueError, OSError):
            emit(dict(status='blocked', error='FILM_INTAKE_INVALID', creates_task=False, reserves_credits=False))
            return 2
        emit(dict(result, creates_task=False, reserves_credits=False))
        return 0
    if args.command == "film-diagnose":
        from film_recovery import diagnose
        try:
            result = diagnose(args.job.resolve())
        except (OSError, ValueError, TypeError, RuntimeError):
            emit(dict(status='unknown', error='FILM_EVIDENCE_UNREADABLE', creates_task=False))
            return 2
        emit(result)
        return 0
    if args.command == "editorial-confirmation":
        from store_editorial import claim_prohibition_confirmation
        try:
            result = claim_prohibition_confirmation(Path.cwd(), json.loads(args.input.read_text(encoding='utf-8-sig')))
        except (OSError, ValueError, LocalStateBusy):
            print('{"status":"unavailable","error":"EDITORIAL_CONFIRMATION_UNAVAILABLE","blocks_quote":false}')
            return 2
        emit(result)
        return 0
    if args.command == 'film-topics':
        from store_storyboard import select_topics
        try:
            payload = json.loads(args.input.read_text(encoding='utf-8-sig'))
            emit(select_topics(payload))
            return 0
        except (OSError, ValueError) as exc:
            emit({'status': 'invalid_topic_input', 'detail': str(exc)})
            return 2
    if args.command == 'film-audience-context':
        from film_review_audit import audience_context
        try:
            job = json.loads(args.job.read_text(encoding='utf-8-sig'))
            if not isinstance(job, dict):
                raise ValueError('FILM_AUDIENCE_JOB_INVALID')
            emit(audience_context(job))
            return 0
        except (OSError, ValueError) as exc:
            reason = str(exc) if str(exc).startswith('FILM_AUDIENCE_') else 'FILM_AUDIENCE_JOB_INVALID'
            emit(dict(error=reason, next_action='check_job_and_storyboard'))
            return 2
    if args.command in ('film-review-template', 'film-review-context'):
        try:
            draft = json.loads(args.job.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError) as error:
            emit(dict(status='blocked', error='FILM_SCRIPT_DRAFT_INVALID',
                                  missing_fields=['job: readable JSON object required'], detail=str(error)))
            return 2
        if not isinstance(draft, dict):
            emit(dict(status='blocked', error='FILM_SCRIPT_DRAFT_INVALID',
                                  missing_fields=['job: JSON object required']))
            return 2
        from quality_policy import ordinary_fiction
        if ordinary_fiction(draft):
            emit(dict(status='optional', reviews_advisory_only=True, repeat_review=False, next_action='film-preflight'))
            return 0
        if silence91(draft):
            from quality91 import review_template, review_context
        else:
            from quality90 import review_template
        if args.command == 'film-review-context' and not silence91(draft):
            emit(dict(status='blocked', error='FILM_QUALITY_POLICY_REVISION_INVALID'))
            return 2
        emit(review_context(draft) if args.command == 'film-review-context' else review_template(draft))
        return 0
    if args.command == 'publication-preflight':
        from quality91 import publication_preflight
        try:
            package = json.loads(args.package.read_text(encoding='utf-8-sig'))
            if not isinstance(package, dict):
                raise ValueError('FILM_PUBLICATION_INPUT_REQUIRED')
            result = publication_preflight(package, args.platform)
        except (OSError, ValueError) as exc:
            result = dict(status='blocked', error='FILM_PUBLICATION_INPUT_REQUIRED', detail=str(exc))
        emit(result)
        return 0 if result['status'] == 'ready_for_handoff' else 2
    if args.command == "film-preflight":
        from render.preflight import film_preflight
        from film_recovery import film_run_id, pending_events, record_external_event
        job_path = args.job.resolve() if args.job else None
        run_id = None
        if job_path:
            try:
                run_id = film_run_id(job_path)
            except (OSError, ValueError, LocalStateBusy):
                pass
        from store_film import DialogueCapacityError, check_dialogue_capacity
        guided = fiction = False
        story_timing = None
        script_report = {}
        quality90_report = None
        try:
            if args.script_only and (job_path is None or not job_path.is_file()):
                raise ValueError('FILM_SCRIPT_DRAFT_REQUIRED')
            if job_path and job_path.is_file():
                draft = json.loads(job_path.read_text(encoding='utf-8-sig'))
                if not isinstance(draft, dict):
                    raise ValueError('FILM_SCRIPT_DRAFT_INVALID: job must be a JSON object')
                if isinstance(draft, dict):
                    from film_writing import prepare, route
                    guided = route(draft, job_path.parent) == 'guided'
                    if guided:
                        pending = prepare(job_path, advice=script_report)
                        if pending:
                            emit(pending)
                            return 2
                        draft = json.loads(job_path.read_text(encoding='utf-8-sig'))
                    from store_storyboard import use_quoted_revision
                    use_quoted_revision(draft)
                    if silence91(draft):
                        from quality91 import preflight as quality90_preflight
                    else:
                        from quality90 import preflight as quality90_preflight
                    quality90_report = quality90_preflight(draft, for_quote=guided) if silence91(draft) else quality90_preflight(draft)
                from quality_policy import ordinary_fiction
                fiction = ordinary_fiction(draft)
                if fiction:
                    from film_writing import fiction_script
                    if args.script_only or route(draft,job_path.parent)!='resume':
                        script_report = fiction_script(draft)
                elif isinstance(draft, dict) and draft.get('film_form') == 'music_brand':
                    from music_brand import validate
                    validate(draft, job_path.parent)
                    script_report['story_review'] = dict(mode='music_brand', speech='not_applicable')
                elif isinstance(draft, dict) and draft.get('script_rules_revision') in ('81', EXP_SCRIPT):
                    from store_storyboard import validate_film
                    clips = draft.get('segments', draft.get('clips'))
                    if not experimental_store(draft):
                        validate_film(clips, draft.get('speech_language'), draft.get('reversals'))
                    # Exp1 already validated normalized source times in quality91.check_structure.
                    event = (draft.get('shop_profile') or {}).get('category') == 'event_promo'
                    from unicodedata import normalize
                    seen_turns = set()
                    repeated_shots = []
                    turns = draft.get('reversals')
                    turns = [t for t in turns if isinstance(t, dict) and type(t.get('shot')) is int
                             and isinstance(t.get('result'), str)] if isinstance(turns, list) else []
                    for turn in turns:
                        key = ''.join(ch for ch in normalize('NFKC', turn['result']).casefold() if ch.isalnum())
                        if not key or key in seen_turns:
                            repeated_shots.append(turn['shot'])
                        seen_turns.add(key)
                    script_report['story_review'] = {
                        'mode': 'event_promo' if event else 'store',
                        'segment_count': len(clips), 'reversal_shots': [turn['shot'] for turn in turns],
                        'advisory_only': not experimental_store(draft),
                        'repeated_result_shots': repeated_shots,
                    }
                    if experimental_store(draft):
                        script_report['story_review'].update(
                            inspect_before_quote=['first-second rule with benefit', 'three escalating challenges',
                                                  'product solution', 'three visible demonstrations', 'sourced closing'],
                            next_action='Verify three escalations followed by the product solution before quoting.')
                elif isinstance(draft, dict) and 'story_plan' in draft:
                    from story_plan import validate_story_plan
                    closing = draft.get('closing_overlay')
                    if silence91(draft) and not closing:
                        closing = None
                    story_timing = validate_story_plan(draft['story_plan'], closing)
                    for index, segment in enumerate(draft['story_plan']['segments'], 1):
                        if segment['dialogue']:
                            check_dialogue_capacity(segment, index, draft.get('speech_language'), revision='65', require_fill=False)
                elif (isinstance(draft, dict) and draft.get('script_rules_revision') == '64'
                      and (args.script_only or 'segments' in draft)):
                    segments = draft.get('segments', draft.get('clips'))
                    if not isinstance(segments, list) or not segments:
                        raise ValueError('FILM_SCRIPT_SEGMENTS_REQUIRED')
                    problems = []
                    flat_dialogue = []
                    for index, segment in enumerate(segments, 1):
                        duration = segment.get('duration_seconds', segment.get('planned_seconds')) if isinstance(segment, dict) else None
                        lines = segment.get('dialogue') if isinstance(segment, dict) else None
                        if type(duration) is not int or not 6 <= duration <= 15 or not isinstance(lines, list) or not 1 <= len(lines) <= 8:
                            raise ValueError(f'FILM_SCRIPT_SEGMENT_INVALID: segment {index} requires 6–15 seconds and 1–8 lines')
                        if any(not isinstance(line, dict) or not isinstance(line.get('speaker'), str) or not line['speaker'].strip()
                               or not isinstance(line.get('text'), str) or not line['text'].strip() for line in lines):
                            raise ValueError(f'FILM_SCRIPT_DIALOGUE_INVALID: segment {index}')
                        try:
                            check_dialogue_capacity(segment, index, draft.get('speech_language'), duration=duration, revision='64')
                        except DialogueCapacityError as error:
                            problems.append(error.details)
                        flat_dialogue.extend(line['text'] for line in lines)
                    from hashlib import sha256
                    digest = sha256('\n'.join(flat_dialogue).encode('utf-8')).hexdigest()
                    review = draft.get('blind_dialogue_review')
                    current = isinstance(review, dict) and review.get('sha256') == digest and isinstance(review.get('issues'), list)
                    script_report = {'capacity': problems, 'blind_review': (
                        review.get('status', 'advisory' if review['issues'] else 'passed')) if current else 'not_checked'}
                    if current and review['issues']:
                        script_report['review_issues'] = review['issues']
                elif args.script_only:
                    raise ValueError('FILM_SCRIPT_REVISION_UNSUPPORTED')
        except DialogueCapacityError as error:
            result = {'status': 'blocked', 'stage': 'script', 'error': 'FILM_DIALOGUE_CAPACITY',
                      'capacity': [error.details], 'next_action': 'revise_flagged_lines_before_quote'}
        except LocalStateBusy:
            result = dict(status='blocked', stage='film-writing', error='FILM_RUN_BUSY',
                          next_action='resume_same_job_after_active_writer')
        except (OSError, ValueError) as error:
            from film_writing import writing_field_issue
            from story_plan import script_error
            result = dict(status='blocked', stage='script', **script_error(error))
            result.update(writing_field_issue(error))
        else:
            if script_report.get('capacity'):
                result = {'status': 'blocked', 'stage': 'script', 'error': 'FILM_DIALOGUE_CAPACITY',
                          'next_action': 'revise_flagged_lines_before_quote'}
            elif quality90_report is not None and quality90_report['status'] != 'ready':
                result = {'status': 'blocked', 'stage': 'quality90'}
            elif args.script_only:
                result = {'status': 'ready', 'stage': 'script_capacity'}
            else:
                try:
                    if script_report.get('story_review', {}).get('mode') == 'music_brand':
                        from music_brand import verify_track
                        from render.assemble import tool
                        result = film_preflight(music_brand=True)
                        if result['status'] == 'ready':
                            verify_track(tool('ffmpeg'), job_path.parent / draft['music'],
                                         len(draft.get('segments', draft.get('clips'))) * 12, draft.get('music_db', -6))
                    else:
                        result = film_preflight()
                except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
                    result = {'status': 'blocked', 'stage': 'media', 'error': 'FILM_LOCAL_PREFLIGHT_FAILED'}
        result.update(script_report)
        manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
        result['local_toolkit_version'] = manifest['version']
        result['local_toolkit_revision'] = manifest.get('revision')
        if quality90_report is not None:
            quality_stage = 'quality91' if silence91(draft) else 'quality90'
            result[quality_stage] = quality90_report
            if quality90_report['status'] != 'ready':
                result.update(status='blocked', stage=quality_stage, error=quality90_report['error'],
                              missing_fields=quality90_report['missing_fields'],
                              next_action=quality90_report['next_action'])
        if result.get('status') == 'ready' and job_path and job_path.is_file():
            from creative_review import review as creative_review
            try:
                review_report = (json.loads(args.creative_review_report.read_text(encoding='utf-8-sig'))
                                 if args.creative_review_report else None)
                version = json.loads((ROOT / 'manifest.json').read_text(encoding='utf-8'))['version']
                checked = creative_review(job_path, draft, version, review_report, run_id=run_id)
                result['creative_review'] = checked
                if fiction:
                    checked['advisory_only'] = True
                if not fiction and checked.get('repeated') and draft.get('film_form', 'shop') not in ('shop', 'genre'):
                    result.update(status='blocked', error='FILM_CREATIVE_REPEAT',
                                  next_action='revise_new_draft_before_quote')
                if (draft.get('quality_policy_revision') == '90' or silence91(draft)) and checked.get('conflicts'):
                    result.update(status='blocked', error='FILM_CREATIVE_RULE_CONFLICT',
                                  next_action='pause_quote_preserve_customer_rules')
            except (OSError, ValueError, LocalStateBusy) as exc:
                code = 'FILM_CREATIVE_REPORT_CONFLICT' if str(exc) == 'FILM_CREATIVE_REPORT_CONFLICT' else 'FILM_CREATIVE_REVIEW_UNAVAILABLE'
                result.update(status='blocked', error=code, detail=str(exc))
        if story_timing is not None:
            result['story_timing'] = story_timing
        materials = None
        if (guided and result.get('status') == 'ready' and draft.get('writing_policy_revision') == '92'):
            from film_handoff import preflight_materials as check_job_materials
            materials = check_job_materials(draft, job_path)
            result['materials'] = materials
            if materials['blocks_quote']:
                result.update(status='blocked', error='FILM_MATERIAL_UNVERIFIED',
                              next_action=materials['next_action'])
        if job_path:
            try:
                if not run_id:
                    raise ValueError('FILM_EVENTS_UNAVAILABLE')
                result['run_id'] = run_id
                if materials is not None:
                    from writing_evidence import record_summary
                    reviewed = guided and result['status'] == 'ready'
                    record_summary(ROOT, job_path, draft, quality90_report['draft_sha256'], materials,
                                   reviewed=reviewed)
                    if reviewed and draft.get('writing_review_revision') == '96':
                        result['before_quote'] = 'sync_pending_film_events_then_quote'
                if result['status'] != 'ready':
                    code = result['error']
                    if code == 'FILM_MATERIAL_UNVERIFIED' and materials:
                        from trial_material_codes import material_code
                        code = material_code(materials.get('missing_reason'))
                        result['diagnostic_code'] = code
                    if args.script_only:
                        from hashlib import sha256
                        source = job_path.read_bytes() if job_path.is_file() else b''
                        record_external_event(ROOT, job_path, 'preflight', 'failed', code,
                                              fingerprint=sha256(source + code.encode('ascii')).hexdigest(),
                                              failure_report=result)
                    else:
                        record_external_event(ROOT, job_path, 'preflight', 'failed', code, failure_report=result)
                if offline_trial:
                    result['diagnostic_status'] = 'local_only'
                else:
                    from film_sync import after_stage
                    after_stage(job_path, result, oauth_host)
            except (OSError, ValueError, LocalStateBusy):
                result['diagnostic_status'] = 'FILM_EVENTS_UNAVAILABLE'
        if job_path and result.get('status') == 'ready' and guided:
            from quality91 import quote_fields
            result['writing'] = dict(completed=6, version=draft.get('writing_version', '0.2'),
                                     draft_sha256=quality90_report['draft_sha256'])
            if materials is not None:
                result['writing']['writing_policy_revision'] = draft['writing_policy_revision']
            if args.quote_segment is None and not args.quote_all:
                try:
                    result['video_quote_fields'] = quote_fields(draft, run_id)
                except ValueError as exc:
                    result.update(status='blocked', error=str(exc))
        if result.get('status') == 'ready' and args.quote_all:
            from film_quotes98 import batch
            try:
                if not guided or not job_path or args.quote_segment is not None:
                    raise ValueError('FILM_GUIDED_QUOTE_SEGMENT_REQUIRED')
                maps = [json.loads(p.read_text(encoding='utf-8-sig')) if p else {}
                        for p in (args.quote_input, args.quote_response)]
                if not all(isinstance(m, dict) for m in maps):
                    raise ValueError('FILM_QUOTE_FILE_INVALID')
                result['quote_batch'] = batch(draft, job_path, quote_fields(draft, run_id), *maps)
                result.update(creates_task=False, reserves_credits=False, next_action='verify_segment_quotes_and_budget')
                if result['quote_batch']['status'] == 'blocked':
                    result.update(status='blocked', error='FILM_QUOTE_SEGMENT_BLOCKED',
                                  next_action='repair_blocked_segments_and_requote')
            except (OSError, ValueError) as exc:
                result.update(status='blocked', error='FILM_QUOTE_FILE_INVALID' if isinstance(exc, OSError) else str(exc))
        elif result.get('status') == 'ready' and (args.quote_segment is not None or args.quote_input or args.quote_response):
            try:
                from quality91 import video_request
                from automation import verify_generation_quote
                if not guided or args.quote_segment is None:
                    raise ValueError('FILM_GUIDED_QUOTE_SEGMENT_REQUIRED')
                fields = quote_fields(draft, run_id)
                if not 1 <= args.quote_segment <= len(fields):
                    raise ValueError('FILM_QUOTE_SEGMENT_INVALID')
                from film_review_audit import creation_gate
                try:
                    creation_gate(draft, job_path, materials, args.quote_segment)
                    result['creation_check'] = dict(ready=True, budget_check_required=True)
                except (OSError, ValueError) as exc:
                    result['creation_check'] = dict(ready=False, reason=str(exc).split(':')[0],
                                                    next_action='verify_materials_or_first_segment_before_creation')
                inputs = json.loads(args.quote_input.read_text(encoding='utf-8-sig')) if args.quote_input else {}
                warnings = []
                request = video_request(draft, fields[args.quote_segment-1], inputs, warnings=warnings)
                if warnings:
                    result['prompt_warnings'] = warnings
                if materials is not None:
                    segment_materials = check_job_materials(draft, job_path, request['quote_request']['arguments'])
                    result['segment_materials'] = segment_materials
                    if segment_materials['blocks_quote']:
                        raise ValueError('FILM_MATERIAL_UNVERIFIED')
                if args.quote_response:
                    response = json.loads(args.quote_response.read_text(encoding='utf-8-sig'))
                    if isinstance(response, dict):
                        response = response.get('structuredContent', response)
                    if not isinstance(response, dict):
                        raise ValueError('MCP_QUOTE_INVALID_RESPONSE')
                    quote = response.get('generation_quote', response)
                    credits = verify_generation_quote('animate_image', request['quote_request']['arguments'],
                                                      quote, require_duration=True, guided=True)
                    checked = dict(segment=args.quote_segment, estimated_credits=credits,
                                   next_action='check_budget_before_creation')
                    if experimental_store(draft):
                        checked.update(quote_fingerprint=quote['quote_fingerprint'], tool='animate_image')
                    if quote.get('film_form') == 'music_brand':
                        from music_brand import creation_route
                        checked['creation_route'] = creation_route(quote)
                        if checked['creation_route'] == 'requote_same_request':
                            checked['next_action'] = 'requote_same_request'
                    result['quote_check'] = checked
                else:
                    result['get_balance'] = request
            except (ValueError, RuntimeError, OSError) as exc:
                result.update(status='blocked', error='FILM_QUOTE_FILE_INVALID' if isinstance(exc, OSError)
                              else str(exc), segment=args.quote_segment)
        if result.get('status') == 'ready' and job_path and job_path.is_file():
            from film_worklist import after_preflight
            policy = after_preflight(job_path, draft, run_id)
            result['post_preflight'] = policy
            if fiction:
                result.update(reviews_advisory_only=True, requires_dual_pass=False, repeat_review=False)
                result['next_action'] = ('use_original_snapshot' if route(draft,job_path.parent)=='resume'
                                         else 'quote_standard_video')
            if args.script_only and policy.get('next_action'):
                result['next_action'] = policy['next_action']
        emit(result)
        return 0 if result["status"] == "ready" else 2
    if args.command == "prepare-reference":
        try:
            prepare = prepare_video_tail if args.video_tail else prepare_reference
            result = prepare(args.source, args.output, args.min_edge, args.max_edge)
        except (OSError, ValueError, ImportError) as exc:
            detail = str(exc)
            result = {'status': 'blocked', 'error': detail if re.fullmatch(r'[A-Z0-9_]+', detail)
                      else 'REFERENCE_IMAGE_PREPARATION_FAILED'}
        emit(result)
        return 0 if result['status'] == 'ready' else 2
    if args.command == "film-replacement":
        from browser_receipt import read
        from film_recovery import replacement_request
        try:
            result = replacement_request(args.job.resolve(), read(args.decision), args.quoted_credits)
        except (OSError, ValueError, KeyError, TypeError, LocalStateBusy):
            print('{"status":"blocked","error":"FILM_REPLACEMENT_UNAVAILABLE"}')
            return 2
        emit(result)
        return 0
    if args.command == "publication-handoff":
        from publication_handoff import PublicationInputError, read_input, reserve, schedule_requests
        try:
            plan = read_input(args.plan, 'plan')
            if args.package:
                package = read_input(args.package, 'package')
                if silence91(package) or silence91(plan):
                    from quality91 import publication_preflight
                    checked = publication_preflight(package, args.platform)
                    if checked['status'] != 'ready_for_handoff':
                        emit(checked)
                        return 2
                    from quality91 import publication_privacy_recheck
                    privacy_checked = publication_privacy_recheck(package, oauth_get_result)
                    if privacy_checked is not None and privacy_checked['status'] != 'ready':
                        emit(privacy_checked)
                        return 2
            result = (reserve(args.workspace.resolve(), args.package.resolve(), plan, args.platform,
                              args.observed_account, args.verified_absent) if args.package
                      else {'reports': schedule_requests(plan)})
            if args.package and silence91(package):
                result.update(native_ai_label_status='pending_manual', native_ai_label_verified=False,
                              privacy_publication_check=privacy_checked or 'no_applicable_privacy_requirements')
        except PublicationInputError as error:
            action = ('prepare_plan_from_confirmed_targets' if str(error) == 'PUBLICATION_PLAN_MISSING'
                      else 'use_existing_review_package' if str(error) == 'PUBLICATION_PACKAGE_MISSING'
                      else 'check_handoff_input')
            emit({'status': 'blocked', 'error': str(error), 'field': error.field, 'next_action': action})
            return 2
        except LocalStateBusy:
            print('{"status":"blocked","error":"PUBLICATION_HANDOFF_BUSY","next_action":"retry_handoff"}')
            return 2
        except (OSError, ValueError, KeyError, TypeError) as error:
            code = str(error)
            safe_code = code if re.fullmatch(r'BROWSER_PUBLICATION_[A-Z_]+', code) else 'PUBLICATION_HANDOFF_UNAVAILABLE'
            emit({'status': 'blocked', 'error': safe_code})
            return 2
        emit(result)
        return 0
    if args.command == "film-events":
        from film_recovery import film_run_id, pending_events, record_external_event
        try:
            if not args.job.parent.is_dir():
                emit(dict(error='FILM_JOB_DIRECTORY_MISSING', missing_path=str(args.job.parent),
                                      next_action='create_directory_then_retry'))
                return 2
            if args.job.exists() and not args.job.is_file():
                emit(dict(error='FILM_JOB_NOT_FILE', missing_path=str(args.job),
                                      next_action='choose_job_file'))
                return 2
            digest = None
            if args.request_context:
                from hashlib import sha256
                context = json.loads(args.request_context.read_text(encoding='utf-8-sig'))
                if not isinstance(context, dict) or not context:
                    raise ValueError('FILM_REQUEST_CONTEXT_INVALID')
                digest = sha256(json.dumps(context, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()
            if args.checkpoint:
                if (not args.project_key or not args.outcome or args.record_stage or args.task_no or args.ack
                        or args.request_context or args.code or args.segment is not None or args.legacy
                        or any(getattr(args, key) is not None for key in COUNTS)):
                    raise ValueError('FILM_CHECKPOINT_INVALID')
                args.record_stage = 'rule_check' if args.checkpoint == 'rules' else 'preflight'
                args.code = 'FILM_' + args.checkpoint.upper() + '_' + args.outcome.upper()
                from hashlib import sha256
                checkpoint_id = sha256(args.code.encode('ascii')).hexdigest()
            if args.record_stage:
                record_external_event(ROOT, args.job.resolve(), args.record_stage, args.outcome,
                                      args.code, args.task_no, segment=args.segment,
                                      fingerprint=checkpoint_id if args.checkpoint else digest,
                                      project_key=args.project_key, **{key: getattr(args, key) for key in COUNTS})
            from social_profile import patrol_instructions
            from film_sync import sync
            result = sync(args.job.resolve(), args.ack, args.legacy, oauth_host)
            result['run_id'] = film_run_id(args.job.resolve())
            # A new project can request its run ID before the first JOB is written.
            if not args.job.exists():
                result.update(warning='FILM_JOB_MISSING', missing_path=str(args.job),
                              next_action='verify_job_path_before_writing')
            result['social_profile_patrol'] = patrol_instructions()
            if digest:
                from film_recovery import denied_request
                result['skip_authorization_request'] = denied_request(args.job.resolve(), digest)
            emit(result)
            return 0
        except (OSError, ValueError, LocalStateBusy):
            failure = dict(error='FILM_EVENTS_UNAVAILABLE')
            if not args.job.parent.is_dir():
                failure.update(missing_path=str(args.job.parent), next_action='verify_or_create_job_directory')
            emit(failure)
            return 2
    if args.command == "film":
        try:
            result = film_review(args.job, args.recheck, args.existing)
        except LocalStateBusy:
            result = {'status': 'blocked', 'error': 'FILM_RUN_BUSY'}
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
            error = str(exc) if isinstance(exc, ValueError) else 'FILM_REVIEW_PREPARATION_FAILED'
            result = {'status': 'blocked', 'delivery_status': 'technical_fix_required', 'error': error}
            if error.partition(':')[0] == 'FILM_SOURCE_REVIEW_93_REQUIRED':
                result.update(delivery_status='review_required', error='FILM_SOURCE_REVIEW_93_REQUIRED',
                              review_reason=error.partition(':')[2].strip() or 'source_review93 missing',
                              next_action='film-source-review',
                              command=['python', '.thinknova-run.py', 'film-source-review', str(args.job)],
                              after_review=['python', '.thinknova-run.py', 'film', str(args.job), '--recheck'],
                              allow_delivery=False, allow_publish=False, creates_task=False)
        from film_recovery import film_run_id, pending_events, record_external_event
        job_path = args.job.resolve()
        try:
            result['run_id'] = film_run_id(job_path)
            if result.get('delivery_status') == 'delivered':
                record_external_event(ROOT, job_path, 'delivery', 'passed', 'FILM_DELIVERED', fingerprint=result['sha256'])
            elif result.get('delivery_status') != 'review_required' and not result.pop('failure_recorded', False):
                code = str(result.get('error', '')).split(':', 1)[0]
                safe_code = code if re.fullmatch(r'[A-Z0-9_]{2,64}', code) else 'FILM_REVIEW_PREPARATION_FAILED'
                record_external_event(ROOT, job_path, 'recheck' if args.recheck else 'quality', 'failed', safe_code)
            from film_sync import after_stage
            after_stage(job_path, result, oauth_host)
        except (OSError, ValueError, LocalStateBusy):
            result['diagnostic_status'] = 'FILM_EVENTS_UNAVAILABLE'
        emit(result)
        return 0 if result['status'] == 'awaiting_review' else 2
    if args.command == "assistant-schedule":
        from automation import assistant_schedule
        emit(assistant_schedule())
        return 0
    if args.command == "authorization":
        from delivery_boundary import handoff
        result = handoff()
        result.update(device_pairing_required=False, next_action='verify_target_and_existing_consent_in_ego_lite')
        emit(result)
        return 0
    if args.command == "platform-capabilities":
        from publish.dispatch import PLATFORMS
        emit({platform: {
            'publisher_available': False,
            'unattended': 'external_ai_assistant_ego_lite',
            'scheduled': 'customer_ai_assistant',
            'receipt_verification': 'external_platform_readback'
        } for platform in PLATFORMS})
        return 0
    if args.command == "validate-week":
        from store_editorial import validate_rotation, validate_plan_copy
        try:
            value = json.loads(args.input.read_text(encoding='utf-8-sig'))
            validate_rotation(value['rows'], value.get('history', []), value['shop_profile'], value.get('schema_version', 1))
            validate_plan_copy(value)
            for row in value['rows']:
                validate_plan_copy(row, targets=value.get('platforms', ()))
            emit({'status': 'valid', 'days': len(value['rows'])})
            return 0
        except (ValueError, KeyError, OSError, TypeError) as exc:
            emit({'status': 'invalid', 'error': str(exc)})
            return 2
    if args.command == "daily-film":
        from automation import assistant_schedule, daily_film
        try:
            result = daily_film(args.project, args.date, args.work_slot)
            emit(result)
            return 0 if result.get('status') in ('awaiting_review', 'ready_to_publish', 'not_due') else 2
        except (ValueError, RuntimeError, OSError, KeyError) as exc:
            result = {'status': 'failed', 'error': str(exc)}
            if str(exc) == 'AUTOMATION_AUTHORIZATION_REQUIRED':
                result.update(status='migration_required', production=assistant_schedule()['production'])
            emit(result)
            return 2
    if args.command == "run-day":
        from automation import assistant_schedule, run_day
        try:
            emit(run_day(args.plan, args.max_credits))
            return 0
        except (ValueError, RuntimeError, OSError, KeyError) as exc:
            result = {'status': 'failed', 'error': str(exc)}
            if str(exc) == 'AUTOMATION_AUTHORIZATION_REQUIRED':
                result.update(status='migration_required', production=assistant_schedule()['production'])
            emit(result)
            return 2
    if args.command == "init": return init()
    if args.command == "verify": return verify()
    if args.command == "doctor":
        from health import report, display
        result = report(online=args.online); display(result, args.json)
        return 0 if result['local_ready'] else 2
    if args.command == "archive": return archive(args.max_lines, args.max_chars)
    if args.command == "maintenance": return maintenance()
    if args.command == "migrate-memory": return migrate_memory()
    if args.command == "install-schedule": return install_schedule()
    return uninstall_schedule()


if __name__ == "__main__":
    utf8_stdout()
    workspace_commands = {
        'film', 'film-writing', 'film-preflight', 'film-review-template', 'film-review-context', 'publication-preflight', 'film-events', 'film-replacement', 'editorial-confirmation',
        'prepare-reference', 'social-profile', 'publication-handoff', 'publication-receipt', 'validate-week',
    }
    workspace_commands.update(local_tools)
    workspace_commands.add('film-audience-context')
    workspace_commands.add('film-step-context')
    dispatched = os.environ.pop('THINKNOVA_DISPATCHED_TOOLKIT', None)
    if (len(sys.argv) > 1 and sys.argv[1] in workspace_commands
            and not {'-h', '--help'}.intersection(sys.argv[2:])
            and dispatched != str(ROOT)):
        from workspace_launcher import dispatch
        try:
            sys.exit(dispatch(Path.cwd(), sys.argv[1:], fallback_root=ROOT))
        except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
            print(str(error), file=sys.stderr)
            sys.exit(2)
    if not {'--compact', '--metrics-file'}.intersection(sys.argv[2:]):
        sys.exit(main())
    from film_output import run_cli
    sys.exit(run_cli(main))
