"""Preserved role constraints and local source binding, not an offline authenticity oracle."""
import hashlib
import json
import math
from pathlib import Path
import re
import time
import unicodedata
from quality_policy import silence91


def normalize(value):
    if (not isinstance(value, dict) or set(value) != {'version', 'rules'}
            or type(value['version']) is not int or value['version'] != 1
            or not isinstance(value['rules'], list) or not 1 <= len(value['rules']) <= 8):
        raise ValueError('FILM_PRIVACY_REQUIREMENTS_INVALID')
    result = []
    limits = dict(role=50, appearance=240, restriction=40, original=500, source_reference=200)
    for rule in value['rules']:
        if not isinstance(rule, dict) or set(rule) != set(limits):
            raise ValueError('FILM_PRIVACY_REQUIREMENTS_INVALID')
        if any(not isinstance(rule[k], str) or not rule[k].strip() or len(rule[k]) > maximum
               or any(unicodedata.category(char) in ('Cc', 'Cf') for char in rule[k])
               for k, maximum in limits.items()):
            raise ValueError('FILM_PRIVACY_REQUIREMENTS_INVALID')
        if rule['restriction'] not in ('no_front_face', 'no_identifiable_face'):
            raise ValueError('FILM_PRIVACY_REQUIREMENTS_INVALID')
        result.append({key: rule[key].strip() for key in limits})
    return dict(version=1, rules=result)


def digest(requirements):
    return hashlib.sha256(json.dumps(normalize(requirements), ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def blocked(code, **extra):
    return dict(status='blocked', error=code, next_action='review_same_asset_before_delivery', **extra)


def original_video(result, job, task, asset=None):
    """Only an authenticated successful result can identify the original video."""
    if (result.get('task_id') != task or result.get('status') != 'succeeded'
            or not re.fullmatch('[a-f0-9]{32}', job.get('film_run_id') or '')
            or any(result.get(k, job[k]) != job[k] for k in ('project_key', 'film_run_id'))):
        return None
    videos = [v for v in result.get('assets', []) if v.get('type') == 'video'
              and (asset is None or v.get('asset_id') == asset)]
    if len(videos) != 1 or not re.fullmatch('asset_[A-Za-z0-9_]{1,58}', videos[0].get('asset_id') or ''):
        return None
    video = videos[0]
    if any(video.get(k, expected) != expected for k, expected in (
            ('task_id', task), ('project_key', job['project_key']), ('film_run_id', job['film_run_id']))):
        return None
    return video


RETRY_LATER = ('MCP_PRIVACY_ENGINE_NOT_CONFIGURED', 'MCP_PRIVACY_REVIEW_BUSY')


def retry_reason(value):
    if isinstance(value, dict):
        for k in ('code', 'reason_code', 'error_code', 'error'):
            if value.get(k) in RETRY_LATER:
                return value[k]
    return None


def review_missing(result, job, task, asset):
    summary = result.get('privacy_review')
    if summary is None:
        return True
    if not isinstance(summary, dict):
        return False
    report = video_report(result, task, asset)
    if report and type(report.get('expires_at')) in (int, float) and report['expires_at'] <= time.time():
        summary = report
    elif summary.get('status') not in ('needs_review', 'missing', 'expired'):
        return False
    expected = dict(task_id=task, asset_id=asset, stage='video', project_key=job['project_key'],
                    film_run_id=job['film_run_id'], requirements_sha256=digest(job['privacy_requirements']))
    return all(summary.get(k, v) == v for k, v in expected.items())


def video_report(result, task, asset):
    """Only select the authenticated result's own video, never a sibling's receipt."""
    if result.get('task_id') != task or result.get('status') != 'succeeded':
        return None
    summary = result.get('privacy_review')
    if not isinstance(summary, dict) or summary.get('status') != 'pass' or summary.get('blocks_delivery'):
        return None
    reports = summary.get('assets', [summary])
    if not isinstance(reports, list):
        return None
    matches = [r for r in reports if isinstance(r, dict) and r.get('asset_id') == asset]
    if len(matches) != 1:
        return None
    report = matches[0]
    if (report.get('task_id') != task or report.get('stage') != 'video'
            or report.get('status') != 'pass' or report.get('blocks_delivery')
            or any(summary[k] != v for k, v in report.items() if k in summary and k != 'next_action')):
        return None
    return report


def validate(job, media=False, base=None, *, direct=False):
    if not silence91(job):
        return None
    raw = job.get('privacy_requirements')
    if raw is None:
        known = json.dumps({key: job.get(key) for key in ('prohibitions', 'customer_restrictions', 'visual_constraints', 'restrictions')},
                           ensure_ascii=False)
        if job.get('privacy_review_required') or re.search(
                r'不.{0,8}[脸臉]|no.{0,20}face|hide.{0,12}face|jangan.{0,20}muka|'
                r'顔.{0,8}(?:禁止|出さ)|얼굴.{0,8}(?:금지|않)|không.{0,16}(?:mặt|khuôn)|'
                r'ไม่.{0,16}หน้า|no.{0,12}rostro', known, re.I):
            return blocked('FILM_PRIVACY_REQUIREMENTS_UNMAPPED')
        return None
    try:
        requirements = normalize(raw)
    except (ValueError, TypeError):
        return blocked('FILM_PRIVACY_REQUIREMENTS_INVALID')
    if not media:
        return dict(status='ready', first_frame_review_required=True, review_before_delivery=True,
                    requirements_sha256=digest(requirements), semantic_understanding_verified=False)
    clips = job.get('clips', job.get('segments'))
    if not isinstance(clips, list) or not clips:
        return blocked('FILM_PRIVACY_REVIEW_REQUIRED')
    for index, clip in enumerate(clips, 1):
        if not isinstance(clip, dict):
            return blocked('FILM_PRIVACY_REVIEW_REQUIRED', segment=index)
        report = clip.get('privacy_review')
        task = clip.get('task_id') or clip.get('task_no')
        if not task and not clip.get('file') and not clip.get('asset_id') and not report:
            return dict(status='blocked', error='FILM_PRIVACY_TASK_UNBOUND', segment=index,
                        next_action='check_original_request_before_quote')
        if not isinstance(report, dict):
            return blocked('FILM_PRIVACY_REVIEW_REQUIRED', segment=index)
        expiry = report.get('expires_at')
        valid = (report.get('status') == 'pass' and report.get('stage') == 'video'
                 and report.get('review_source') == 'managed_engine'
                 and not report.get('blocks_delivery')
                 and isinstance(task, str) and re.fullmatch(r'task_[A-Za-z0-9_-]{1,59}', task)
                 and (not clip.get('task_no') or clip['task_no'] == task) and report.get('task_id') == task
                 and isinstance(job.get('film_run_id'), str) and job['film_run_id']
                 and (not direct or re.fullmatch(r'[a-f0-9]{32}', job['film_run_id']))
                 and isinstance(job.get('project_key'), str) and re.fullmatch(r'[a-z][a-z0-9_-]{0,47}', job['project_key'])
                 and report.get('film_run_id') == job.get('film_run_id')
                 and report.get('project_key') == job.get('project_key')
                 and report.get('requirements_sha256') == digest(requirements)
                 and isinstance(report.get('asset_id'), str) and re.fullmatch(r'asset_[A-Za-z0-9_]{1,58}', report['asset_id'])
                 and ((not direct and not clip.get('asset_id')) or clip.get('asset_id') == report['asset_id'])
                 and isinstance(report.get('receipt_id'), str)
                 and re.fullmatch(r'[a-f0-9]{48}', report['receipt_id'])
                 and type(expiry) in (int, float) and expiry > time.time() and (type(expiry) is int or math.isfinite(expiry))
                 and report.get('sampled_review') is True and report.get('every_frame_verified') is False)
        if not valid:
            return blocked('FILM_PRIVACY_REVIEW_REQUIRED', segment=index)
        path = clip.get('file')
        if not isinstance(path, str) or not path:
            return blocked('FILM_PRIVACY_SOURCE_UNAVAILABLE', segment=index)
        source = Path(path)
        if not source.is_absolute():
            source = Path(base or '.') / source
        try:
            sha = hashlib.sha256()
            with source.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    sha.update(chunk)
        except OSError:
            return blocked('FILM_PRIVACY_SOURCE_UNAVAILABLE', segment=index)
        if sha.hexdigest() != report.get('source_sha256'):
            return blocked('FILM_PRIVACY_SOURCE_CHANGED', segment=index)
    return dict(status='ready', source_binding_checked=True, sampled_review=True, every_frame_verified=False,
                receipt_authenticity='recheck_via_authenticated_get_result_before_publication')
