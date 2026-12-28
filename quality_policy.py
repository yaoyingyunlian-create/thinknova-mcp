"""Versioned store-film decisions. Unknown recognition is a warning under policy 58."""
import math
import re

HARD_CODES = {'S1', 'S1a', 'S1b', 'S1d', 'FILM_STORE_RESOLUTION', 'FILM_DURATION',
              'MEDIA_DECODE_FAILED', 'MEDIA_BLACK', 'S3_NEAR_SILENT', 'FILM_DIALOGUE_MISMATCH'}
NATIVE_VERSION = 'native_dialogue_v1'
NATIVE_WARNINGS = {'FILM_PACE_OUTSIDE_LIMIT', 'FILM_PACE_UNAVAILABLE', 'FILM_SENTENCE_PAUSE',
                   'FILM_SPEECH_GAP', 'FILM_SEGMENT_SPEECH_GAP', 'SPEECH_CHECK_PENDING',
                   'FILM_DIALOGUE_REVIEW_REQUIRED', 'FILM_CAPTION_ALIGNMENT_PENDING'}
THERMAL_VISUAL_CHECKS = {'skin_burn_like', 'unauthorized_logo_or_text', 'same_scene_drift'}


EXP_SCRIPT = '81-exp1'
EXP_QUALITY = '91-exp1'


def experimental_store(job):
    script = job.get('script_rules_revision') == EXP_SCRIPT
    quality = job.get('quality_policy_revision') == EXP_QUALITY
    if script != quality:
        raise ValueError('FILM_EXPERIMENT_REVISION_MISMATCH')
    if script and (job.get('film_profile', 'store_v2') != 'store_v2'
                   or job.get('film_form', 'genre') not in ('shop', 'genre')
                   or (job.get('shop_profile') or {}).get('category') == 'event_promo'
                   or job.get('story_narrative', False) is not False or 'story_plan' in job or job.get('event_promo')
                   or 'automation_run_id' in job or 'film_rules_revision' in job):
        raise ValueError('FILM_EXPERIMENT_STORE_ONLY')
    return script


def require_experiment_rules(job):
    # Local snapshot is guidance only. The API authorizes the actual user/project.
    if experimental_store(job):
        info = job.get('store_film_experiment')
        if not isinstance(info, dict) or info.get('eligible') is not True:
            raise ValueError('MCP_STORE_EXPERIMENT_NOT_AUTHORIZED: read get_content_rules for this project')
        if not isinstance(job.get('project_key'), str) or not re.fullmatch('[a-z][a-z0-9_-]{0,47}', job['project_key']):
            raise ValueError('FILM_EXPERIMENT_PROJECT_REQUIRED')


def silence91(job):
    return isinstance(job, dict) and job.get('quality_policy_revision') in ('91', EXP_QUALITY)


def check_playback_receipt(revision, proof):
    actual = str(proof.get('script_rules_revision'))
    if str(revision) not in ('81', EXP_SCRIPT) and actual not in ('81', EXP_SCRIPT):
        return
    source = proof.get('source_edit_seconds')
    output = proof.get('duration_seconds')
    if (actual != (EXP_SCRIPT if revision == EXP_SCRIPT else '81') or proof.get('final_playback_rate') != 1.25
            or not all(type(n) in (int, float) and math.isfinite(n) and n > 0 for n in (source, output))
            or abs(output - source / 1.25) > max(0.35, source / 1.25 * 0.01)):
        raise ValueError('FILM_81_PLAYBACK_UNVERIFIED: render the original clips with film job.json')


def unavailable_shot_advice(clip):
    """Explain old and new advisory receipts without changing any approval."""
    if not isinstance(clip, dict) or 'segment_review' in clip:
        return None
    review = clip.get('shot_review')
    task = clip.get('task_id') or clip.get('task_no')
    if (not isinstance(review, dict) or review.get('status') != 'needs_review'
            or review.get('code') != 'FILM_REVIEW_ENGINE_NOT_CONFIGURED'
            or review.get('scope') not in (None, 'advisory', 'thermal')
            or review.get('blocking_checks') or review.get('delivery_disposition') == 'hold_segment'
            or review.get('blocks_assembly') or review.get('blocks_publication')
            or (review.get('task_id') and review['task_id'] != task)):
        return None
    return dict(code=review['code'], task_id=task, blocks_assembly=False, blocks_publication=False,
                next_action='continue_with_original_and_required_checks')


def thermal_review_decision(clip, source_digest):
    review = clip.get('shot_review')
    if not isinstance(review, dict) or review.get('scope') != 'thermal':
        return None
    bound = bool(clip.get('task_id') and review.get('task_id') == clip['task_id']
                 and source_digest and review.get('source_sha256') == source_digest)
    checks = review.get('checks')
    if (bound and review.get('status') == 'fail' and review.get('delivery_disposition') == 'hold_segment'
            and isinstance(checks, dict)):
        failed = []
        declared = review.get('blocking_checks')
        for code in sorted(THERMAL_VISUAL_CHECKS):
            if isinstance(declared, list) and code not in declared:
                continue
            if code == 'same_scene_drift' and not (review.get('reference_digests') or {}).get(review.get('same_scene_reference_asset_id')):
                continue
            item = checks.get(code)
            if (isinstance(item, dict) and item.get('status') == 'fail'
                    and type(item.get('start_ms')) is int and type(item.get('end_ms')) is int
                    and 0 <= item['start_ms'] < item['end_ms']):
                failed.append({'check': code, 'start_ms': item['start_ms'], 'end_ms': item['end_ms']})
        if failed:
            return {'status': 'hold_segment', 'findings': failed}
    if bound and review.get('status') == 'pass' and review.get('delivery_disposition', 'clear') == 'clear':
        return {'status': 'clear'}
    return {'status': 'needs_recheck', 'reason': review.get('code') or (
        'FILM_VISUAL_REVIEW_BINDING_UNVERIFIED' if not bound and review.get('source_sha256') else 'FILM_VISUAL_REVIEW_PENDING')}


def thermal_review_failure(index, decision):
    findings = ', '.join(f"{item['check']} ({item['start_ms'] / 1000:g}–{item['end_ms'] / 1000:g}s)"
                         for item in decision['findings'])
    return f'FILM_THERMAL_SHOT_REVIEW_FAILED: clip {index}: {findings}'


def native(value):
    return isinstance(value, dict) and value.get('version') == NATIVE_VERSION


def ordinary_fiction(job):
    # Titles and prompts do not establish a project's purpose.
    rules = job.get('content_rules') or {}
    if not isinstance(rules, dict) or rules.get('project_key', job.get('project_key')) != job.get('project_key'):
        return False
    purposes = [v for v in (job.get('project_purpose'), rules.get('project_purpose')) if v is not None]
    if purposes and any(p != 'fiction' for p in purposes):
        return False
    if not purposes and job.get('film_profile') != 'fiction':
        return False
    for key, flag in (('writing_policy','applicable'), ('store_film_defaults','applies_to_project')):
        policy = rules.get(key) or {}
        if not isinstance(policy, dict) or policy.get(flag):
            return False
    return (job.get('film_profile') in (None, 'standard', 'fiction')
            and job.get('film_form') not in ('shop', 'music_brand', 'event_promo')
            and not any(job.get(k) for k in ('story_narrative', 'story_plan', 'event_promo', 'shop_profile',
                                            'writing_policy_revision', 'quality_policy_revision', 'automation_run_id'))
            and not store_job(job) and str(job.get('script_rules_revision')) not in ('81', EXP_SCRIPT)
            and not experimental_store(job))


def store_job(job):
    if 'film_profile' in job:
        return job['film_profile'] == 'store_v2'
    return (job.get('film_schema_version') == 3 and job.get('short_dialogue_seconds') is not None
            and job.get('dialogue_segment_count') is not None
            and (job.get('film_rules_revision') == '2.4' or job.get('script_rules_revision') in ('59', '60', '64', '65', '81', EXP_SCRIPT)))


def native_film(job):
    return job.get('film') is True or store_job(job)


def check_film_audio_inputs(job):
    if not native_film(job):
        return
    for index, clip in enumerate(job.get('clips', []), 1):
        if isinstance(clip, dict) and (clip.get('voice') or clip.get('audio') == 'mute'):
            raise ValueError(f'FILM_NATIVE_AUDIO_REQUIRED: clip {index}; use the original generated video and its original audio')


def store_policy(value=None):
    if isinstance(value, dict) and (value.get('version') in ('58', NATIVE_VERSION)
                                  or value.get('audio_source') == 'legacy_processing'):
        return value
    return {'version': NATIVE_VERSION, 'audio_source': 'video_original', 'speech_unknown_action': 'warn'}


def enabled(value):
    return isinstance(value, dict) and value.get('version') in ('58', NATIVE_VERSION)


def agreement(score):
    if score is None:
        return 'warn', 'SPEECH_CHECK_PENDING'
    if score < 0.3:
        return 'fail', 'FILM_DIALOGUE_MISMATCH'
    return ('warn', 'FILM_DIALOGUE_REVIEW_REQUIRED') if score < 0.8 else ('pass', 'DIALOGUE_MATCH')


def receipt(policy, diagnostics):
    unknown = any(item['code'] in ('SPEECH_CHECK_PENDING', 'FILM_PACE_UNAVAILABLE', 'FILM_CHECK_TIMEOUT', 'FILM_CAPTION_ALIGNMENT_PENDING')
                  for item in diagnostics)
    return {'quality_policy_version': policy.get('version', 'legacy'), 'warnings': diagnostics,
            'speech_status': 'unknown' if unknown else 'checked', 'checks_completed': not unknown}
