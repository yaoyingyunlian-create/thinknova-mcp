"""Opt-in draft gates; review declarations are not automated semantic judgments."""
import hashlib
import json

from story_plan import check_story_segments, effective_line, validate_story_plan
from store_storyboard import validate_segment

DIGEST_FIELDS = ('quality_policy_revision', 'script_rules_revision', 'story_narrative',
                 'story_plan', 'segments', 'clips', 'speech_language', 'shop_profile',
                 'closing_overlay', 'reversals', 'shop_name', 'confirmed_closing_lines')
FACT_GROUPS = ('methods_and_reasons', 'visible_details', 'customer_situations')
CHECKS = ('spoken_instructions', 'action_without_benefit', 'character_trouble',
          'reversal', 'featured_service_display')


def draft_sha256(job):
    payload = {key: job[key] for key in DIGEST_FIELDS if key in job}
    encoded = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def review_template(job):
    shop = job.get('shop_profile')
    shop = shop if isinstance(shop, dict) else {}
    return dict(version=1, draft_sha256=draft_sha256(job), attempt=0,
                reviewer='REPLACE_WITH_REVIEWER', provenance='self_reported', fact_evidence=[],
                action_evidence=dict(text=shop.get('viewer_action', ''),
                                     closing_lines=job.get('closing_overlay', []), source='', confirmed=False),
                checks={key: dict(status='unknown', evidence=[]) for key in CHECKS})


def preflight(job):
    if 'quality_policy_revision' not in job:
        return None
    if type(job['quality_policy_revision']) is not str or job['quality_policy_revision'] != '90':
        raise ValueError('FILM_QUALITY_POLICY_REVISION_INVALID')
    digest = draft_sha256(job)
    result = dict(status='blocked', draft_sha256=digest, validation_scope='structure_and_binding_only',
                  semantic_understanding_verified=False, missing_fields=[])
    missing = result['missing_fields']
    story = job.get('story_plan')
    v2 = job.get('story_narrative') is True and isinstance(story, dict) and story.get('version') == 2
    if not ((job.get('script_rules_revision') == '81' and not job.get('story_narrative'))
            or (v2 and job.get('script_rules_revision') != '81')):
        missing.append('quality_policy_revision.route: use quoted 81 or supported story version 2')
    shop = job.get('shop_profile')
    shop = shop if isinstance(shop, dict) else {}
    if not filled(shop.get('featured_service')):
        missing.append('shop_profile.featured_service')
    spec = shop.get('viewer_action_spec')
    valid_spec = isinstance(spec, dict) and (
        (spec.get('mode') == 'visit' and filled(spec.get('location')))
        or (spec.get('mode') == 'message' and spec.get('channel') in ('dm', 'pm', 'whatsapp')
            and filled(spec.get('keyword'))))
    if not filled(shop.get('viewer_action')) and not valid_spec:
        missing.append('shop_profile.viewer_action')
    report = job.get('quality90_review')
    if not isinstance(report, dict):
        missing.append('quality90_review')
        result.update(error='FILM_QUALITY_REVIEW_REQUIRED', next_action='complete_bound_review',
                      report_template=review_template(job))
        return result
    if (type(report.get('version')) is not int or report['version'] != 1
            or report.get('draft_sha256') != digest or type(report.get('attempt')) is not int
            or report['attempt'] not in (0, 1) or not filled(report.get('reviewer'))
            or report.get('provenance') not in ('self_reported', 'independent')):
        missing.append('quality90_review.binding_or_header')
    facts = shop.get('confirmed_facts')
    facts = facts if isinstance(facts, dict) else {}
    evidence = report.get('fact_evidence')
    valid = set()
    excluded = {effective_line(shop.get(key, '')) for key in ('name', 'featured_service')
                if isinstance(shop.get(key, ''), str)}
    if isinstance(evidence, list):
        for index, item in enumerate(evidence):
            if not isinstance(item, dict):
                missing.append(f'quality90_review.fact_evidence.{index}')
                continue
            group, offset = item.get('group'), item.get('index')
            values = facts.get(group) if isinstance(group, str) else None
            if (group not in FACT_GROUPS or not isinstance(values, list) or type(offset) is not int
                    or not 0 <= offset < len(values) or not filled(item.get('text'))
                    or item['text'] != values[offset] or not filled(item.get('source'))
                    or item.get('confirmed') is not True or item.get('public') is not True
                    or not effective_line(item['text']) or effective_line(item['text']) in excluded):
                missing.append(f'quality90_review.fact_evidence.{index}')
            else:
                valid.add(effective_line(item['text']))
    if len(valid) < 3:
        missing.append('shop_profile.confirmed_facts: three distinct public confirmed sourced facts')
    action = report.get('action_evidence')
    if (not isinstance(action, dict) or not (
            (filled(shop.get('viewer_action')) and action.get('text') == shop['viewer_action'])
            or (valid_spec and action.get('spec') == spec))
            or action.get('confirmed') is not True or not filled(action.get('source'))):
        missing.append('quality90_review.action_evidence')
    closing = job.get('closing_overlay')
    if (not isinstance(closing, list) or not closing or not all(filled(line) for line in closing)
            or not isinstance(action, dict) or (closing != [shop.get('viewer_action')]
                and action.get('closing_lines') != closing)):
        missing.append('quality90_review.action_evidence.closing_lines: confirm complete closing')
    if 'confirmed_closing_lines' in job and job['confirmed_closing_lines'] != closing:
        missing.append('confirmed_closing_lines: must match closing_overlay')
    name = shop.get('name') or job.get('shop_name')
    if (not filled(name) or not effective_line(name) or not isinstance(closing, list)
            or effective_line(name) not in effective_line(' '.join(line for line in closing if isinstance(line, str)))):
        missing.append('closing_overlay: include confirmed shop name')
    final_clips = job.get('segments', job.get('clips'))
    if (not isinstance(final_clips, list) or not final_clips or not isinstance(final_clips[-1], dict)
            or not isinstance(final_clips[-1].get('dialogue'), list) or not final_clips[-1]['dialogue']
            or not isinstance(final_clips[-1]['dialogue'][-1], dict)
            or closing != [final_clips[-1]['dialogue'][-1].get('text')]):
        missing.append('closing_overlay: must match actual final dialogue')
    checks = report.get('checks')
    statuses = []
    for key in CHECKS:
        item = checks.get(key) if isinstance(checks, dict) else None
        if (not isinstance(item, dict) or item.get('status') not in ('pass', 'fail', 'unknown')
                or not isinstance(item.get('evidence'), list) or not item['evidence']
                or not all(filled(ref) for ref in item['evidence'])):
            missing.append('quality90_review.checks.' + key)
        else:
            statuses.append(item['status'])
    if missing:
        result.update(error='FILM_QUALITY_INPUT_REQUIRED', next_action='confirm_missing_fields')
        return result
    if 'fail' in statuses:
        result.update(error='FILM_QUALITY_REVIEW_FAILED', next_action=(
            'revise_once' if report['attempt'] == 0 else 'stop_quote'))
        return result
    if 'unknown' in statuses:
        result.update(error='FILM_QUALITY_REVIEW_REQUIRED', next_action='review_required')
        return result
    clips = job.get('segments', job.get('clips'))
    if v2:
        validate_story_plan(story, closing)
        check_story_segments(story, clips)
    if not isinstance(clips, list) or len(clips) not in (3, 4):
        raise ValueError('FILM_QUALITY_SEGMENTS_INVALID')
    for index, clip in enumerate(clips, 1):
        if not isinstance(clip, dict):
            raise ValueError('FILM_QUALITY_SEGMENTS_INVALID')
        duration = clip.get('duration_seconds', clip.get('planned_seconds'))
        if type(duration) is not int or not 10 <= duration <= 15:
            raise ValueError('FILM_QUALITY_DURATION_INVALID')
        lines = clip.get('dialogue')
        if not isinstance(lines, list):
            raise ValueError('FILM_QUALITY_DIALOGUE_INVALID')
        normalized = [effective_line(line.get('text', '')) if isinstance(line, dict)
                      and isinstance(line.get('text'), str) else '' for line in lines]
        if (not normalized or any(not value for value in normalized) or len(set(normalized)) != len(normalized)
                or (duration == 15 and len(normalized) < 3)):
            raise ValueError('FILM_QUALITY_DIALOGUE_INVALID')
        validate_segment(dict(clip, planned_seconds=duration), index, job.get('speech_language'), duration=duration)
        shots = clip['storyboard']
        identities = {(effective_line(shot['framing']), effective_line(shot['action'])) for shot in shots}
        if (any(not framing or not action for framing, action in identities)
                or (duration == 15 and len(identities) < 2)):
            raise ValueError('FILM_QUALITY_SHOTS_INVALID')
    result.update(status='ready', next_action='quote_same_draft', review_provenance=report['provenance'])
    return result
