"""Closed vocabulary only: never forward review text, evidence or local paths."""
import re

CHECKS = frozenset("""single_selling_card specific_opening_trouble segment_density opponent_and_two_reversals selling_point_once_in_reply
spoken_instructions action_without_benefit confirmed_closing factual_integrity layperson_understanding story_progression
customer_speaks actual_usage_on_screen complete_sentences closing_destination_action causal_chain opening_two_lines
three_new_consequences reveal_closeup service_steps local_language resolved_without_repeating_trouble
closing_service_place_time silent_epilogue blind_retelling real_world_causality opening_three_lines visible_usage_result
natural_two_person_dialogue_no_exaggerated_health_claims creative_choice reaction ending_visual two_twists sharing budget
distinct_twist_mechanisms visible_escalation_ladder early_store_change service_area_action_time cast_store_continuity""".split())
FIELDS = frozenset("""quality91_review quality91_review.binding_or_header quality91_review.independent_context
quality91_review.writing_checks.draft_sha256 writing_checks.lines dialogue storyboard project_purpose
reference_asset_ids reference_roles privacy_requirements writing_draft_sha256 knowledge_cards
story95.mechanisms story95.escalations story95.area story95.store_change story95_history story95_references
shop_profile.featured_service shop_profile.confirmed_facts closing_overlay writing_story.absurdity
segments[*].dialogue segments[*].dialogue[*] segments[*].storyboard segments[*].storyboard[*] segments[*].location""".split())
UNMAPPED_FIELDS = ('quality91_review.fact_evidence', 'quality91_review.action_evidence',
                   'quality91_review.checks', 'writing_checks.standards', 'knowledge_cards',
                   'privacy_requirements', 'shop_profile', 'story95', 'segments')
CODE_FIELDS = {
    'MCP_PROJECT_PURPOSE_REQUIRED': ('project_purpose', 'MISSING'),
    'FILM_DIALOGUE_CAPACITY': ('dialogue', 'CAPACITY'),
    'FILM_SCRIPT_DIALOGUE_INVALID': ('dialogue', 'INVALID'),
    'FILM_QUALITY_DIALOGUE_INVALID': ('dialogue', 'INVALID'),
    'FILM_REFERENCE_INVALID': ('reference_asset_ids', 'INVALID'),
    'FILM_REFERENCE_COUNT_OR_DUPLICATE': ('reference_asset_ids', 'INVALID'),
    'FILM_REFERENCE_ROLES_INVALID': ('reference_roles', 'INVALID'),
    'MCP_REFERENCE_NOT_AUTHORIZED': ('reference_asset_ids', 'NOT_AUTHORIZED'),
    'MCP_PROJECT_REFERENCE_NOT_AUTHORIZED': ('reference_asset_ids', 'NOT_AUTHORIZED'),
    'FILM_PRIVACY_REVIEW_REQUIRED': ('privacy_requirements', 'REVIEW_REQUIRED'),
    'FILM_WRITING_DIGEST_MISSING': ('writing_draft_sha256', 'MISSING'),
    'FILM_QUALITY_REVIEW_REQUIRED': ('quality91_review', 'REVIEW_REQUIRED'),
    'FILM_QUALITY_REVIEW_FAILED': ('quality91_review', 'CHECK_FAILED'),
}


def failure_detail(code, job, report=None):
    job = job if isinstance(job, dict) else {}
    report = report if isinstance(report, dict) else {}
    if isinstance(report.get('quality91'), dict) and report['quality91'].get('error') == code:
        report = report['quality91']
    detail = {}
    revision = report.get('writing_review_revision', job.get('writing_review_revision'))
    if isinstance(revision, str) and re.fullmatch('[1-9][0-9]{0,2}', revision):
        detail['writing_review_revision'] = revision
    if job.get('project_purpose') in ('store_marketing', 'education', 'fiction'):
        detail['project_purpose'] = job['project_purpose']
    issues = []
    unmapped = 0
    fields = []
    for source, reason in (('writing_fixes', 'CHECK_FAILED'), ('missing_fields', 'REVIEW_REQUIRED')):
        entries = report.get(source)
        if not isinstance(entries, list):
            continue
        for entry in entries[:50]:
            if not isinstance(entry, str):
                unmapped += 1
                continue
            path = re.sub(r'\[-?[0-9]+\]', '[*]', entry.partition(':')[0].strip())
            if path in ('STORY95_HISTORY_CHANGED', 'STORY95_HISTORY_REQUIRED', 'STORY95_HISTORY_SOURCE_REQUIRED',
                        'STORY95_HISTORY_UNVERIFIED', 'STORY95_COMPARISON_REQUIRED', 'STORY95_REWRITE_REQUIRED'):
                path = 'story95_history'
            elif path in ('STORY95_REFERENCE_REQUIRED', 'STORY95_CONTINUITY_REQUIRED', 'STORY95_REFERENCE_LIMIT'):
                path = 'story95_references'
            elif path == 'story95.store_shot/change_shot':
                path = 'story95.store_change'
            elif path.startswith('story95.') and path[8:] in CHECKS:
                path = path[8:]
            clause = path.removeprefix('quality91_review.checks.').removeprefix('writing_checks.standards.')
            if clause in CHECKS and path in (clause, 'quality91_review.checks.' + clause,
                                              'writing_checks.standards.' + clause):
                if path == clause:
                    path = 'quality91_review.checks.' + clause
            elif path in FIELDS:
                clause = path.split('.')[-1].removesuffix('[*]')
            else:
                unmapped += 1
                for field in UNMAPPED_FIELDS:
                    if path == field or path.startswith((field + '.', field + '[*]')):
                        if field not in fields and len(fields) < 5:
                            fields.append(field)
                        break
                continue
            cause = reason
            if clause == 'dialogue':
                hint = entry.partition(':')[2].strip()
                if hint.startswith('重复对白'):
                    cause = 'DUPLICATE_LINE'
                elif hint.startswith('改成完整的一句话'):
                    cause = 'INCOMPLETE_LINE'
                elif hint.startswith('少于8个汉字，请填写 short_reason'):
                    cause = 'SHORT_REASON_MISSING'
            issue = dict(clause=clause, field_path=path, reason_code=cause)
            if issue not in issues and len(issues) < 5:
                issues.append(issue)
    if unmapped:
        detail.update(unmapped_count=unmapped, unmapped_fields=fields)
    if not issues and code in CODE_FIELDS:
        field, reason = CODE_FIELDS[code]
        issues.append(dict(clause=field, field_path=field, reason_code=reason))
    if issues:
        detail['issues'] = issues
    return detail
