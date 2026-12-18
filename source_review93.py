"""Local source samples and customer assistant attestations, never an automatic pass."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import tempfile

from file_integrity import sha256
from quality91 import source_clips, writing93

CHECKS = ('product_use', 'face_continuity', 'audio_video_sync', 'previous_similarity')
ERROR = 'FILM_SOURCE_REVIEW_93_REQUIRED'


def require(ok):
    if not ok:
        raise ValueError(ERROR)


def media(args):
    try:
        result = subprocess.run(args, capture_output=True, timeout=45, check=True)
    except subprocess.SubprocessError as exc:
        raise ValueError(ERROR + ': media probe or sampling failed') from exc
    require(result.stdout)
    return result.stdout


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def sample(job, base, folder=None):
    require(writing93(job) and (job.get('project_key') is None or filled(job.get('project_key'))) and
            isinstance(job.get('clips'), list) and job['clips'])
    previous = job.get('previous_video93')
    require(filled(previous) or (previous is None and job.get('first_film93') is True))
    prior = None
    if previous:
        path = (Path(base) / previous).resolve()
        require(path.is_file() and not job.get('first_film93'))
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
        frames = []
        for n, fraction in enumerate((.1, .5, .9)):
            at = round(start + span * fraction, 3)
            image = media(['ffmpeg', '-nostdin', '-v', 'error', '-ss', str(at), '-i', str(path),
                           '-map', '0:V:0', '-frames:v', '1', '-vf', 'scale=480:-2', '-c:v', 'png', '-threads', '1',
                           '-f', 'image2pipe', '-'])
            name = f'{index}-{n}.png'
            if folder:
                (folder / name).write_bytes(image)
            frames.append(dict(at=at, name=name, sha256=hashlib.sha256(image).hexdigest()))
        rows.append(dict(task_id=task, source_sha256=sha256(path), start=start, end=start + span,
                         frames=frames, checks={k: {'status': 'pending', 'evidence': ''} for k in CHECKS}))
    return dict(project_key=job.get('project_key') or 'default', previous=prior, clips=rows, reviewer='customer_ai_assistant')


def verify(job, base):
    if not writing93(job):
        return None
    report = job.get('source_review93')
    require(isinstance(report, dict))
    expected = sample(job, base)
    rows = report.get('clips')
    require(isinstance(rows, list) and len(rows) == len(expected['clips']))
    for row, target in zip(rows, expected['clips']):
        checks = row.get('checks') if isinstance(row, dict) else None
        require(isinstance(checks, dict) and set(checks) == set(CHECKS))
        for key, check in checks.items():
            status = 'first_film' if key == 'previous_similarity' and not expected['previous'] else 'pass'
            require(isinstance(check, dict) and check.get('status') == status and filled(check.get('evidence')))
        target['checks'] = checks
    require(digest(report) == digest(expected))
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
            and receipt.get('source_review93_sha256') == package.get('source_review93_sha256') == verify(job, path.parent))


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('job', type=Path)
    args = parser.parse_args(argv)
    path = args.job.resolve()
    job = json.loads(path.read_text(encoding='utf-8-sig'))
    require(isinstance(job, dict) and writing93(job))
    folder = Path(tempfile.mkdtemp(prefix='review93-', dir=path.parent))
    report = sample(job, path.parent, folder)
    print(json.dumps(dict(status='review_required', samples=str(folder), source_review93=report),
                     ensure_ascii=False))
    return 0
