"""Explicit visual-only 81/91 storyboards with a licensed final-timeline soundtrack."""
import hashlib
import math
from pathlib import Path
import re
import subprocess

CHECKS = ('visual_hook', 'movement_and_beat', 'brand_in_scene', 'licensed_music',
          'no_spoken_copy', 'visible_result', 'facts_and_action')
EVENT_CHECKS = ('documented_venue', 'event_day_climax', 'confirmed_single_action')
STEPS = [
    ['节奏 / Rhythm', 'writing_story: synopsis, beat_plan, brand_plan',
     '生活动作引出挑战，进入真实场地，高潮落在强拍。规划多次自然品牌露出。Event: use documented venue and event-day action.'],
    ['镜头 / Shots', 'music, music_license, segments[].location, duration_seconds, storyboard',
     '3–4 × 15s. 每段至少4个不同镜头。原片秒数=成片节拍秒数×1.25，逐镜填景别、动作、现场声，dialogue_indexes=[]。No speech, narration or generated music.'],
    ['对账 / Review', 'quality91_review: checks, independent_context, fact_evidence, action_evidence',
     '核对品牌、场地、音乐使用权、动作与强拍，行动放发布文案。Check real assets and claims. No voice or fixed watermark.'],
]


CONCEPT_CHECKS = ('generated_arena_reveal', 'staged_key_play', 'no_live_event_claim', 'confirmed_single_action')


def concept(job):
    event = job.get('event_profile')
    if not isinstance(event, dict) or 'footage_mode' not in event:
        return False
    if event['footage_mode'] == 'documentary':
        return False
    if (event['footage_mode'] != 'concept' or job.get('film_form') != 'music_brand'
            or (job.get('shop_profile') or {}).get('category') != 'event_promo'):
        raise ValueError('FILM_EVENT_FOOTAGE_MODE_INVALID')
    return True


def steps(job):
    if not concept(job):
        return STEPS
    return [
        [*STEPS[0][:2], '生活动作引出挑战，切到生成的赛场全景，自编关键回合落在强拍。'
         'Concept: show a generated arena and a staged key play.'],
        STEPS[1],
        [*STEPS[2][:2], '按分镜核对赛场、回合、品牌和音乐授权。文案注明概念演绎，禁止冒充真实场馆、赛果或现场记录。'
         'Check brand and music rights. Label the concept in copy. No claims of actual venue, score or live footage.'],
    ]


def _retake_notice(quote):
    import sys
    advice = quote.get('music_retake_advice')
    if quote.get('film_form') != 'music_brand' or not isinstance(advice, dict):
        return
    values = [advice.get(key) for key in ('attempt_number', 'previous_tasks', 'charged_credits',
                                          'refunded_credits', 'pending_credits')]
    if not all(type(value) is int and 0 <= value <= 2**63 - 1 for value in values):
        return
    attempt, previous, charged, refunded, pending = values
    if attempt >= 3 and attempt == previous + 1:
        print(f'音乐片同段第{attempt}次 / Music segment attempt {attempt}: '
              f'已扣 charged {charged}, 已退 refunded {refunded}, 待结算 pending {pending}. '
              '先换拍法（改远景或拆开动作），核对原片与预算，不按原拍法重复下单。'
              ' / Change the shot first (go wider or split the action). Review existing clips and budget before retaking.', file=sys.stderr)


def creation_route(quote):
    """Return a pointer, never copy the short-lived order token into diagnostics."""
    from datetime import datetime, timezone
    legacy = quote.get('legacy_creation')
    if legacy is None:
        _retake_notice(quote)
        return 'quote_id_only' if quote.get('quote_id') else 'requote_same_request'
    args = legacy.get('arguments') if isinstance(legacy, dict) else None
    if (not isinstance(args, dict) or set(args) != {'prompt', 'client_request_id'}
            or legacy.get('tool') != 'animate_image'
            or args['client_request_id'] != quote['client_request_id']
            or not re.fullmatch(r'thinknova-quoted-video:[a-f0-9]{48}', str(args['prompt']))
            or type(legacy.get('maximum_credits')) is not int
            or legacy['maximum_credits'] != quote['estimated_credits']):
        raise ValueError('MCP_MUSIC_CREATION_RECEIPT_INVALID')
    for value in (legacy.get('expires_at'), quote.get('quote_expires_at', legacy.get('expires_at'))):
        try:
            expires = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        except ValueError:
            raise ValueError('MCP_MUSIC_CREATION_RECEIPT_INVALID') from None
        if expires.tzinfo is None or expires <= datetime.now(timezone.utc):
            raise ValueError('MCP_QUOTED_VIDEO_EXPIRED: requote_same_request')
    _retake_notice(quote)
    return 'legacy_creation.arguments'


def verify_track(ff, path, seconds, gain):
    # Measure the part used, before mixing: audible venue sound cannot hide a silent score.
    result = subprocess.run([ff, '-nostdin', '-hide_banner', '-xerror', '-i', str(path),
                             '-map', '0:a:0', '-t', str(seconds), '-af', 'volumedetect',
                             '-f', 'null', '-'], capture_output=True, timeout=90)
    peak = re.search(rb'max_volume:\s*(-?[0-9.]+) dB', result.stderr)
    if result.returncode or not peak or float(peak[1]) + gain <= -60:
        raise ValueError('FILM_MUSIC_TRACK_UNUSABLE')


def validate(job, base=None):
    concept(job)
    if (str(job.get('script_rules_revision')) != '81' or str(job.get('quality_policy_revision')) != '91'
            or any(job.get(k) for k in ('story_plan', 'story_narrative', 'srt', 'voice', 'ambience', 'badge', 'end_card'))):
        raise ValueError('FILM_MUSIC_BRAND_MODE_INVALID')
    license_info = job.get('music_license')
    gain = job.get('music_db', -6)
    if (not isinstance(job.get('music'), str) or not job['music'].strip()
            or not isinstance(license_info, dict) or license_info.get('commercial_use') is not True
            or not isinstance(license_info.get('source'), str) or not license_info['source'].strip()
            or not re.fullmatch('[0-9a-f]{64}', str(license_info.get('sha256')))
            or type(gain) not in (int, float) or not -24 <= gain <= 0):
        raise ValueError('FILM_MUSIC_LICENSE_OR_LEVEL_REQUIRED')
    if base is not None:
        track = Path(base) / job['music']
        if not track.is_file() or hashlib.sha256(track.read_bytes()).hexdigest() != license_info['sha256']:
            raise ValueError('FILM_MUSIC_SOURCE_CHANGED')
    if 'segments' in job and 'clips' in job:
        raise ValueError('FILM_MUSIC_AMBIGUOUS_TIMELINE')
    clips = job.get('segments', job.get('clips'))
    if not isinstance(clips, list) or len(clips) not in (3, 4):
        raise ValueError('FILM_QUALITY_SEGMENTS_INVALID')
    for i, clip in enumerate(clips, 1):
        if (not isinstance(clip, dict) or clip.get('dialogue', []) != []
                or any(clip.get(k) for k in ('voice', 'subs', 'subs2', 'srt')) or clip.get('audio') == 'mute'
                or clip.get('duration_seconds', clip.get('planned_seconds')) != 15
                or clip.get('planned_seconds', 15) != 15 or not str(clip.get('location') or '').strip()):
            raise ValueError(f'FILM_MUSIC_SEGMENT_INVALID: {i}')
        board = clip.get('storyboard')
        if not isinstance(board, list) or not 4 <= len(board) <= 15:
            raise ValueError(f'FILM_MUSIC_SHOTS_REQUIRED: {i}')
        cursor, distinct = 0, set()
        for index, shot in enumerate(board, 1):
            if (not isinstance(shot, dict) or shot.get('dialogue_indexes') != []
                    or any(not isinstance(shot.get(k), str) or not shot[k].strip() or len(shot[k]) > 240
                           for k in ('framing', 'action', 'sound'))
                    or any(type(shot.get(k)) not in (int, float) or not math.isfinite(shot[k])
                           for k in ('start_seconds', 'end_seconds'))
                    or abs(shot['start_seconds'] - cursor) > .001 or not shot['start_seconds'] < shot['end_seconds'] <= 15):
                raise ValueError(f'FILM_MUSIC_SHOT_INVALID: {i}.{index}')
            cursor = shot['end_seconds']
            distinct.add(tuple(shot[k].strip().casefold() for k in ('framing', 'action')))
        if abs(cursor - 15) > .001 or len(distinct) < 4:
            raise ValueError(f'FILM_MUSIC_SHOT_COVERAGE: {i}')
