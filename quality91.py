"""Opt-in 91 draft and publication evidence gates, without provider calls."""
import hashlib
import json
import re

from quality90 import DIGEST_FIELDS, FACT_GROUPS, filled
from quality_policy import experimental_store, require_experiment_rules, silence91
from story_plan import effective_line, validate_story_plan, check_story_segments
from store_storyboard import quoted92, validate_film, validate_overlays, writing_seconds
import writing_refs96 as refs96
import story95


CHECKS = ('single_selling_card', 'specific_opening_trouble', 'segment_density',
          'opponent_and_two_reversals', 'selling_point_once_in_reply',
          'spoken_instructions', 'action_without_benefit', 'confirmed_closing',
          'factual_integrity', 'layperson_understanding', 'story_progression')
EVENT_CHECKS = ('event_name_and_type', 'confirmed_single_action', 'layperson_conflict_reversal')
PUBLICATION_CHECKS = ('opening_not_outcome_or_selling_point', 'detail_and_audience_question',
                      'no_engagement_bait', 'sourced_product_facts', 'no_unapproved_claims_or_contact',
                      'topic_roles_and_language', 'customer_text_and_brand_preserved')
EXTRA_FIELDS = ('film_form', 'knowledge_cards', 'selected_card_id', 'selection_reason',
                'restrictions', 'review_context_sources', 'event_profile', 'privacy_requirements',
                'required_identifiers', 'topic_card', 'topic_cards', 'topic_selection', 'selected_topic',
                'constraints', 'characters', 'cast', 'reference_assets', 'continuity_asset_id',
                'prohibitions', 'customer_restrictions', 'visual_constraints', 'privacy_review_required')


def sha256(value):
    raw = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def bind_policy(job, *, rules=None):
    if rules is None:
        rules = job.get('content_rules', job)
    if (not isinstance(rules, dict) or rules.get('writing_policy_revision') != '92'
            or (rules.get('project_key') or 'default') != (job.get('project_key') or 'default')
            or not isinstance(rules.get('writing_policy_digest'), str)
            or not re.fullmatch('[0-9a-f]{64}', rules['writing_policy_digest'])):
        raise ValueError('WRITING_POLICY_UNAVAILABLE: refresh project get_content_rules before quoting')
    job.setdefault('writing_policy_digest', rules['writing_policy_digest'])
    if job.get('writing_policy_digest') != rules['writing_policy_digest'] or (
            rules is not job and rules.get('film_run_id', job.get('film_run_id')) != job.get('film_run_id')
            and job.get('film_run_id')):
        raise ValueError('WRITING_POLICY_CHANGED: review current project rules')
    if writing96(job) and not job.get('writing_steps') and not refs96.snapshot(job):
        job.setdefault('story95_revision', '95')


def writing93(job):
    return (job.get('writing_policy_revision') == '92' and job.get('writing_checks_revision') == '93'
            and (form(job) == 'genre' or form(job) == 'shop' and job.get('writing_review_revision') == '96')
            and not experimental_store(job) and not job.get('event_promo')
            and not job.get('story_narrative'))


def writing94(job):
    return writing93(job) and job.get('writing_review_revision') in ('94', '95', '96')


def writing95(job):
    return writing93(job) and job.get('writing_review_revision') in ('95', '96')


def writing96(job):
    return writing93(job) and job.get('writing_review_revision') == '96'


def draft_sha256(job):
    from film_writing import continuation
    job = continuation(job) or job
    return sha256({key: job[key] for key in (*DIGEST_FIELDS, *EXTRA_FIELDS, 'writing_version', 'writing_sources',
                  *(('project_key',) if experimental_store(job) else ()),
                  *(('project_key', 'writing_policy_revision', 'writing_policy_digest', 'writing_summary')
                    if job.get('writing_policy_revision') == '92' else ()),
                  *(('writing_checks_revision', 'film_run_id', 'material_analysis') if writing93(job) else ()),
                  *(('writing_review_revision',) if writing94(job) else ()),
                  *(('story95_revision', 'story95_references') if story95.enabled(job) else ()),
                  'writing_choice', 'opening_type', 'story_structure', 'writing_story',
                  *(('music', 'music_license', 'music_db', 'event_promo') if music(job) else ())) if key in job})


def intro_fields(job):
    request = job.get('customer_intro_request')
    if form(job) == 'shop' and isinstance(request, str) and request.strip():
        return dict(customer_intro_sha256=hashlib.sha256(request.strip().encode('utf-8')).hexdigest())
    return {}


def quote_fields(job, run_id):
    from film_writing import check_ready, require_new_quote
    require_new_quote(job)
    check_ready(job)
    current = job.get('writing_policy_revision') == '92'
    if current:
        bind_policy(job)
        if not re.fullmatch('[0-9a-f]{32}', str(run_id or '')) or run_id != job.get('film_run_id') or review_status(job)['status'] != 'ready':
            raise ValueError('WRITING_REVIEW_OR_RUN_CHANGED')
    experimental = experimental_store(job)
    if experimental:
        require_experiment_rules(job)
        check_structure(job)
        if not filled(job.get('project_key')) or job.get('film_run_id') != run_id:
            raise ValueError('FILM_EXPERIMENT_PROJECT_OR_RUN_REQUIRED')
    clips = job.get('segments', job.get('clips'))
    if writing96(job):
        prompt_checks(clips)
    shared = dict(film_profile='store_v2', film_run_id=run_id, film_segment_count=len(clips),
                  script_rules_revision=job['script_rules_revision'], quality_policy_revision=job['quality_policy_revision'],
                  film_form=form(job), writing_draft_sha256=draft_sha256(job))
    from writing_evidence import release_fields
    shared.update(release_fields())
    if writing96(job) and refs96.snapshot(clips[0]):
        shared['resume_from_task'] = clips[0].get('task_no') or clips[0].get('task_id')
    shared.update(intro_fields(job))
    if current:
        shared.update(writing_policy_revision='92', writing_policy_digest=job['writing_policy_digest'])
        if writing96(job):
            shared['writing_review_revision'] = '96'
    for key in ('project_key', 'continuity_asset_id', 'privacy_requirements'):
        if job.get(key):
            shared[key] = job[key]
    return [dict(film_segment_number=i, recovery_only=True) if refs96.snapshot(c) or c.get('file')
            else dict(shared, film_segment_number=i, storyboard=c['storyboard'],
                 duration_seconds=c['duration_seconds'] if current else 10 if experimental else 15,
                 **({} if music(job) else dict(dialogue=c['dialogue'])),
                 **{k:c[k] for k in ('privacy_receipt_id','reference_asset_ids','reference_roles') if c.get(k)})
            for i,c in enumerate(clips,1)]


def video_request(job, fields, inputs, *, warnings=None):
    """Build one read-only request without exporting local media or review notes."""
    from film_writing import require_new_quote
    require_new_quote(job)
    from dialogue_encoding import validate_text
    from store_film import ASSET
    optional = ('prompt', 'client_request_id', 'resolution', 'visual_subject', 'reference_asset_ids',
                'reference_roles', 'first_frame_asset_id', 'continuity_asset_id', 'privacy_receipt_id',
                'key_action', 'forbidden_objects', 'same_scene_expected', 'same_scene_reference_asset_id')
    if not isinstance(inputs, dict) or set(inputs) - set(optional):
        raise ValueError('FILM_QUOTE_INPUT_INVALID: use only segment generation inputs')
    i = fields['film_segment_number']
    if (experimental_store(job) or experimental_store(fields)
            or 'writing_policy_revision' in job or 'writing_policy_revision' in fields):
        expected = quote_fields(job, job.get('film_run_id'))
        if type(i) is not int or not 1 <= i <= len(expected) or sha256(fields) != sha256(expected[i-1]):
            raise ValueError('FILM_QUOTE_INPUT_CONFLICT: versioned segment')
    clip = job.get('segments', job.get('clips'))[i-1]
    require_new_quote(job, clip)
    args = dict(fields)
    for key in optional:
        original = args.get(key, clip.get(key, job.get(key) if key == 'resolution' else None))
        if key in inputs and original and inputs[key] != original:
            raise ValueError('FILM_QUOTE_INPUT_CONFLICT: ' + key)
        value = inputs.get(key, original)
        if value is not None:
            args[key] = value
    for key in ('prompt', 'continuity_asset_id'):
        if not isinstance(args.get(key), str) or not args[key].strip():
            raise ValueError('FILM_QUOTE_INPUT_REQUIRED: ' + key)
    validate_text(args['prompt'])
    if len(args['prompt'].encode('utf-8')) > 3500:
        raise ValueError('FILM_PROMPT_TOO_LONG')
    refs = args.get('reference_asset_ids', [])
    first = args.pop('first_frame_asset_id', None)
    if not isinstance(refs, list):
        raise ValueError('FILM_REFERENCE_INVALID')
    if first and first not in refs:
        refs = [first, *refs]
    if not refs or (first and refs[0] != first):
        raise ValueError('FILM_FIRST_FRAME_REQUIRED')
    if any(not isinstance(ref, str) or not ASSET.fullmatch(ref) for ref in [*refs, args['continuity_asset_id']]):
        raise ValueError('FILM_REFERENCE_INVALID')
    if len(refs) > 9 or len(set(refs)) != len(refs):
        raise ValueError('FILM_REFERENCE_COUNT_OR_DUPLICATE')
    roles = args.get('reference_roles')
    if roles is not None or len(refs) > 3:
        if (not isinstance(roles, list) or len(roles) != len(refs) or roles[0] != 'first_frame'
                or any(r not in ('cast','customer','staff','subject','scene','product','prop') for r in roles[1:])):
            raise ValueError('FILM_REFERENCE_ROLES_INVALID')
    if 'privacy_requirements' in args and not re.fullmatch('[a-f0-9]{48}', str(args.get('privacy_receipt_id', ''))):
        raise ValueError('FILM_PRIVACY_FIRST_FRAME_RECEIPT_REQUIRED')
    if not re.fullmatch('[a-f0-9]{32}', str(args.get('film_run_id', ''))) or job.get('film_run_id') != args['film_run_id']:
        raise ValueError('FILM_QUOTE_RUN_CHANGED')
    args.update(reference_asset_ids=refs, ratio='9:16')
    args.setdefault('client_request_id', f"film:{args['film_run_id']}:{i}")
    if 'resolution' in args:
        if not isinstance(args['resolution'], str) or not re.fullmatch('[1-9][0-9]{2,3}[pP]', args['resolution']):
            raise ValueError('FILM_QUOTE_INPUT_INVALID: resolution')
        args['resolution'] = args['resolution'].lower()
    if 'visual_subject' in args and args['visual_subject'] not in ('customer_identity', 'generic'):
        raise ValueError('FILM_QUOTE_INPUT_INVALID: visual_subject')
    if (not isinstance(args['client_request_id'], str) or not args['client_request_id'].strip()
            or len(args['client_request_id'].encode('utf-8')) > 128):
        raise ValueError('FILM_QUOTE_INPUT_INVALID: client_request_id')
    from film_prompt_guard import validate_segment
    from film_writing import ordinary
    notices = validate_segment(args, ordinary(job))
    if warnings is not None:
        warnings.extend(notices)
    return {'quote_request': {'tool':'animate_image', 'arguments':args}}


def generation_arguments(job, segment, args, *, segment_index=None):
    """Carry 91 into the actual quote request, without calling a paid reviewer."""
    from film_writing import require_new_quote
    experimental = experimental_store(job)
    if not silence91(job):
        return args
    require_new_quote(job, segment)
    result = dict(args, quality_policy_revision=job['quality_policy_revision'], film_form=form(job))
    for field in ('film_run_id', 'project_key'):
        if filled(job.get(field)):
            result[field] = job[field]
    if experimental or job.get('writing_policy_revision') == '92':
        from quality_policy import EXP_SCRIPT
        if experimental:
            experimental_store(dict(result, script_rules_revision=result.get('script_rules_revision', EXP_SCRIPT)))
        segments = job.get('segments', job.get('clips'))
        if segment_index is None:
            segment_index = next((i for i, item in enumerate(segments) if item is segment), None)
        if type(segment_index) is not int or not 0 <= segment_index < len(segments) or segments[segment_index] != segment:
            raise ValueError('FILM_EXPERIMENT_SEGMENT_INVALID')
        fields = quote_fields(job, job['film_run_id'])[segment_index]
        if any(key in args and sha256(args[key]) != sha256(value) for key, value in fields.items()):
            raise ValueError('FILM_QUOTE_INPUT_CONFLICT: experimental segment')
        result.update(fields)
    elif music(job):
        if segment_index is None:
            segment_index = next((i for i, item in enumerate(job['segments']) if item is segment), None)
        if segment_index is None or job['segments'][segment_index] != segment:
            raise ValueError('FILM_MUSIC_SEGMENT_INVALID')
        for key in ('dialogue', 'native_dialogue_required', 'dialogue_language', 'story_narrative', 'story_plan'):
            if result.pop(key, None):
                raise ValueError('FILM_MUSIC_ARGUMENT_CONFLICT: ' + key)
        fields = quote_fields(job, job['film_run_id'])[segment_index]
        for key in ('reference_asset_ids', 'reference_roles'):
            if key in fields and key in result and fields[key] != result[key]:
                raise ValueError('FILM_QUOTE_INPUT_CONFLICT: ' + key)
        result.update(fields)
    elif form(job) not in ('shop', 'genre', 'event_promo'):
        raise ValueError('FILM_QUALITY_FORM_INVALID')
    else:
        from writing_evidence import release_fields
        result.update(release_fields())
        result.update(intro_fields(job))
    if job.get('privacy_requirements') is not None:
        receipt = segment.get('privacy_receipt_id')
        if not isinstance(receipt, str) or not re.fullmatch(r'[a-f0-9]{48}', receipt):
            raise ValueError('FILM_PRIVACY_FIRST_FRAME_RECEIPT_REQUIRED')
        result.update(privacy_requirements=job['privacy_requirements'], privacy_receipt_id=receipt)
    elif segment.get('privacy_receipt_id') is not None:
        result['privacy_receipt_id'] = segment['privacy_receipt_id']
    from film_prompt_guard import validate_segment
    from film_writing import ordinary
    validate_segment(result, ordinary(job))
    return result


def reviewed_render_clips(job):
    """Mirror preflight defaults on verified originals without changing the saved JOB."""
    clips = job['clips']
    segments = job.get('segments')
    result = []
    for index, clip in enumerate(clips):
        current = dict(clip)
        task = clip.get('task_id', clip.get('task_no'))
        if not filled(task) or clip.get('task_no', task) != task:
            raise ValueError('FILM_SOURCE_REVIEW_93_REQUIRED: task mismatch')
        current['task_id'] = task
        if 'dialogue' not in current or 'storyboard' not in current:
            segment = segments[index] if isinstance(segments, list) and len(segments) == len(clips) else None
            if (not isinstance(segment, dict) or segment.get('task_id', task) != task
                    or segment.get('task_no', task) != task
                    or segment.get('asset_id', clip.get('asset_id')) != clip.get('asset_id')
                    or 'dialogue' in current and current['dialogue'] != segment.get('dialogue')):
                raise ValueError(f'FILM_81_STORYBOARD_INVALID: segment {index + 1}')
            for key in ('dialogue', 'storyboard', 'duration_seconds', 'planned_seconds'):
                if key in segment:
                    if key in current and current[key] != segment[key]:
                        raise ValueError(f'FILM_81_STORYBOARD_INVALID: segment {index + 1}')
                    current.setdefault(key, segment[key])
        current.setdefault('writing_policy_revision', '92')
        if current['writing_policy_revision'] != '92':
            raise ValueError('WRITING_POLICY_REVISION_INVALID')
        if writing96(job):
            current.setdefault('writing_review_revision', '96')
            if current['writing_review_revision'] != '96':
                raise ValueError('WRITING_REVIEW_REVISION_INVALID')
        if 'duration_seconds' in current:
            current.setdefault('planned_seconds', current['duration_seconds'])
            if type(current['planned_seconds']) is not int or current['planned_seconds'] != current['duration_seconds']:
                raise ValueError(f'FILM_81_DURATION_INVALID: segment {index + 1}')
        result.append(current)
    return result


def source_clips(job, base):
    from pathlib import Path
    from file_integrity import sha256 as file_sha256
    clips = job.get('clips', job.get('segments', []))
    bindings = []
    for clip in clips if isinstance(clips, list) else []:
        if not isinstance(clip, dict):
            continue
        report = clip.get('privacy_review')
        report = report if isinstance(report, dict) else {}
        source = Path(base) / clip['file'] if filled(clip.get('file')) else None
        bindings.append(dict(task_id=clip.get('task_id', clip.get('task_no')),
                             asset_id=clip.get('asset_id', report.get('asset_id')),
                             source_sha256=file_sha256(source) if source and source.is_file() else None,
                             file=str(source.resolve()) if source else None))
    return bindings


def publication_privacy_recheck(package, get_result=None):
    """The host must inject its current OAuth tool call, never device credentials or JSON."""
    if not silence91(package) or package.get('privacy_requirements') is None:
        return None
    clips = package.get('source_clips')
    if not isinstance(clips, list) or not clips:
        return dict(status='blocked', error='FILM_PRIVACY_SOURCE_TASKS_REQUIRED', next_action='review_required')
    tasks = [clip.get('task_id') for clip in clips if isinstance(clip, dict)]
    if len(tasks) != len(clips) or any(not isinstance(task, str) or not task.startswith('task_') for task in tasks):
        return dict(status='blocked', error='FILM_PRIVACY_SOURCE_TASKS_REQUIRED', next_action='review_required')
    for clip in clips:
        if (not filled(clip.get('asset_id')) or not isinstance(clip.get('source_sha256'), str)
                or not re.fullmatch(r'[a-f0-9]{64}', clip['source_sha256'])):
            return dict(status='blocked', error='FILM_PRIVACY_SOURCE_TASKS_REQUIRED', next_action='review_required')
    if not callable(get_result):
        return dict(status='blocked', error='FILM_PRIVACY_AUTHENTICATED_RECHECK_REQUIRED',
                    next_action='use_current_oauth_get_result', task_ids=tasks)
    import time
    try:
        from privacy91 import digest
        required = digest(package['privacy_requirements'])
        for clip, task_id in zip(clips, tasks):
            from file_integrity import sha256 as file_sha256
            from pathlib import Path
            if not filled(clip.get('file')) or file_sha256(Path(clip['file'])) != clip['source_sha256']:
                return dict(status='blocked', error='FILM_PRIVACY_SOURCE_CHANGED', next_action='review_required')
            # Always call: no saved status, receipt or boolean can substitute for this read.
            response = get_result({'task_id': task_id})
            report = response.get('privacy_review') if isinstance(response, dict) else None
            if (not isinstance(report, dict) or report.get('status') != 'pass'
                    or report.get('review_source') != 'managed_engine' or report.get('stage') != 'video'
                    or report.get('task_id') != task_id or report.get('asset_id') != clip.get('asset_id')
                    or report.get('source_sha256') != clip.get('source_sha256')
                    or report.get('film_run_id') != package.get('film_run_id')
                    or report.get('project_key') != package.get('project_key')
                    or report.get('requirements_sha256') != required
                    or not isinstance(report.get('receipt_id'), str)
                    or not re.fullmatch(r'[a-f0-9]{48}', report['receipt_id'])
                    or type(report.get('expires_at')) not in (int, float) or report['expires_at'] <= time.time()
                    or report.get('sampled_review') is not True or report.get('every_frame_verified') is not False):
                return dict(status='blocked', error='FILM_PRIVACY_AUTHENTICATED_RECHECK_REQUIRED',
                            task_id=task_id, next_action='review_required')
    except (ImportError, OSError, ValueError, TypeError, RuntimeError):
        return dict(status='blocked', error='FILM_PRIVACY_AUTHENTICATED_RECHECK_UNAVAILABLE', next_action='review_required')
    return dict(status='ready', live_get_result_checked=True, sampled_review=True, every_frame_verified=False)


def music(job):
    return job.get('film_form') == 'music_brand'


CHECKS93 = ('customer_speaks', 'actual_usage_on_screen', 'complete_sentences', 'closing_destination_action')
CHECKS95 = ('causal_chain', 'opening_two_lines', 'three_new_consequences', 'reveal_closeup',
            'service_steps', 'local_language', 'resolved_without_repeating_trouble',
            'closing_service_place_time', 'silent_epilogue', 'blind_retelling')


def _current96(job):
    if not writing96(job):
        return False
    # A finalized pre-upgrade report is bound to the original checklist and receipt.
    if job.get('story_receipt') and refs96.snapshot(job):
        from film_writing import completed, story_receipt
        report = job.get('quality91_review')
        entries = report.get('checks') if isinstance(report, dict) else None
        if (isinstance(entries, dict) and not any(k in entries for k in refs96.SEMANTICS)
                and completed(job) == 6 and job['story_receipt'] == story_receipt(job)):
            return False
    return True


def checks(job):
    if job.get('writing_policy_revision') == '92':
        return tuple(k for k in CHECKS if k not in ('selling_point_once_in_reply', 'opponent_and_two_reversals')) + (
            'first_second_visible_trouble', 'three_escalations_product_solution_final_twist',
            'two_or_three_benefit_replies_with_visible_actions', 'actual_usage_result_or_sourced_fallback',
            'natural_two_person_dialogue_no_exaggerated_health_claims') + (CHECKS93 if writing93(job) else ()) + (
            CHECKS95 if writing95(job) else ()) + (tuple(refs96.SEMANTICS) if _current96(job) else ()) + (
            tuple(story95.SEMANTICS) if story95.enabled(job) else ())
    if experimental_store(job):
        return tuple(key for key in CHECKS if key not in (
            'specific_opening_trouble', 'selling_point_once_in_reply', 'opponent_and_two_reversals')) + (
            'first_second_rule_with_benefit', 'three_escalations_product_resolution',
            'three_distinct_benefit_expressions_with_visible_actions', 'store_sourced_location_and_action')
    if music(job):
        from music_brand import CHECKS as visual
        return visual
    return CHECKS


def required_checks(job):
    """Keep the reader checklist stable for saved digests; gate only on hard checks."""
    if form(job) not in ('shop', 'genre'):
        return checks(job)
    required = ['single_selling_card', 'factual_integrity']
    if job.get('confirmed_closing_lines'):
        required.append('confirmed_closing')
    return tuple(required)


def event_checks(job):
    if music(job) and (job.get('shop_profile') or {}).get('category') == 'event_promo':
        import music_brand
        return music_brand.CONCEPT_CHECKS if music_brand.concept(job) else music_brand.EVENT_CHECKS
    return EVENT_CHECKS if form(job) == 'event_promo' else ()


def form(job):
    if music(job):
        return 'music_brand'
    shop = job.get('shop_profile')
    category = shop.get('category') if isinstance(shop, dict) else None
    return 'event_promo' if category == 'event_promo' else job.get('film_form', 'genre')


def review_context(job, *, legacy_context=False, archived95=False, archived96=False):
    """Allowlist only. Never send the job wholesale or attach creation history."""
    shop = job.get('shop_profile') or {}
    shop = shop if isinstance(shop, dict) else {}
    segments = job.get('segments', job.get('clips'))
    draft = []
    if isinstance(segments, list):
        for segment in segments:
            draft.append({key: segment[key] for key in
                          ('duration_seconds', 'planned_seconds', 'location', 'dialogue', 'storyboard')
                          if isinstance(segment, dict) and key in segment})
    cards = job.get('knowledge_cards')
    selected = next((card for card in cards if isinstance(card, dict)
                     and card.get('id') == job.get('selected_card_id')), {}) if isinstance(cards, list) else {}
    selected = {key: selected[key] for key in ('id', 'fact', 'fact_reference', 'audience', 'situation',
                'visible_action', 'visible_result', 'limitations', 'source') if key in selected}
    context = dict(draft=dict(film_form=form(job), segments=draft,
                           closing_overlay=job.get('closing_overlay'), reversals=job.get('reversals')),
                necessary_facts={key: job[key] for key in
                                 ('selected_card_id', 'event_profile', 'required_identifiers') if key in job},
                selected_card=selected,
                shop_facts={key: shop[key] for key in
                            ('name', 'featured_service', 'confirmed_facts', 'viewer_action', 'viewer_action_spec')
                            if key in shop},
                restrictions=dict(owner_originals=job.get('restrictions', []),
                                  privacy_requirements=job.get('privacy_requirements'),
                                  constraints=job.get('constraints'),
                                  declared={key: job[key] for key in ('prohibitions', 'customer_restrictions',
                                                                    'visual_constraints') if key in job}),
                checklist=[*checks(job), *event_checks(job)])
    if experimental_store(job) and 'location' in shop:
        context['shop_facts']['location'] = shop['location']
    if job.get('writing_version') == '0.2':
        from film_writing import writing_rules
        context['writing_rules'] = writing_rules(job, review_context=True, legacy_context=legacy_context,
                                                 archived95=archived95, archived96=archived96)
        if job.get('writing_policy_revision') == '92':
            context['draft'].update(writing_policy_revision='92', writing_policy_digest=job.get('writing_policy_digest'))
        if music(job):
            from music_brand import steps
            context['writing_rules'][3:] = steps(job)
            context['draft']['music_license'] = job.get('music_license')
        context['draft'].update(story_structure=job.get('story_structure'), opening_type=job.get('opening_type'),
                                story=job.get('writing_story'))
    if writing94(job):
        context.update(writing_review_revision=job['writing_review_revision'], draft_sha256=draft_sha256(job),
                       speech_language=job.get('speech_language'))
    if _current96(job):
        context['semantic_checks'] = dict(refs96.SEMANTICS)
        context['opening_three_lines'] = [line['text'] for clip in draft for line in clip['dialogue']][:3]
        if story95.enabled(job):
            context['semantic_checks'].update(story95.SEMANTICS)
            if archived95:
                context['semantic_checks'].update(
                    early_store_change='指出门店或本店服务首次真实入戏及随后五秒内改变局面的动作，不算口播贴牌。',
                    service_area_action_time='核实末句服务、真实片区、具体行动和时间，店名不代替片区。',
                    cast_store_continuity='逐段核对人物、无台词角色及店面与参考图；一人一形象，不能用首帧替代。')
            refs = job.get('story95_references')
            context['story95_references'] = {k: refs[k] for k in ('cast', 'scene', 'limit')
                                              if isinstance(refs, dict) and k in refs}
            for row, clip in zip(draft, segments):
                keys = ('reference_asset_ids', 'reference_roles')
                if not (archived95 or archived96 or legacy_context):
                    keys += ('first_frame_asset_id', 'first_frame_coverage', 'scene_scope')
                row.update({k: clip[k] for k in keys if k in clip})
            context['shop_facts'].update({k: shop[k] for k in ('city', 'location') if k in shop})
    return context


def writing_evidence_template(job):
    if writing94(job):
        return dict(draft_sha256=draft_sha256(job), customer_speaker='', customer_segment=0,
                    **({'standards': _standards95(job)} if writing95(job) else {}),
                    customer_line=0, customer_request='', customer_is_buyer=None, customer_location='',
                    customer_interaction='', customer_reason='',
                    usage_segment=0, usage_shot=0, usage_action='', usage_object='', usage_result='',
                    usage_reason='', closing_destination='', closing_action='', closing_reason='',
                    lines=[[dict(text=line['text'], complete=None, reason='', short_reason='')
                            for line in clip['dialogue']] for clip in job.get('segments', job.get('clips'))])
    return dict(customer_speaker='', usage_segment=0, usage_shot=0, usage_action='', closing_action='',
                lines=[[dict(complete=None, short_reason='') for line in clip['dialogue']]
                       for clip in job.get('segments', job.get('clips'))])


def _reason(value, quote):
    return (filled(value) and len(effective_line(value)) >= 4
            and effective_line(value) not in (effective_line(quote), 'pass', 'complete', '语义完整', '句子完整'))


def _name_overlay(job, name):
    if not writing96(job) or not filled(name):
        return False
    lines = job.get('closing_overlay')
    if lines == [name]:
        return True
    shop = job.get('shop_profile')
    if (not isinstance(shop, dict) or not isinstance(lines, list) or len(lines) != 3
            or not all(filled(line) and len(line.splitlines()) == 1 and line == line.strip() for line in lines)
            or lines[:2] != [name, shop.get('featured_service')] or name != shop.get('name')):
        return False
    spec = shop.get('viewer_action_spec')
    visit = spec.get('location') if isinstance(spec, dict) and spec.get('mode') == 'visit' else None
    return lines[2] not in lines[:2] and lines[2] in (shop.get('city'), shop.get('location'), visit)


def _standards95(job):
    standards = dict(
        causal_chain=dict(cause='', solution='', reason=''),
        opening_two_lines=dict(lines=['', ''], reason=''),
        three_new_consequences=dict(results=['', '', ''], actions=['', '', ''], reason=''),
        reveal_closeup=dict(shot=0, framing='', action='', clue='', reason=''),
        service_steps=dict(shots=[0], actions=[''], reason=''),
        local_language=dict(expression='', locale='', reason=''),
        resolved_without_repeating_trouble=dict(after_lines=[], reason=''),
        closing_service_place_time=dict(line='', service='', place='', time='', reason=''),
        silent_epilogue=dict(action='', reason=''),
        blind_retelling=dict(trouble='', discovery='', ending='', reason=''))
    if writing96(job):
        standards['blind_retelling']['source_quotes'] = ['', '', '']
        story = job.get('writing_story') or {}
        choice = {key: story.get(key) for key in ('film_type', 'style', 'absurdity', 'body_service')}
        standards.update(
            creative_choice=dict(choice, reason=''),
            reaction=dict(shot=0, action='', reason=''),
            ending_visual=dict(mode='', action='', reason=''),
            two_twists=dict(shots=[0, 0], actions=['', ''], reason=''),
            sharing=dict(recipient='', reason=''),
            budget=dict(video=None, reference_images=None, first_frames=None, retries=None,
                        authorized_credits=None, authorization_source='', reason=''))
    return standards


def check_writing_evidence(job, report, missing, failures=None, *, resuming=False):
    # Story evidence is optional, including in saved 93-95 reports. Only 96 has a budget.
    if not writing96(job):
        return
    proof = report.get('writing_checks')
    raw = proof.get('standards') if isinstance(proof, dict) else None
    item = raw.get('budget') if isinstance(raw, dict) else None
    item = item if isinstance(item, dict) else {}
    why = item.get('reason')
    if not _reason(why, '') or (not refs96.snapshot(job) and refs96.contradictory(why)):
        missing.append('writing_checks.standards.budget.reason: 核对预算依据')
    costs = [item.get(k) for k in ('video', 'reference_images', 'first_frames', 'retries')]
    limit = item.get('authorized_credits')
    if not all(type(n) is int and n >= 0 for n in costs) or costs[0] == 0:
        missing.append('writing_checks.standards.budget: 核对分项费用')
    elif (type(limit) is not int or not filled(item.get('authorization_source'))
          or sum(costs) > min(300, limit)):
        missing.append('BUDGET_CONFIRMATION_REQUIRED: 核对本人授权及分项总额，不得自批')


def review_template(job):
    report = dict(version=1, quality_policy_revision=job.get('quality_policy_revision', '91'), draft_sha256=draft_sha256(job), attempt=0,
                reviewer='', provenance='independent', fact_evidence=[],
                **(dict(story95=story95.template()) if story95.enabled(job) else {}),
                **(dict(writing_checks=writing_evidence_template(job)) if writing93(job) else {}),
                action_evidence=dict(text='', source='', confirmed=False, closing_lines=[],
                                     **(dict(location='', location_source='') if experimental_store(job) else {})),
                independent_context=dict(sha256=sha256(review_context(job)),
                                         sources=job.get('review_context_sources', []),
                                         input_scope='draft_facts_restrictions_checklist_only',
                                         isolated=False, evidence=[]),
                checks={key: dict(status='unknown', evidence=[]) for key in checks(job)},
                event_checks={key: dict(status='unknown', evidence=[]) for key in event_checks(job)})
    return refs96.references(job, report) if _current96(job) else report


def valid_sources(sources):
    return (isinstance(sources, list) and bool(sources) and all(
        isinstance(item, dict) and filled(item.get('source')) and
        isinstance(item.get('sha256'), str) and re.fullmatch(r'[a-f0-9]{64}', item['sha256'])
        for item in sources))


def statuses(report, keys, missing, prefix):
    values = []
    for key in keys:
        item = report.get(key) if isinstance(report, dict) else None
        if (not isinstance(item, dict) or item.get('status') not in ('pass', 'fail', 'unknown')
                or not isinstance(item.get('evidence'), list) or not item['evidence']
                or not all(filled(ref) for ref in item['evidence'])):
            missing.append(prefix + '.' + key)
        else:
            values.append(item['status'])
    return values


def check_materials(job, report, missing):
    shop = job.get('shop_profile')
    shop = shop if isinstance(shop, dict) else {}
    if not filled(shop.get('featured_service')):
        missing.append('shop_profile.featured_service')
    facts = shop.get('confirmed_facts')
    facts = facts if isinstance(facts, dict) else {}
    proven = set()
    evidence = report.get('fact_evidence')
    for index, item in enumerate(evidence if isinstance(evidence, list) else []):
        if not isinstance(item, dict):
            missing.append(f'quality91_review.fact_evidence.{index}')
            continue
        group, offset = item.get('group'), item.get('index')
        values = facts.get(group) if isinstance(group, str) else None
        if (group not in FACT_GROUPS or not isinstance(values, list) or type(offset) is not int
                or not 0 <= offset < len(values) or item.get('text') != values[offset]
                or not filled(item.get('text')) or not filled(item.get('source'))
                or item.get('confirmed') is not True or item.get('public') is not True
                or not effective_line(item['text']) or effective_line(item['text']) in
                {effective_line(shop[k]) for k in ('name', 'featured_service') if filled(shop.get(k))}):
            missing.append(f'quality91_review.fact_evidence.{index}')
        else:
            proven.add((group, offset, item['text']))
    guided = job.get('writing_version') == '0.2'
    if len({effective_line(text) for _, _, text in proven}) < (1 if guided else 3):
        missing.append('shop_profile.confirmed_facts: sourced public facts required; never invent')
    cards = job.get('knowledge_cards')
    if not isinstance(cards, list) or (not cards if guided else not 5 <= len(cards) <= 10):
        missing.append('knowledge_cards: provide sourced selling cards')
        cards = cards if isinstance(cards, list) else []
    ids = set()
    card_facts = set()
    selected = None
    for index, card in enumerate(cards):
        if not isinstance(card, dict):
            missing.append(f'knowledge_cards.{index}')
            continue
        ident = card.get('id')
        ref = card.get('fact_reference')
        valid_ref = (isinstance(ref, dict) and isinstance(ref.get('group'), str)
                     and type(ref.get('index')) is int and filled(card.get('fact'))
                     and (ref['group'], ref['index'], card['fact']) in proven)
        fact_key = effective_line(card['fact']) if filled(card.get('fact')) else ''
        if (not filled(ident) or ident in ids or not valid_ref or fact_key in card_facts
                or any(not filled(card.get(k)) for k in
                       ('audience', 'situation', 'visible_action', 'visible_result', 'source'))
                or not isinstance(card.get('limitations'), list)
                or not all(filled(value) for value in card['limitations'])):
            missing.append(f'knowledge_cards.{index}')
        if filled(ident):
            ids.add(ident)
        card_facts.add(fact_key)
        if ident == job.get('selected_card_id'):
            selected = card
    if not selected or not filled(job.get('selection_reason')):
        missing.append('selected_card_id/selection_reason: exactly one existing card')
    restrictions = job.get('restrictions', [])
    if not isinstance(restrictions, list) or any(
            not isinstance(item, dict) or any(not filled(item.get(k)) for k in
                                             ('original', 'speaker', 'date', 'source')) for item in restrictions):
        missing.append('restrictions: verbatim owner statements with speaker/date/source only')
    action = report.get('action_evidence')
    action = action if isinstance(action, dict) else {}
    spec = shop.get('viewer_action_spec')
    valid_spec = isinstance(spec, dict) and (
        (spec.get('mode') == 'visit' and filled(spec.get('location')))
        or (spec.get('mode') == 'message' and spec.get('channel') in ('dm', 'pm', 'whatsapp')
            and filled(spec.get('keyword'))))
    if (action.get('confirmed') is not True or not filled(action.get('source')) or not (
            (filled(shop.get('viewer_action')) and action.get('text') == shop['viewer_action'])
            or (valid_spec and action.get('spec') == spec))):
        missing.append('quality91_review.action_evidence')
    closing = action.get('closing_lines')
    # Report the card error before compact96 groups it with missing spoken evidence.
    overlay = job.get('closing_overlay', [])
    if writing96(job) and overlay not in ([], closing) and not _name_overlay(job, shop.get('name')):
        missing.append('closing_overlay: 请逐行核对真实店名、业务、片区，不得编造 / '
                       'Use exact shop_profile [name, featured_service, city or location or visit location], '
                       '[name], exact confirmed closing_lines or [].')
    if experimental_store(job):
        spec_location = spec.get('location') if isinstance(spec, dict) else None
        location = action.get('location')
        if (not filled(location) or not effective_line(location) or not filled(action.get('location_source'))
                or location not in (spec_location, shop.get('location'))):
            missing.append('quality91_review.action_evidence.location: sourced location required')
    if music(job):
        if closing:
            missing.append('action_evidence: use platform copy without spoken closing_lines')
    elif (form(job) in ('shop', 'genre') and closing in (None, []) and filled(shop.get('name'))
          and not job.get('confirmed_closing_lines') and (not overlay or _name_overlay(job, shop['name']))):
        pass
    elif (not isinstance(closing, list) or not closing or not all(filled(line) for line in closing)
            or not filled(shop.get('name')) or (form(job) == 'event_promo'
            and effective_line(shop['name']) not in effective_line(' '.join(closing)))):
        missing.append('quality91_review.action_evidence.closing_lines')
    else:
        segments = job.get('segments', job.get('clips'))
        lines = segments[-1].get('dialogue') if isinstance(segments, list) and segments and isinstance(segments[-1], dict) else None
        if (not isinstance(lines, list) or len(lines) < len(closing)
                or [line.get('text') if isinstance(line, dict) else None for line in lines[-len(closing):]] != closing):
            missing.append('closing_lines: exact final dialogue')
        for field in ('closing_overlay', 'confirmed_closing_lines'):
            if field == 'closing_overlay' and writing96(job):
                continue
            if field in job and job[field] not in ([], closing):
                missing.append(field + ': preserve exact confirmed closing; no default overlay')
    if event_checks(job):
        event = job.get('event_profile')
        event = event if isinstance(event, dict) else {}
        for key in ('name', 'type', 'source'):
            if not filled(event.get(key)):
                missing.append('event_profile.' + key)
        if (event.get('confirmed') is not True or event.get('action') not in ('watch', 'follow', 'register')
                or not filled(event.get('action_text')) or not filled(event.get('action_source'))
                or event.get('action_confirmed') is not True
                or event.get('action_text') != action.get('text')):
            missing.append('event_profile.confirmed_single_action')
        if event.get('action') == 'register' and not filled(event.get('registration_source')):
            missing.append('event_profile.registration_source: explicit existing registration facts required')


def check_structure(job):
    experimental = experimental_store(job)
    new = writing96(job)
    if new and 'story95_revision' in job and not story95.enabled(job):
        raise ValueError('STORY95_REVISION_INVALID')
    if job.get('writing_review_revision') == '96' and not new:
        raise ValueError('WRITING_REVIEW_REVISION_INVALID')
    current = job.get('writing_policy_revision') == '92'
    if ('writing_policy_revision' in job and not current) or (current and (
            experimental or form(job) not in ('shop', 'genre') or job.get('story_narrative')
            or job.get('quality_policy_revision') != '91' or job.get('script_rules_revision') != '81')):
        raise ValueError('WRITING_POLICY_REVISION_INVALID')
    duration = 10 if experimental else 15
    minimum = 2 if experimental else 4
    clips = job.get('segments', job.get('clips'))
    counts = range(5, 8) if experimental else range(3, 13) if new else (3, 4)
    if not isinstance(clips, list) or len(clips) not in counts:
        raise ValueError('FILM_QUALITY_SEGMENTS_INVALID')
    mode = form(job)
    if music(job):
        from music_brand import validate
        return validate(job)
    if mode not in ('shop', 'genre', 'event_promo') or (not experimental and not new and mode == 'genre' and len(clips) != 3 and job.get('writing_version') != '0.2'):
        raise ValueError('FILM_QUALITY_FORM_INVALID')
    normalized_clips = []
    for clip_index, clip in enumerate(clips, 1):
        if not isinstance(clip, dict):
            raise ValueError('FILM_QUALITY_SEGMENTS_INVALID')
        if current:
            duration = clip.get('duration_seconds')
            quote = clip.get('generation_quote')
            if (new or clip.get('writing_review_revision') == '96') and clip.get(
                    'writing_review_revision', job.get('writing_review_revision')) != job.get('writing_review_revision'):
                raise ValueError('WRITING_REVIEW_REVISION_INVALID')
            if quote:
                supported = (quoted92(clip) and quote.get('writing_policy_digest') == job.get('writing_policy_digest')
                             and duration in range(6, 16))
            else:
                supported = duration in writing_seconds(job) and duration in writing_seconds(clip)
            if (type(duration) is not int or not supported
                    or type(clip.get('planned_seconds', duration)) is not int
                    or clip.get('writing_policy_revision', '92') != '92'):
                raise ValueError(f'FILM_QUALITY_DURATION_INVALID: segment {clip_index}, {duration}s')
            minimum = 1
        elif 'writing_policy_revision' in clip:
            raise ValueError('WRITING_POLICY_REVISION_INVALID')
        if (type(clip.get('duration_seconds', clip.get('planned_seconds'))) is not int
                or clip.get('duration_seconds', clip.get('planned_seconds')) != duration
                or ('planned_seconds' in clip and clip['planned_seconds'] != duration)
                or (experimental and type(clip.get('planned_seconds', duration)) is not int)):
            raise ValueError('FILM_QUALITY_DURATION_INVALID')
        lines = clip.get('dialogue')
        normalized = [effective_line(line.get('text', '')) if isinstance(line, dict)
                      and isinstance(line.get('text'), str) else '' for line in lines] if isinstance(lines, list) else []
        if (len(normalized) < minimum or any(not line for line in normalized)
                or mode == 'event_promo' and len(set(normalized)) != len(normalized)):
            raise ValueError('FILM_QUALITY_DIALOGUE_INVALID')
        shots = clip.get('storyboard')
        if current:
            if (not isinstance(shots, list) or any(not isinstance(s, dict) for s in shots)
                    or [s.get('dialogue_indexes') for s in shots if s.get('dialogue_indexes') != []]
                    != [[i] for i in range(1, len(lines) + 1)]):
                raise ValueError('FILM_QUALITY_PAIRED_SHOTS_REQUIRED')
        if not isinstance(shots, list) or len(shots) < minimum or (experimental and len(shots) > 3):
            raise ValueError('FILM_QUALITY_SHOTS_INVALID')
        pairs = {(effective_line(shot.get('framing', '')), effective_line(shot.get('action', '')))
                 for shot in shots if isinstance(shot, dict) and filled(shot.get('framing')) and filled(shot.get('action'))}
        if len(pairs) < minimum:
            raise ValueError('FILM_QUALITY_SHOTS_INVALID')
        normalized_clips.append(dict(clip, planned_seconds=duration, **({'writing_policy_revision':'92'} if current else {})))
        if new:
            normalized_clips[-1]['writing_review_revision'] = '96'
    # Existing validator enforces source coverage, dialogue order and real capacity.
    validate_film(normalized_clips, job.get('speech_language'),
                  job.get('reversals'), experimental=experimental)
    if not experimental:
        validate_overlays(normalized_clips)
    overlay = job.get('closing_overlay', [])
    top = job.get('closing_overlay_top', 220)
    if (not isinstance(overlay, list) or len(overlay) > 3
            or any(not filled(line) or len(line) > 120 for line in overlay)
            or (overlay and (type(top) is not int or not 150 <= top <= 380))):
        raise ValueError('FILM_CLOSING_OVERLAY_INVALID')
    if any(job.get(field) for field in ('music', 'end_card', 'ambience', 'srt')):
        raise ValueError('FILM_91_NATIVE_TIMELINE_REQUIRED')
    locations = [effective_line(clip['location']) if filled(clip.get('location')) else '' for clip in clips]
    if not all(locations):
        raise ValueError('FILM_QUALITY_LOCATIONS_INVALID')
    if job.get('story_narrative') is True:
        story = job.get('story_plan')
        if not isinstance(story, dict) or story.get('version') != 2:
            raise ValueError('FILM_QUALITY_STORY_VERSION_INVALID')
        validate_story_plan(story, job.get('closing_overlay') or None)
        check_story_segments(story, clips)
    elif not experimental and job.get('script_rules_revision') != '81':
        raise ValueError('FILM_QUALITY_ROUTE_INVALID')


def prompt_checks(clips):
    from film_prompt_guard import validate_segment
    return [warning for number, clip in enumerate(clips, 1)
            if not refs96.snapshot(clip) and not clip.get('file')
            for warning in validate_segment(dict(clip, film_segment_number=number))]


def preflight(job, completing_review=False, *, for_quote=True):
    from film_writing import route, require_new_quote
    if for_quote:
        require_new_quote(job)
    if for_quote and job.get('writing_policy_revision') == '92':
        bind_policy(job)
    if not completing_review and for_quote and route(job) == 'guided':
        from film_writing import check_ready
        require_experiment_rules(job)
        check_ready(job)
    result = review_status(job)
    if for_quote and writing96(job):
        notices = prompt_checks(job.get('segments', job.get('clips')))
        if notices:
            result['prompt_warnings'] = notices
    return result


def legacy_reader_context(job):
    """Compare the exact prior reader inputs, not just a version supplied by the client."""
    if not writing96(job) or not isinstance(job.get('quality91_review'), dict):
        return False
    context = job['quality91_review'].get('independent_context')
    return (isinstance(context, dict) and context.get('isolated') is True
            and context.get('sha256') == sha256(review_context(job, legacy_context=True)))


def _context_matches(job, digest):
    context = review_context(job)
    if digest == sha256(context):
        return True
    if (story95.enabled(job) and not any(c.get('first_frame_coverage') for c in job.get(
            'segments', job.get('clips', []))) and digest == sha256(review_context(job, archived96=True))):
        return True
    # Reconstruct 3.1.95 only for a saved reader report. Never issue obsolete instructions.
    if (story95.enabled(job) and 'film_idea' not in job and refs96.snapshot(job)
            and digest == sha256(review_context(job, archived95=True))):
        return True
    if legacy_reader_context(job):
        return True
    # Accept the old experimental digest only for saved reviews. Never issue that instruction.
    if experimental_store(job) and 'writing_rules' in context:
        row = context['writing_rules'][4]
        row[2] = row[2].replace('按整段时长核算对白，两人以上。', '中文每句最多16字。两人以上。')
        return digest == sha256(context)
    return False


def review_status(job):
    from film_writing import continuation
    result = _review_status(continuation(job) or job)
    return refs96.compact(result) if writing96(job) else result


def _review_status(job):
    if not silence91(job):
        raise ValueError('FILM_QUALITY_POLICY_REVISION_INVALID')
    missing = []
    result = dict(status='blocked', draft_sha256=draft_sha256(job), missing_fields=missing,
                  validation_scope='structure_and_binding_only', semantic_understanding_verified=False,
                  reviewer_identity_verified=False, independent_context_verified=False)
    check_structure(job)
    if job.get('writing_policy_revision') == '92':
        result['writing_summary'] = job.get('writing_summary')
        predicted = sum(c['duration_seconds'] for c in job.get('segments', job.get('clips'))) / 1.25
        low, high = (38, 42) if writing96(job) else (30, 40)
        if writing96(job):
            result.update(duration_target_seconds=40, duration_target_range_seconds=[low, high])
        result.update(estimated_seconds_at_1_25x=predicted, duration_target_warning=not low <= predicted <= high)
    # Main-owned helper is deliberately mandatory for 91 only; no paid review here.
    try:
        from privacy91 import validate
        privacy = validate(job)
    except (ImportError, OSError, ValueError, TypeError, RuntimeError) as exc:
        result.update(error='FILM_PRIVACY_REVIEW_REQUIRED', next_action='review_required',
                      privacy=dict(status='blocked', detail=str(exc)))
        return result
    if privacy is not None and (not isinstance(privacy, dict) or privacy.get('status') != 'ready'):
        result.update(error='FILM_PRIVACY_REVIEW_REQUIRED', next_action='review_required', privacy=privacy)
        return result
    result['privacy'] = privacy
    requirements = job.get('privacy_requirements')
    if isinstance(requirements, dict):
        clips = job.get('segments', job.get('clips', []))
        roles = {line['speaker'].strip() for clip in clips for line in clip.get('dialogue', [])}
        for field in ('characters', 'cast'):
            people = job.get(field)
            if isinstance(people, list):
                roles.update(person['role'].strip() for person in people
                             if isinstance(person, dict) and filled(person.get('role')))
        for rule in requirements.get('rules', []):
            if not isinstance(rule, dict) or rule.get('role') not in roles:
                missing.append('privacy_requirements.rules.role: unknown role requires review; never infer scope')
    report = job.get('quality91_review')
    if not isinstance(report, dict):
        result.update(error='FILM_QUALITY_REVIEW_REQUIRED', next_action='review_required',
                      report_template=review_template(job), review_context=review_context(job))
        missing.append('quality91_review')
        return result
    current96 = _current96(job)
    if current96:
        report = refs96.references(job, report)
    if (type(report.get('version')) is not int or report['version'] != 1
            or report.get('quality_policy_revision') != job['quality_policy_revision'] or report.get('draft_sha256') != result['draft_sha256']
            or type(report.get('attempt')) is not int or report['attempt'] not in (0, 1)
            or not filled(report.get('reviewer')) or report.get('provenance') != 'independent'):
        missing.append('quality91_review.binding_or_header')
    context = report.get('independent_context')
    sources = job.get('review_context_sources')
    if (not isinstance(context, dict) or not _context_matches(job, context.get('sha256'))
            or not valid_sources(sources) or context.get('sources') != sources
            or context.get('isolated') is not True
            or context.get('input_scope') != 'draft_facts_restrictions_checklist_only'
            or not isinstance(context.get('evidence'), list) or not context['evidence']
            or not all(filled(item) for item in context['evidence'])):
        missing.append('quality91_review.independent_context: isolated input/source evidence required')
    strict = writing94(job)
    failures = []
    required = required_checks(job)
    if current96:
        entries = report.get('checks')
        if isinstance(entries, dict) and not refs96.snapshot(job):
            for key in required:
                entry = entries.get(key)
                if isinstance(entry, dict) and entry.get('status') == 'pass':
                    evidence = entry.get('evidence')
                    if (refs96.contradictory(entry.get('reason')) or isinstance(evidence, list)
                            and any(refs96.contradictory(text) for text in evidence)):
                        missing.append('quality91_review.checks.' + key + ': pass 与审稿理由矛盾，请复核')
    if strict:
        result['writing_review_revision'] = job['writing_review_revision']
        proof = report.get('writing_checks')
        if not isinstance(proof, dict) or proof.get('draft_sha256') != result['draft_sha256']:
            missing.append('quality91_review.writing_checks.draft_sha256')
    bound = not missing
    check_materials(job, report, missing)
    if writing93(job):
        check_writing_evidence(job, report, missing)
        if story95.enabled(job):
            story95.validate(job, report, missing, failures)
        result['writing_checks_revision'] = '93'
    states = statuses(report.get('checks'), required, missing, 'quality91_review.checks')
    if event_checks(job):
        states += statuses(report.get('event_checks'), event_checks(job), missing, 'quality91_review.event_checks')
    if strict:
        checks_report = report.get('checks')
        for key in required:
            item = checks_report.get(key) if isinstance(checks_report, dict) else None
            if (isinstance(item, dict) and item.get('status') == 'fail'
                    and isinstance(item.get('evidence'), list) and all(filled(ref) for ref in item['evidence'])):
                failures.extend(f'{key}: {ref}' for ref in item['evidence'])
        if failures:
            result.setdefault('writing_fixes', []).extend(failures)
        if bound and failures:
            result['writing_fixes'].extend(missing)
            result.update(error='FILM_QUALITY_REVIEW_FAILED',
                          next_action='revise_once' if report['attempt'] == 0 else 'stop_quote')
            return result
    if any(key.startswith('BUDGET_CONFIRMATION_REQUIRED:') for key in missing):
        result.update(error='BUDGET_CONFIRMATION_REQUIRED', next_action='ask_owner_before_spending',
                      authorization_verified=False)
    elif missing or failures:
        result.update(error='FILM_QUALITY_REVIEW_REQUIRED', next_action='review_required')
    elif 'fail' in states:
        result.update(error='FILM_QUALITY_REVIEW_FAILED', next_action='revise_once' if report['attempt'] == 0 else 'stop_quote')
    elif 'unknown' in states:
        result.update(error='FILM_QUALITY_REVIEW_REQUIRED', next_action='review_required')
    else:
        result.update(status='ready', next_action='quote_same_draft', review_provenance='independent',
                      context_evidence_bound=True)
    return result


def publication_sha256(package, platform):
    copy = package.get('platforms', {}).get(platform)
    copy = {key: value for key, value in copy.items() if key not in
            ('quality91_publication_review', 'native_ai_label_receipt')} if isinstance(copy, dict) else copy
    return sha256(dict(platform=platform, publication=copy,
                       video=package.get('video'), asset_sha256=package.get('asset_sha256'),
                       task_sha256=package.get('task_sha256'), source_clips=package.get('source_clips'),
                       privacy_requirements=package.get('privacy_requirements'),
                       film_run_id=package.get('film_run_id'), project_key=package.get('project_key'),
                       required_identifiers=package.get('required_identifiers', [])))


def publication_preflight(package, platform):
    """Local copy check only. A handoff never certifies a platform AI label."""
    missing = []
    result = dict(status='blocked', missing_fields=missing, native_ai_label_status='pending_manual',
                  native_ai_label_verified=False, executor='customer_ai_assistant', browser='ego_lite',
                  automatic_publication=False, validation_scope='local_copy_and_evidence_binding_only',
                  privacy_receipt_authenticity='recheck_via_authenticated_get_result_before_publication')
    if not silence91(package):
        raise ValueError('FILM_QUALITY_POLICY_REVISION_INVALID')
    from source_review93 import publication
    try:
        publication(package)
    except (OSError, ValueError, TypeError):
        missing.append('source_review93')
        result.update(error='FILM_SOURCE_REVIEW_93_REQUIRED', next_action='retain_sources_and_recheck')
        return result
    platforms = package.get('platforms')
    copy = platforms.get(platform) if isinstance(platforms, dict) else None
    if platform not in ('youtube', 'tiktok', 'instagram', 'rednote', 'xiaohongshu', 'facebook') or not isinstance(copy, dict):
        result.update(error='FILM_PUBLICATION_INPUT_REQUIRED', next_action='prepare_platform_copy')
        missing.append('platforms.' + str(platform))
        return result
    title, body, tags = (copy.get(key) for key in ('title', 'body', 'topics'))
    for alias in ('description', 'caption'):
        if alias in copy and copy[alias] != body:
            missing.append('copy.' + alias + ': must match reviewed body')
    if 'tags' in copy and copy['tags'] != tags:
        missing.append('copy.tags: must match reviewed topics')
    if not filled(title) or not filled(body) or not isinstance(tags, list) or not all(filled(tag) for tag in tags):
        missing.append('platforms.' + platform + ': title/body/topics')
        title, body, tags = title if filled(title) else '', body if filled(body) else '', tags if isinstance(tags, list) else []
    cjk = re.findall(r'[\u3400-\u9fff]', title)
    count = len(cjk) if cjk else len(re.findall(r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*", title))
    if not ((6 <= count <= 15) if cjk else (6 <= count <= 12)):
        missing.append('title.length: Chinese 6-15 / English 6-12 words')
    if len(title) > (20 if platform in ('rednote', 'xiaohongshu') else 100):
        missing.append('title.platform_limit')
    if not title.endswith(('…', '...', '？', '?', '！', '!')):
        missing.append('title.suspense_ending')
    if re.search(r'认识|了解|介绍|科普|官方资料|形态|配方|成分|功能|一文看懂', title):
        missing.append('title.manual_words')
    sentences = [line for line in re.split(r'[。！？!?]+|(?<!\d)\.(?!\d)', body) if line.strip()]
    if not 1 <= len(sentences) <= 2:
        missing.append('body: at most two sentences')
    limit = (1, 3) if platform == 'facebook' else (3, 4)
    if not limit[0] <= len(tags) <= limit[1] or len(set(tag.casefold() for tag in tags if filled(tag))) != len(tags):
        missing.append('topics.count_or_duplicates')
    if platform in ('tiktok', 'instagram', 'facebook') and len(title + body + ' '.join(str(tag) for tag in tags)) > 150:
        missing.append('copy.short_caption_guidance: 150 characters')
    combined = ' '.join([title, body, *(str(tag) for tag in tags)])
    if re.search(r'评论区见|扣\s*1|点赞转发|comment\s+below|drop\b.*\bbelow|link\s+in\s+bio|https?://|www\.|主页|本片为\s*AI\s*示例', combined, re.I):
        missing.append('copy.engagement_bait_or_redirect_or_disclaimer')
    if not any(re.fullmatch(r'#?AI(?:video)?', tag, re.I) for tag in tags if filled(tag)):
        missing.append('topics.ai: hashtag is not the native AI label')
    digest = publication_sha256(package, platform)
    result['publication_sha256'] = digest
    for field in ('asset_sha256', 'task_sha256'):
        if not isinstance(package.get(field), str) or not re.fullmatch(r'[a-f0-9]{64}', package[field]):
            missing.append(field + ': original asset/task digest required')
    review = copy.get('quality91_publication_review')
    review = review if isinstance(review, dict) else {}
    if review.get('publication_sha256') != digest:
        missing.append('quality91_publication_review.publication_sha256')
    states = statuses(review.get('checks'), PUBLICATION_CHECKS, missing, 'quality91_publication_review.checks')
    evidence = review.get('fact_evidence')
    if not isinstance(evidence, list) or any(not isinstance(item, dict) or any(
            not filled(item.get(k)) for k in ('text', 'original', 'source')) for item in evidence):
        missing.append('quality91_publication_review.fact_evidence: exact original/source for every product claim')
    identifiers = package.get('required_identifiers', [])
    if not isinstance(identifiers, list) or not all(filled(value) for value in identifiers):
        missing.append('required_identifiers')
    # Conflicts are reported for confirmation, never silently removed from customer copy.
    if missing or 'fail' in states or 'unknown' in states:
        result.update(error='FILM_PUBLICATION_REVIEW_REQUIRED', next_action='revise_or_confirm_customer_conflict')
    else:
        result.update(status='ready_for_handoff', next_action='ego_lite_verify_account_and_native_ai_label')
    return result
