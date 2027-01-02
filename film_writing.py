"""Advance one saved writing stage; all state stays in the project's job JSON."""
import argparse
import json
import random
import re
import unicodedata
from datetime import date
from pathlib import Path

from automation import atomic
from cli_output95 import emit
from creative_review import normalize, story_gate
import story95
from quality_policy import ordinary_fiction
from draft_recovery97 import local_policy, rebind, retry_state
from local_state import state_lock
from quality91 import check_structure, form, preflight, sha256, writing93, writing94, writing96
from quality_policy import EXP_QUALITY, experimental_store, require_experiment_rules

RULES = Path(__file__).parent / 'rules'
IDEA_FIELDS = ('code', 'trouble', 'escalation', 'cast', 'scene', 'resolution', 'twist')


def idea_path(job):
    return (writing96(job) and job.get('film_idea') is not None
            and form(job) in ('genre', 'shop') and not experimental_store(job) and not job.get('event_promo'))


REF_GUIDE = ('每段必须有授权首帧 first_frame_asset_id。按 appearing_cast 核实人物和场景，'
             '仅有对应首帧的 first_frame_coverage 及可核实证据时才可省对应独立图。'
             '上限读取 video_reference_capabilities，勿填 limit。'
             'Require an authorized first frame per clip. Only evidenced first-frame coverage can replace '
             'matching cast or scene images. Use model capabilities; do not enter limit.')


def writing_rules(job, *, review_context=False, legacy_context=False, archived95=False, archived96=False):
    if job.get('writing_policy_revision') == '92':
        rules = read(RULES/'writing-v03.json')
        # Retain the exact original review context for saved drafts.
        if not review_context or job.get('writing_review_revision') in ('95', '96'):
            rules[4][2] = rules[4][3]
        if job.get('writing_review_revision') in ('95', '96'):
            rules[5][3] += ' ' + rules[5][4]
        if writing96(job):
            from writing_refs96 import snapshot
            if not legacy_context and (not review_context or not snapshot(job) or has_reader_quotes(job)):
                rules[3][2] = ('按麻烦选择生活误会或怪规矩，三次可见升级，实际使用破局，最后再反转。'
                               'Choose a misunderstanding or absurd rule to fit the trouble; escalate three times, show use and twist.')
                rules[4][4] = rules[4][4].replace('40–50', '38–42')
                rules[4][4] += ' 目标40秒。Target 40s.'
                rules[5][5] += (' 店名可用 closing_overlay=[真实店名] 代替口播地点，末句保留服务、时间和行动。'
                                'The verified name overlay may replace spoken place only. '
                                'blind_retelling.source_quotes 按麻烦、发现、结局各引用一句原稿。')
                # Pre-claim JOBs may already have a signed reader context before any quote.
                # A new empty-inventory response is explicitly null, not an absent key.
                if story95.enabled(job) and review_context and archived95:
                    rules[5][5] = (' 末句必须口播服务、真实片区、时间和行动，店名叠字不能替代片区。'
                                   'Speak service, verified area, time and action in the final line. '
                                   'blind_retelling.source_quotes 按麻烦、发现、结局各引用一句原稿。')
                    rules[3][2] += (' 前1/3门店入戏，5秒内改变局面；两次反转用不同机关。'
                                    'Show the shop in the first third, change within 5s and use two distinct twists.')
                    rules[4][4] += (' story95_references={cast,scene,limit}：逐人独立授权图和店面图，'
                                    '每段按首帧、人物、店面绑定 reference_asset_ids/reference_roles。'
                                    'Keep separate cast and scene assets across segments; never drop references.')
                    rules[5][5] += (' 另用第5步 story95_history 对照最近7条与6例，起因/关系/反转至少两项不同，'
                                    '不把对照材料交给盲审。Compare separately from blind review.')
                elif story95.enabled(job):
                    rules[3][2] += ' 两次反转用不同机关。Use two distinct twists.'
                    rules[4][4] += ((' story95_references={cast,scene,limit}；每段按 appearing_cast 绑定实际出镜者、首帧和场景。'
                                     'Bind authorized references for the visible cast, first frame and scene per clip.')
                                    if archived96 else ' story95_references={cast,scene}；' + REF_GUIDE)
                    rules[5][3] = ('独立核对顾客对白、实际使用、三级后果、破局特写、反转、无声尾声与原稿证据。'
                                   '末句说服务和行动，片区和时间可省。blind_retelling.source_quotes 引麻烦、发现、结局。'
                                   'Review speech, use, escalations, reveal, twist and silent ending independently. '
                                   'Close with service and action; area and time optional. Cite trouble, discovery and ending. '
                                   + rules[5][4])
                    rules[5][5] = (' 另用 story_review 和 story95_history 独立对照近5天及示例，重复或历史不足只提醒。'
                                   'Compare separately over five days; repetition and sparse history are advisory.')
                    rules[2][2] = ('九宫格选三题，核对时事卡来源与期限。第一秒展示麻烦。'
                                   'Choose three topics, verify topical sources and open on visible trouble.')
                    if not review_context and 'film_idea' not in job and not job.get('writing_version'):
                        rules[0][2] += (' 默认自选题材。仅需题材库时可用 claim_film_idea。'
                                        'Choose your own topic; the idea library is optional.')
                    if idea_path(job):
                        rules[2] = ['点子 / Idea', 'film_idea: ' + ', '.join(IDEA_FIELDS),
                                    '按已领点子写一稿，核实事实和授权，不抽题。Use one claimed idea, verified facts and permissions.']
            rules[3][1] += '; film_type, style, absurdity=none/light/medium/heavy, body_service=true/false'
            rules[3][2] += ' ' + rules[3][3]
            rules[4][2] = rules[4][4]
            rules[5][3] += ' ' + rules[5][5]
            if not review_context:
                if not idea_path(job):
                    rules[2] = ['自选 / Own topic', 'writing_choice or writing_candidates[0]',
                                '自选一个题材即可，使用时事卡时核实出处和有效期。'
                                'Choose one topic. Verify any topical card and expiry.']
                rules[3][1:3] = ['writing_story.synopsis',
                                 '自由叙事，开头、升级、服务动作和反转仅供参考。'
                                 'Opening, escalation, service and twists are optional.']
                rules[4][1] = 'segments[]: location, duration_seconds, storyboard, dialogue'
                rules[4][2] = '按模型时长安排对白和分镜。Check dialogue timing. ' + REF_GUIDE
                rules[5][2] = '核对原稿及来源，复用未改稿的有效审核。Verify sources; reuse valid unchanged reviews.'
                rules[5][3] = ('保留独立审核证据，核对事实、隐私、授权和预算。盲读及剧情建议不要求改稿。'
                               'Keep independent evidence for facts, privacy, permissions and budget. '
                               'Retelling and storytelling notes do not require rewrites.')
        rules[3] = rules[3][:3]
        rules[4] = rules[4][:3]
        rules[5] = rules[5][:4]
        for row in rules:
            if len(row) == 4:
                extra = row.pop()
                if writing93(job):
                    row[2] += ' ' + extra
        return rules
    rules = read(RULES/'writing-v02.json')
    if experimental_store(job):
        rules[0][2] += (' 先核对本项目 get_content_rules 的 store_film_experiment.eligible=true；'
                        '仅用 animate_image。Check project eligibility before writing; animate_image only.')
        rules[3][2] = ('首秒产品入画，立一条带卖点的规矩。对手连续三轮加码，每轮有新难题，'
                       '最后靠产品的实际作用破局。First second: show the product and set a rule tied to its benefit. '
                       'Escalate three times; let the product resolve the conflict.')
        rules[4][2] = ('全片5–7段，每段10秒，至少2句、2–3镜。逐镜填时间、景别、动作、声音和台词序号，'
                       '按整段时长核算对白，两人以上。reversals 按全片镜号递增填4条 shot/result：三轮升级、产品破局。'
                       '同一卖点三次不同表达，各配可见动作。'
                       '末段说店名、有证据的位置和一个行动，缺位置证据不编造。'
                       'Use 5–7 ten-second segments, each with at least two lines and 2–3 shots. '
                       'Use four ordered reversals entries: three escalations then product resolution. '
                       'Express one benefit three ways, each with visible action. '
                       'Close with the store name, sourced location and one action.')
        rules[5][2] = ('独立核对首秒规矩、三轮加码、产品破局、三种表达和动作、结尾位置出处及行动。'
                       'action_evidence.location 和 location_source 必填。失败改一次，再失败停稿。'
                       'Verify the opening rule, three escalations, product solution, '
                       'three distinct demonstrations and sourced closing independently. Revise once, then stop.')
    return rules


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def required(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('WRITING_FIELD_REQUIRED: ' + field)
    return value.strip()


def items(value, field):
    if not isinstance(value, list) or not value:
        raise ValueError('WRITING_FIELD_REQUIRED: ' + field)
    return value


def writing_field_issue(error):
    code, _, field = str(error).partition(': ')
    if code != 'WRITING_FIELD_REQUIRED' or not field:
        return {}
    return dict(error=code, missing_fields=[field],
                next_action='verify_same_project_sources_fill_missing_fields_then_retry_same_step',
                creates_task=False, reserves_credits=False)


def recover_verified_fields(job, step):
    # Only direct aliases and exact confirmed-fact references in this draft.
    project = job.get('project_key')
    shop = job.get('shop_profile')
    if step == 1 and shop is None:
        shop = {}
    if (not isinstance(project, str) or not project.strip() or not isinstance(shop, dict)
            or shop.get('project_key', project) != project):
        return

    def fill(target, key, *values):
        current = target.get(key)
        if current is not None and (not isinstance(current, str) or current.strip()):
            return
        candidates = {v for v in values if isinstance(v, str) and v.strip()}
        if len(candidates) == 1:
            target[key] = candidates.pop()

    if step == 1:
        fill(shop, 'name', job.get('shop_name'))
        fill(shop, 'featured_service', job.get('featured_service'), shop.get('products'))
        if shop:
            job['shop_profile'] = shop
    elif step == 2 and isinstance(job.get('knowledge_cards'), list):
        confirmed = shop.get('confirmed_facts')
        for card in job['knowledge_cards']:
            if not isinstance(card, dict) or card.get('project_key', project) != project:
                continue
            ref = card.get('fact_reference')
            if not isinstance(ref, dict) or ref.get('project_key', project) != project:
                continue
            group, index = ref.get('group'), ref.get('index')
            facts = confirmed.get(group) if isinstance(confirmed, dict) and isinstance(group, str) else None
            if isinstance(facts, list) and type(index) is int and 0 <= index < len(facts):
                fill(card, 'fact', facts[index])


def material(job, step):
    fields = (
        ('writing_sources', 'project_key', 'shop_profile', 'speech_language'),
        ('knowledge_cards', 'selected_card_id'),
        ('writing_candidates', 'topic_hook_check', 'writing_choice', 'opening_type', 'story_structure'),
        ('writing_story', 'opening_type', 'story_structure', 'film_form'),
        ('segments', 'clips', 'reversals'),
        ('quality91_review',),
    )
    data = {k: job.get(k) for k in fields[step-1]}
    if step == 3 and idea_path(job):
        data = {k: job.get(k) for k in ('film_idea', 'writing_choice', 'opening_type', 'story_structure')}
    if form(job) == 'music_brand' and step == 4:
        from music_brand import concept
        if concept(job):
            data['footage_mode'] = 'concept'
    if form(job) == 'music_brand' and step in (1, 5):
        data['film_form'] = 'music_brand'
        if step == 5:
            data.update({key: job.get(key) for key in ('music', 'music_license', 'music_db', 'event_promo')})
    if step == 1:
        if writing93(job):
            data['material_analysis'] = job.get('material_analysis')
        if 'writing_checks_revision' in job:
            data['writing_checks_revision'] = job['writing_checks_revision']
        if 'writing_review_revision' in job:
            data['writing_review_revision'] = job['writing_review_revision']
        if job.get('writing_policy_revision') == '92':
            data.update({k: job.get(k) for k in ('writing_policy_revision','writing_policy_digest','film_run_id')})
        if experimental_store(job):
            data.update(script_rules_revision=job['script_rules_revision'], quality_policy_revision=job['quality_policy_revision'])
        shop = job.get('shop_profile') or {}
        data['shop_profile'] = {k: shop.get(k) for k in ('name','featured_service','category')}
    if step == 4 and job.get('writing_policy_revision') == '92':
        data['writing_summary'] = job.get('writing_summary')
    if step == 5 and story95.enabled(job):
        data.update(story95_revision='95', story95_references=job.get('story95_references'),
                    continuity_asset_id=job.get('continuity_asset_id'))
    if step == 6 and writing93(job):
        data.update(story_review=job.get('story_review'), story_receipt=job.get('story_receipt'))
    return data


def completed(job):
    job = continuation(job) or job
    saved = job.get('writing_steps', [])
    if not isinstance(saved, list) or job.get('writing_version') != '0.2':
        return 0
    for n, digest in enumerate(saved[:6], 1):
        if sha256(material(job, n)) != digest:
            return n-1
    return min(len(saved), 6)


def continuation(job):
    """Recover only a finalized 96 draft with execution metadata added after review."""
    from writing_refs96 import snapshot
    if not writing96(job) or not job.get('story_receipt'):
        return None
    key = 'segments' if 'segments' in job else 'clips'
    clips = job.get(key)
    if (not isinstance(clips, list) or not clips or not all(isinstance(c, dict) for c in clips)
            or not (clips[0].get('task_no') or clips[0].get('task_id'))
            or snapshot(dict(job, clips=[], segments=[]))
            or all(snapshot(c) or c.get('file') for c in clips)):
        return None
    runtime = {'task_no', 'task_id', 'quote_id', 'quote_fingerprint', 'generation_quote', 'file'}
    if any(c.get('generation_quote') for c in clips):
        from store_storyboard import use_quoted_revision
        try:
            use_quoted_revision(dict(job))
        except ValueError:
            return None
    clean = dict(job)
    clean[key] = [{k:v for k,v in c.items() if k not in runtime} for c in clips]
    if completed(clean) == 6 and clean['story_receipt'] == story_receipt(clean):
        if not has_reader_quotes(clean):
            from quality91 import legacy_reader_context
            if not legacy_reader_context(clean):
                return None
        return clean
    return None


def require_new_quote(job, segment=None):
    # Local identifiers route recovery; only the server can verify the original transaction.
    from writing_refs96 import snapshot
    if ((snapshot(job) and not continuation(job))
            or isinstance(segment, dict) and (snapshot(segment) or segment.get('file'))):
        raise ValueError('FILM_SNAPSHOT_RECOVERY_ONLY: verify original quote or task on server; no new quote')
    if ordinary(job) and not writing96(job):
        raise ValueError('WRITING_STEP_REQUIRED: 1 WRITING_REVIEW_96_REQUIRED')


def check_ready(job):
    n = completed(job)
    if n < 6:
        raise ValueError(f'WRITING_STEP_REQUIRED: {n+1} ' + writing_rules(job)[n][0])
    if writing93(job) and job.get('story_receipt') != story_receipt(job):
        raise ValueError('STORY_FINALIZATION_REQUIRED')


def story_receipt(job):
    from quality91 import draft_sha256
    return sha256([draft_sha256(job), job.get('story_review'), job.get('quality91_review')])


def history(path, project, *, five_days=False):
    import hashlib
    root = next((p for p in path.resolve().parents if (p/'.thinknova-toolkit.json').is_file()), path.parent)
    file = root/'.thinknova'/'creative-review'/(hashlib.sha256(project.encode()).hexdigest()+'.json')
    rows = read(file).get('history', []) if file.is_file() else []
    if five_days:
        from creative_review import _recent
        return _recent(rows)
    return rows[-7:]


def route(job, base=None):
    """Only a real receipt/source or an explicit alternative workflow can resume outside writing."""
    experimental = experimental_store(job)
    if job.get('story_narrative') is True or job.get('story_plan') and str(job.get('script_rules_revision')) == '65':
        return 'numbered_story'
    from writing_refs96 import snapshot
    if snapshot(job, base):
        return 'guided' if continuation(job) else 'resume'
    if ordinary_fiction(job):
        return 'other'
    if experimental:
        return 'guided'
    if form(job) == 'shop' and isinstance(job.get('customer_intro_request'), str) and job['customer_intro_request'].strip():
        return 'customer_directed'
    if (job.get('film_form') in ('shop', 'genre') or form(job) == 'music_brand' or job.get('film_profile') == 'store_v2' or job.get('shop_profile') or job.get('writing_version')
            or job.get('quality_policy_revision') or str(job.get('script_rules_revision')) == '81'
            or str(job.get('script_rules_revision')) in ('64','65')):
        return 'guided'
    return 'other'


class ReviewRequired(ValueError):
    def __init__(self, path, job, report, detail):
        super().__init__(detail)
        self.result = dict(status='blocked', stage='film-writing', step=6, completed=5,
                           error=report['error'], detail=detail, draft_sha256=report['draft_sha256'],
                           missing_fields=report.get('missing_fields', []),
                           **review_steps(path, job))


def review_steps(path, job):
    return dict(next_action='film-audience-context',
                review_args=[[command, str(path)] for command in
                             ('film-audience-context', 'film-review-context', 'film-review-template')],
                instruction='仅将第一项输出交给独立盲读。按真实证据补齐审核后再执行 resume，不代填通过。',
                rejected_count=len(job.get('writing_rejected_drafts', [])),
                resume=['python', '.thinknova-run.py', 'film-writing', str(path), '--complete', '6'],
                creates_task=False, reserves_credits=False, allow_create=False)


class DraftStopped(ValueError):
    def result(self):
        return dict(status='blocked', stage='film-writing', draft_status='stopped',
                    error='WRITING_REVIEW_FAILED', detail=str(self),
                    warning='这条稿已停，可以另写一条。This draft stopped; use a new JOB for a new story.',
                    next_action='stop_this_draft', creates_task=False, reserves_credits=False)


def prepare(path, *, advice=None):
    """Resume at the first incomplete step. Never synthesize a fact or review."""
    with state_lock(path):
        job = read(path)
        if route(job, path.parent) != 'guided':
            return None
        if retry_state(path, job) == 'stopped':
            return DraftStopped('WRITING_REVIEW_FAILED: stop this draft after one rewrite').result()
        if job.get('quality_policy_revision', '91') not in ('90','91',90,91,EXP_QUALITY):
            raise ValueError('FILM_QUALITY_POLICY_REVISION_INVALID')
        if not experimental_store(job) and (job.get('quality_policy_revision') != '91' or job.get('script_rules_revision') != '81'):
            backup = path.with_name('.' + path.name + '.before-writing-' + sha256(job)[:16] + '.json')
            if not backup.exists():
                atomic(backup, job)
            job.update(quality_policy_revision='91', script_rules_revision='81')
            atomic(path, job)
    try:
        state = advance(path, None)
    except DraftStopped as exc:
        return exc.result()
    if 'completed' not in state:
        return None
    while state['completed'] < 6:
        step = state['completed'] + 1
        try:
            state = advance(path, step)
            if advice is not None and 'creative_advice' in state:
                advice['creative_advice'] = state['creative_advice']
            if 'completed' not in state:
                raise ValueError('FILM_RUN_CHANGED: reload original task')
        except DraftStopped as exc:
            return exc.result()
        except ReviewRequired as exc:
            return dict(state, **exc.result)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            pending = dict(state, status='writing', stage='film-writing', step=step,
                        error='WRITING_STEP_REQUIRED', detail=str(exc),
                        next_action='complete_current_step_from_local_sources_then_repeat_preflight',
                        resume=['python', '.thinknova-run.py', 'film-preflight', str(path), '--script-only'],
                        creates_task=False, reserves_credits=False)
            pending.update(writing_field_issue(exc))
            return pending
    return None


def ordinary(job):
    return (route(job) == 'guided' and not experimental_store(job)
            and form(job) in ('genre', 'shop') and not job.get('event_promo'))


def initialize_policy(job):
    if ordinary(job):
        from writing_refs96 import snapshot
        job.update(writing_policy_revision='92', quality_policy_revision='91', script_rules_revision='81',
                   writing_checks_revision='93', writing_review_revision='96')
        if writing96(job) and not snapshot(job):
            job.setdefault('story95_revision', '95')


def has_reader_quotes(job):
    row = job
    for field in ('quality91_review', 'writing_checks', 'standards', 'blind_retelling', 'source_quotes'):
        row = row.get(field) if isinstance(row, dict) else None
    if row:
        return True
    # Clean 96 continuations can bind the current reader input without optional retelling.
    from writing_refs96 import snapshot
    report = job.get('quality91_review')
    context = report.get('independent_context') if isinstance(report, dict) else None
    if story95.enabled(job) and not snapshot(job) and isinstance(context, dict) and context.get('isolated') is True:
        from quality91 import review_context
        return (context.get('sha256') == sha256(review_context(job))
                or not any(c.get('first_frame_coverage') for c in job.get('segments', job.get('clips', [])))
                and context.get('sha256') == sha256(review_context(job, archived96=True)))
    return False


def bind_snapshot(path, job, *, allow_rebind=False):
    from film_recovery import film_run_id
    from quality91 import bind_policy
    if job.get('film_run_id') and not path.with_name('.' + path.name + '.film-state.json').is_file():
        raise ValueError('WRITING_POLICY_RUN_CHANGED')
    run_id = film_run_id(path)
    journal = read(path.with_name('.' + path.name + '.film-state.json'))
    if (job.get('film_run_id', run_id) != run_id or journal.get('run_id') != run_id
            or journal.get('project_key', job.get('project_key') or 'default') != (job.get('project_key') or 'default')):
        raise ValueError('WRITING_POLICY_RUN_CHANGED')
    rules = local_policy(path, job, run_id)
    if rules is job and not job.get('writing_policy_digest'):
        raise ValueError('WRITING_POLICY_UNAVAILABLE: snapshot get_content_rules for this run')
    if (allow_rebind and rules is not job and job.get('writing_policy_digest')
            and (job['writing_policy_digest'] != rules.get('writing_policy_digest')
                 or 'rules_version' in job and 'version' in rules and job['rules_version'] != rules['version'])):
        rebind(path, job, rules, run_id)
    else:
        bind_policy(job, rules=rules)
    bind_policy(job)


def story_summary(story, past, job):
    if writing96(job):
        mode = story.get('mode') or 'plain'
        premise = story.get('misunderstanding' if mode == 'misunderstanding' else 'absurd_element')
        warnings = []
        if isinstance(premise, str) and normalize(premise) and any(
                normalize(premise) == normalize(row.get('premise', '')) for row in past):
            warnings.append('WRITING_RECENT_PREMISE_REPEATED')
        changes = story.get('escalations')
        return dict(mode=mode, premise=premise if isinstance(premise, str) else '',
                    escalations=[x for x in changes if isinstance(x, str) and x.strip()] if isinstance(changes, list) else [],
                    product_resolution=story.get('product_resolution', ''), final_twist=story.get('final_twist', ''),
                    warnings=warnings, rewrite_count=int(bool(job.get('writing_revision_requested'))))
    mode = story.setdefault('mode', 'absurd')
    if mode not in ('absurd', 'misunderstanding'):
        raise ValueError('WRITING_MODE_INVALID')
    premise = story.get('absurd_element' if mode == 'absurd' else 'misunderstanding')
    warnings = []
    if not isinstance(premise, str) or normalize(premise) in ('', 'none', '无'):
        warnings.append('WRITING_PREMISE_MISSING')
    elif any(normalize(premise) == normalize(row.get('premise', ''))
             for row in (past if story95.enabled(job) else past[-3:])):
        if not story95.enabled(job):
            raise ValueError('WRITING_RECENT_PREMISE_REPEATED')
        warnings.append('WRITING_RECENT_PREMISE_REPEATED')
    if mode == 'misunderstanding' and (not isinstance(story.get('alternative_reason'), str)
                                     or not story['alternative_reason'].strip()):
        warnings.append('WRITING_ALTERNATIVE_REASON_MISSING')
    changes = items(story.get('escalations'), 'writing_story.escalations')
    if len({normalize(required(x, 'escalations[]')) for x in changes} - {''}) < 3:
        raise ValueError('WRITING_THREE_DISTINCT_ESCALATIONS_REQUIRED')
    return dict(mode=mode, premise=premise if isinstance(premise, str) else '',
                escalations=changes, product_resolution=required(story.get('product_resolution'), 'product_resolution'),
                final_twist=required(story.get('final_twist'), 'final_twist'), warnings=warnings,
                rewrite_count=int(bool(job.get('writing_revision_requested'))))


def fiction_script(job):
    """Ordinary scripted footage has no store format, minimum dialogue or review vote."""
    from store_film import check_dialogue_capacity
    from hashlib import sha256 as hash_bytes
    clips = job.get('segments') or job.get('clips')
    if not isinstance(clips,list) or not clips:
        raise ValueError('FILM_SCRIPT_SEGMENTS_REQUIRED')
    spoken = []
    language = job.get('speech_language')
    if language is not None and not isinstance(language,str):
        raise ValueError('FILM_SCRIPT_LANGUAGE_INVALID')
    for index,clip in enumerate(clips,1):
        if not isinstance(clip,dict):
            raise ValueError(f'FILM_SCRIPT_SEGMENT_INVALID: segment {index}')
        duration = clip.get('duration_seconds',clip.get('planned_seconds'))
        if isinstance(duration,float) and duration.is_integer():
            duration = int(duration)
        lines = clip.get('dialogue',[])
        if type(duration) is not int or duration<=0:
            raise ValueError(f'FILM_SCRIPT_SEGMENT_INVALID: segment {index} duration_seconds')
        if not isinstance(lines,list) or any(not isinstance(line,dict) or any(
                not isinstance(line.get(k),str) or not line[k].strip() for k in ('speaker','text')) for line in lines):
            raise ValueError(f'FILM_SCRIPT_DIALOGUE_INVALID: segment {index}')
        shots = clip.get('storyboard')
        if not lines and not (isinstance(clip.get('prompt'),str) and clip['prompt'].strip()
                or isinstance(shots,list) and any(isinstance(s,dict) and isinstance(s.get('action'),str)
                                                  and s['action'].strip() for s in shots)):
            raise ValueError(f'FILM_SCRIPT_SEGMENT_INVALID: segment {index} missing action or dialogue')
        check_dialogue_capacity(dict(dialogue=lines),index,language,duration=duration)
        spoken.extend(line['text'] for line in lines)
    digest = hash_bytes('\n'.join(spoken).encode('utf-8')).hexdigest()
    report = dict(project_purpose='fiction',capacity=[],reviews_advisory_only=True,
                  requires_dual_pass=False, repeat_review=False,
                  quote_duration_seconds=[int(c.get('duration_seconds',c.get('planned_seconds'))) for c in clips])
    for field,key in (('blind_review','blind_dialogue_review'),('independent_review','independent_review')):
        review = job.get(key)
        status = 'not_checked'
        if isinstance(review,dict):
            if field=='blind_review' and review.get('sha256')!=digest:
                status = 'unverified'
            elif review.get('issues') or review.get('status') not in ('pass','passed'):
                status = 'advisory'
            else:
                status = 'reported_pass'
        report[field] = status
    return report


def fiction_guidance(path):
    return dict(status='fiction', next_action='film-preflight',
                command=['python','.thinknova-run.py','film-preflight',str(path),'--script-only'],
                reviews_advisory_only=True, creates_task=False, reserves_credits=False)


def _new_frame_editable(path, job):
    from draft_recovery97 import editable, recoverable
    from film_materials import _preview_node
    try:
        path = path.absolute()
        state = path.with_name('.' + path.name + '.film-state.json')
        handoff = path.with_name('.' + path.name + '.film-handoff.json')
        if (not _preview_node(path) or not _preview_node(state) or _preview_node(handoff)
                or not _preview_node(path.with_name('.' + path.name + '.rule-check.json'))
                or not ordinary(job) or not job.get('project_key') or job.get('writing_steps')
                or not isinstance(job.get('segments'), list) or not job['segments'] or job.get('clips')):
            return False
        journal = read(state)
        if not editable(job, journal) or not recoverable(path, job):
            return False
        if not isinstance(journal.get('events'), list) or any(
                event.get('stage') not in ('preflight', 'writing', 'rule_check')
                for event in journal['events']):
            return False
        conflicts = ('task_id', 'task_no', 'quote_id', 'generation_quote', 'quote', 'quote_fingerprint',
                     'privacy_receipt_id', 'privacy_review', 'receipt_id', 'client_request_id',
                     'generation_task_no', 'asset_id', 'first_frame_asset_id', 'continuity_asset_id',
                     'reference_boards', 'story_receipt', 'quality91_review', 'writing_rebind97',
                     'draft_status', 'handoff', 'payment_id', 'credit_status', 'quoted_credits',
                     'quote_request', 'quote_receipt', 'quote_token', 'generation_receipt', 'task_ids',
                     'task', 'tasks', 'order_id', 'payment_status', 'receipt', 'reviewed_materials')
        for row in (job, *job['segments'], journal, *journal['events']):
            if (any(k in row for k in conflicts)
                    or any(row.get(k) for k in ('material_refs', 'reference_asset_ids', 'reference_roles',
                           'paid', 'charged_credits', 'frozen_credits', 'paid_credits', 'writing_rejected_drafts',
                           'paused', 'automation_paused', 'writing_stopped', 'boards_prepared',
                           'customer_specified', 'specified_asset_id', 'specified_material', 'locked',
                           'owner_specified', 'pinned', 'user_specified', 'specified'))
                    or row.get('allow_replacement', True) is not True
                    or row.get('film_run_id', job['film_run_id']) != job['film_run_id']
                    or row.get('project_key', job['project_key']) != job['project_key']):
                return False
        return True
    except (OSError, ValueError, AttributeError, KeyError, TypeError, RuntimeError):
        return False


def advance(path, requested, *, _probe=False):
    # Later steps can diagnose independent errors but cannot advance past a gap.
    if _probe and requested not in (3, 4, 5):
        raise ValueError('WRITING_PROBE_INVALID')
    with state_lock(path):
        job = read(path)
        if route(job, path.parent) in ('resume', 'numbered_story'):
            return {'status':'resume_original', 'next_action':'verify_original_quote_or_task_on_server'
                    if route(job, path.parent) == 'resume' else 'use_original_snapshot',
                    'new_quote_allowed':False, 'creates_task':False, 'reserves_credits':False}
        if ordinary_fiction(job):
            return fiction_guidance(path)
        selecting = requested == 1 and 'material_input' in job
        if selecting:
            from draft_recovery97 import backup
            from film_materials import select_new_frame
            original = read(path)
            if original != job or not _new_frame_editable(path, original):
                return dict(status='blocked', next_action='verify_original_material_binding',
                            replacement_applied=False)
        if job.get('quality_policy_revision', '91') not in ('91', '90', 90, 91, EXP_QUALITY):
            raise ValueError('Existing versioned jobs keep their original workflow.')
        if route(job) == 'customer_directed':
            return {'status':'customer_directed', 'request':job['customer_intro_request']}
        retry = retry_state(path, job)
        if retry == 'stopped':
            raise DraftStopped('WRITING_REVIEW_FAILED: stop this draft after one rewrite')
        if 'writing_policy_digest' in job and job.get('writing_policy_revision') != '92':
            raise ValueError('WRITING_POLICY_REVISION_REQUIRED')
        initialize_policy(job)
        current = job.get('writing_policy_revision') == '92'
        if current and (requested or job.get('writing_version') or job.get('film_run_id')):
            bind_snapshot(path, job, allow_rebind=not selecting and not _probe and ordinary(job))
        rules = writing_rules(job)
        n = completed(job)
        if n == 5 and requested == 6 and not _probe and story95.enabled(job) and ordinary(job):
            from draft_recovery97 import backup, recoverable
            from references97 import plan_for_writing
            if recoverable(path, job):
                updated = plan_for_writing(path, job)
                if updated != job:
                    backup(path, job)
                    job = updated
                    for field in ('quality91_review', 'story_review'):
                        job.pop(field, None)
                    job['writing_steps'] = job['writing_steps'][:4]
                    n, requested = 4, 5
        if requested is None or (requested <= n):
            return guidance(job, n, rules, path)
        if not _probe and requested != n+1:
            raise ValueError(f'WRITING_STEP_REQUIRED: {n+1} {rules[n][0]}')
        project = job.get('project_key') or '__workspace_default__'
        past = history(path, project, five_days=story95.enabled(job))
        if writing93(job):
            past = [r for r in past if r.get('work_id') != job.get('film_run_id')]
        previous = past[-1] if past else {}
        music = form(job) == 'music_brand'
        if requested in (1, 2):
            recover_verified_fields(job, requested)
        event = form(job) == 'event_promo' or (job.get('shop_profile') or {}).get('category') == 'event_promo'
        if requested == 1:
            require_experiment_rules(job)
            if writing93(job):
                from film_index import check_material_analysis
                check_material_analysis(job)
            for source in items(job.get('writing_sources'), 'writing_sources'):
                required(source, 'writing_sources[]')
            shop = job.get('shop_profile') or {}
            required(shop.get('name'), 'shop_profile.name')
            required(shop.get('featured_service'), 'shop_profile.featured_service')
            from film_recovery import film_run_id
            job['writing_steps'] = []
            if not experimental_store(job):
                job.update(quality_policy_revision='91', script_rules_revision='81')
            job.update(writing_version='0.2',
                       film_profile='store_v2', film_run_id=film_run_id(path), film_form='music_brand' if music else 'event_promo' if event else 'genre')
        elif requested == 2:
            cards = items(job.get('knowledge_cards'), 'knowledge_cards')
            for card in cards:
                for field in ('id','fact','source','audience','situation','pain','visible_action','visible_result'):
                    required(card.get(field), 'knowledge_cards.' + field)
                ref = card.get('fact_reference') or {}
                facts = (job['shop_profile'].get('confirmed_facts') or {}).get(ref.get('group'), [])
                index = ref.get('index')
                if type(index) is not int or not 0 <= index < len(facts) or card['fact'] != facts[index]:
                    raise ValueError('knowledge_cards.fact_reference: link each fact to its confirmed source')
            ids = [c['id'] for c in cards]
            if len(set(ids)) != len(ids):
                raise ValueError('knowledge_cards.id: duplicate')
            seen = [r.get('card_id') for r in past]
            eligible = [i for i in ids if i not in seen]
            # Exhausted small catalogues rotate least recently used confirmed facts.
            if writing96(job) and job.get('selected_card_id') in ids:
                job['selection_reason'] = 'Selected sourced selling card.'
            else:
                job['selected_card_id'] = eligible[0] if eligible else min(ids, key=lambda i: max(n for n,x in enumerate(seen) if x==i))
                job['selection_reason'] = 'First unused or least recently delivered sourced selling card.'
        elif requested == 3 and idea_path(job):
            idea = job['film_idea']
            if not isinstance(idea, dict):
                raise ValueError('film_idea: expected an object or null')
            for field in IDEA_FIELDS:
                required(idea.get(field), 'film_idea.' + field)
            # Keep the ledger shape without inventing a grid draw. The review digest includes writing_choice.
            job['writing_choice'] = dict(grid=None, audience=idea['cast'], scene=idea['scene'],
                                         pain=idea['trouble'], opening_image=idea['trouble'],
                                         reason=idea['code'], idea_sha256=sha256(idea))
            job.update(opening_type='film_idea', story_structure='film_idea')
        elif requested == 3 and writing96(job):
            choice = job.get('writing_choice')
            if choice is None:
                choice = items(job.get('writing_candidates'), 'writing_choice or writing_candidates')[0]
            if not isinstance(choice, dict) or not any(isinstance(v, str) and v.strip() for v in choice.values()):
                raise ValueError('writing_choice: supply one topic')
            hook = job.get('topic_hook_check')
            if hook is not None:
                if not isinstance(hook, dict) or type(hook.get('used')) is not bool:
                    raise ValueError('topic_hook_check.used: true or false')
                if hook['used']:
                    required(hook.get('source'), 'topic_hook_check.source')
                    required(hook.get('card_id'), 'topic_hook_check.card_id')
                    if date.fromisoformat(required(hook.get('valid_until'), 'valid_until')) < date.today():
                        raise ValueError('topic_hook_check: expired card')
            job['writing_choice'] = dict(choice)
            job.setdefault('opening_type', 'custom')
            job.setdefault('story_structure', 'custom')
        elif requested == 3:
            catalog = read(RULES/'writing-openings.json')
            candidates = items(job.get('writing_candidates'), 'writing_candidates')
            if len(candidates) != 3:
                raise ValueError('writing_candidates: supply three')
            hook = job.get('topic_hook_check')
            if not isinstance(hook, dict):
                raise ValueError('topic_hook_check: record checked source and outcome')
            required(hook.get('source'), 'topic_hook_check.source')
            if hook.get('used') is True:
                required(hook.get('card_id'), 'topic_hook_check.card_id')
                if date.fromisoformat(required(hook.get('valid_until'), 'valid_until')) < date.today():
                    raise ValueError('topic_hook_check: expired card')
            elif hook.get('used') is False:
                required(hook.get('reason'), 'topic_hook_check.reason')
            else:
                raise ValueError('topic_hook_check.used: true or false')
            for c in candidates:
                for field in ('audience','scene','pain','opening_image','reason'):
                    required(c.get(field), 'writing_candidates.' + field)
                if type(c.get('grid')) is not int or not 1 <= c['grid'] <= 9:
                    raise ValueError('writing_candidates.grid: 1-9')
            ranked = candidates if event or music else sorted(candidates, key=lambda c: repeated_setup(c, past))
            choice = next((c for c in ranked if c['grid'] != previous.get('grid')
                           and all(normalize(c[f]) != normalize(previous.get(f,'')) for f in ('scene','opening_image'))), None)
            if not choice:
                if not story95.enabled(job):
                    raise ValueError('writing_candidates: change the grid, scene and opening image')
                choice = ranked[0]
            job['writing_choice'] = choice
            pool = catalog['event' if event else 'ordinary']
            if music:
                pool = ['低机位跟拍', '动作匹配剪辑', '环境声先入', '节拍特写', '快速推进', '远近景对切']
            available = [v for v in pool if v not in [r.get('opening_type') for r in past[-5:]]]
            if writing96(job):
                matches = matching_openings(choice['pain'], catalog['pain_matches'])
                options = matches or catalog['everyday']
                job['opening_type'] = next((v for v in options if v in available),
                                           next((v for v in options if v != previous.get('opening_type')), options[0]))
            else:
                job['opening_type'] = random.SystemRandom().choice(available or [v for v in pool if v != previous.get('opening_type')])
            job['story_structure'] = 'music_brand' if music else '乙' if previous.get('story_structure') == '甲' else '甲'
        elif requested == 4:
            story = job.get('writing_story') or {}
            required(story.get('synopsis'), 'writing_story.synopsis')
            if music:
                for key in ('beat_plan', 'brand_plan'):
                    required(story.get(key), 'writing_story.' + key)
            elif event and required(story.get('absurd_element'), 'writing_story.absurd_element').casefold() not in ('none','无'):
                raise ValueError('writing_story.absurd_element: events use none')
            elif current:
                summary = story_summary(story, past, job)
                revise = not writing96(job) and [w for w in summary['warnings'] if w != 'WRITING_RECENT_PREMISE_REPEATED']
                if revise and not job.get('writing_revision_requested'):
                    job['writing_revision_requested'] = sha256(story)
                    if not _probe:
                        atomic(path, job)
                    raise ValueError('WRITING_REVISE_ONCE: ' + ','.join(summary['warnings']))
                if revise and job.get('writing_revision_requested') == sha256(story):
                    raise ValueError('WRITING_REVISE_ONCE: pending revised story')
                job['writing_summary'] = summary
            elif not event:
                story.setdefault('absurd_element', 'none')
                required(story['absurd_element'], 'writing_story.absurd_element')
        elif requested == 5:
            if story95.enabled(job) and ordinary(job):
                from references97 import plan_for_writing
                job = plan_for_writing(path, job)
            check_structure(job)
            clips = job.get('segments', job.get('clips', []))
            if current:
                for clip in clips:
                    clip.update(writing_policy_revision='92', planned_seconds=clip['duration_seconds'])
                    if writing96(job):
                        clip['writing_review_revision'] = '96'
            if music:
                from music_brand import validate
                validate(job, path.parent)
            for clip in ([] if music else clips):
                lines, shots = clip['dialogue'], clip['storyboard']
                if not current and not experimental_store(job) and (len(lines) != len(shots) or len(lines) not in (4,5)):
                    raise ValueError('segments: need 4 or 5 paired lines and shots')
                for shot in shots:
                    required(shot.get('sound'), 'storyboard.sound')
                if not current and not experimental_store(job) and str(job.get('speech_language','zh')).lower().startswith('zh') and any(len(normalize(line['text'])) > 16 for line in lines):
                    raise ValueError('dialogue.text: maximum 16 Chinese characters')
            if _probe:
                return
            from film_recovery import film_run_id
            job['creative_record'] = dict(work_id=film_run_id(path), date=date.today().isoformat(),
                           locations=[c['location'] for c in clips], customer_type=job['writing_choice'].get('audience', ''),
                           opening_line=clips[0]['storyboard'][0]['action'] if music or not clips[0]['dialogue']
                           else clips[0]['dialogue'][0]['text'])
        else:
            from writing_refs96 import issue_summary
            report = preflight(job, completing_review=True)
            if report.get('error') in ('FILM_QUALITY_REVIEW_FAILED', 'FILM_QUALITY_REVIEW_REQUIRED'):
                from film_recovery import record_external_event
                from local_state import LocalStateBusy
                try:
                    record_external_event(RULES.parent, path, 'preflight', 'failed', report['error'],
                                          fingerprint=sha256([report.get('draft_sha256'), job.get('quality91_review')]),
                                          failure_report=report)
                except (OSError, ValueError, LocalStateBusy):
                    # Diagnostics must not replace the original review failure.
                    pass
            rejected = job.get('writing_rejected_drafts', [])
            if report.get('error') == 'FILM_QUALITY_REVIEW_FAILED':
                digest = report['draft_sha256']
                if digest not in rejected:
                    job['writing_rejected_drafts'] = rejected + [digest]
                if len(job['writing_rejected_drafts']) >= 2:
                    job['writing_recheck97'] = dict(status='failed', draft=digest, run_id=job.get('film_run_id'))
                if digest not in rejected or retry == 'retry':
                    atomic(path, job)
                fixes = (' ' + issue_summary(report) if report.get('repair_examples')
                         else ''.join(' ' + s for s in report.get('writing_fixes', [])))
                if len(job['writing_rejected_drafts']) >= 2:
                    raise DraftStopped('WRITING_REVIEW_FAILED: stop this draft after one rewrite' + fixes)
                raise ValueError('WRITING_REVIEW_FAILED: revise once' + fixes)
            if report['draft_sha256'] in rejected and retry == 'normal':
                raise ValueError('WRITING_REVIEW_FAILED: revise the rejected draft before review')
            if report['status'] != 'ready':
                issues = report.get('missing_fields', []) + report.get('writing_fixes', [])
                if report.get('error') == 'FILM_QUALITY_REVIEW_REQUIRED':
                    detail = issue_summary(report) if report.get('repair_examples') else str(issues or report['next_action'])
                    raise ReviewRequired(path, job, report, detail)
                if report.get('repair_examples'):
                    raise ValueError(issue_summary(report))
                raise ValueError(str(issues or report['next_action']))
            if writing93(job):
                if story95.enabled(job):
                    story95.verify_history(path, job)
                finalized = story_gate(path, job, finalize=True)
                job['story_receipt'] = story_receipt(job)
            if retry == 'retry':
                job['writing_recheck97'] = dict(status='passed', draft=report['draft_sha256'],
                                               review=sha256(job['quality91_review']), run_id=job['film_run_id'])
        if _probe:
            return
        if selecting:
            import sqlite3
            try:
                job = select_new_frame(job, path)
            except (ValueError, KeyError, TypeError, AttributeError, RuntimeError, OSError, sqlite3.Error):
                return dict(status='blocked', next_action='review_material_candidates',
                            replacement_applied=False, blocks_quote=True)
            if not _new_frame_editable(path, original) or read(path) != original:
                raise ValueError('WRITING_INPUT_CHANGED')
            backup(path, original)
        job['writing_steps'] = job.get('writing_steps', [])[:n] + [sha256(material(job, requested))]
        checkpoint = path.with_name('.'+path.name+'.film-handoff.json')
        if (requested in (5,6) and checkpoint.is_file() and read(checkpoint).get('boards_prepared')
                and story95.enabled(job) and ordinary(job)):
            from film_boards import checkpoint_for, save_prepared
            original = read(path)
            save_prepared(path,original,job,checkpoint_for(path,original))
        else:
            atomic(path, job)
        result = guidance(job, requested, rules, path)
        if requested == 1:
            from production_day import resolve
            day,source = resolve(path,job,bind=True)
            result.update(day=day.isoformat() if day else None,date_source=source)
        if selecting:
            result.update(replacement_applied=True, selected_asset_id=job['material_refs'][0]['asset_id'])
        if requested == 6 and writing96(job):
            from quality91 import checks, required_checks
            entries = job['quality91_review']['checks']
            optional = [key for key in checks(job) if key not in required_checks(job)
                        and isinstance(entries.get(key), dict) and entries[key].get('status') == 'fail']
            history_notes = finalized.get('warnings', [])
            story_notes = job['writing_summary'].get('warnings', [])
            if optional or history_notes or story_notes:
                result['creative_advice'] = dict(advisory_only=True, rewrite_required=False,
                                                 checks=optional, history=history_notes, story=story_notes)
        return result


def repeated_setup(candidate, past):
    fields = ('audience', 'scene', 'opening_image', 'pain')
    return any(sum(bool(old.get(field)) and normalize(candidate[field]) == normalize(old[field])
                   for field in fields) >= 2 for old in past[-7:])


def matching_openings(pain, keywords):
    text = unicodedata.normalize('NFKC', pain).casefold()
    words = set(re.findall(r'[a-z0-9_]+', text))
    # The catalogue stores this English word family as a stem, not a complete word.
    if words.intersection(('misunderstand', 'misunderstands', 'misunderstanding', 'misunderstandings', 'misunderstood')):
        words.add('misunderst')
    compact = normalize(pain)
    return [kind for kind, terms in keywords.items()
            if any(term.casefold() in words if term.isascii() else normalize(term) in compact
                   for term in terms)]


def timing_advice(job, step):
    from store_film import dialogue_seconds92
    clips = job.get('segments', job.get('clips')) or []
    advice = dict(duration_target_seconds=40, duration_target_range_seconds=[38, 42],
                  timing_basis='dialogue' if step == 4 else 'storyboard')
    if step == 4:
        story = job.get('writing_story') or {}
        raw = story.get('dialogue')
        if raw is None and isinstance(clips, list):
            raw = [line for clip in clips if isinstance(clip, dict) and isinstance(clip.get('dialogue'), list)
                   for line in clip['dialogue']]
        if not isinstance(raw, list) or not raw:
            return dict(advice, timing_hint='请提供 writing_story.dialogue[] 后估时 / Add dialogue to estimate duration.')
        lines = [dict(text=line) if isinstance(line, str) else line for line in raw]
        if not all(isinstance(line, dict) and isinstance(line.get('text'), str) and line['text'].strip()
                   for line in lines):
            return dict(advice, timing_hint='每句需有正文 / Use strings or dialogue[].text.')
        silent = story.get('silent_seconds')
        if type(silent) not in (int, float) or not 0 <= silent < float('inf'):
            silent = 5
            advice['silent_seconds_assumed'] = True  # 1.5s reaction + 3.5s ending.
    else:
        lines = [line for clip in clips for line in clip['dialogue']]
        silent = sum(shot['end_seconds'] - shot['start_seconds'] for clip in clips
                     for shot in clip['storyboard'] if not shot['dialogue_indexes'])
    spoken = dialogue_seconds92(lines, job.get('speech_language'), review96=True)
    if spoken is None:
        return dict(advice, timing_hint='暂无法估时，请核对对白语言 / Check the speech language.')
    # Storyboard durations already include pauses and all non-speaking shots.
    raw_seconds = spoken + silent if step == 4 else sum(clip['duration_seconds'] for clip in clips)
    estimate = raw_seconds / 1.25
    advice.update(dialogue_seconds=round(spoken, 2), silent_seconds=round(silent, 2),
                  estimated_seconds_at_1_25x=round(estimate, 2), duration_target_warning=not 38 <= estimate <= 42)
    long_lines = [n for n, line in enumerate(lines, 1)
                  if len(re.findall(r'[\u3400-\u9fff\U00020000-\U000323af]', line['text'])) >= 20]
    if long_lines:
        advice.update(long_dialogue_lines=long_lines,
                      dialogue_hint='中文单句约20字或以上，建议精简 / Consider shortening long Chinese lines.')
    return advice


def guidance(job, count, rules, path=None):
    if form(job) == 'music_brand':
        from music_brand import steps
        rules = rules[:3] + steps(job)
    result = {'completed':count, 'next':rules[count] if count < 6 else None}
    if count == 0 and ordinary(job):
        from film_intake97 import intake
        result['intake'] = intake(job, job.get('content_rules') or {})
    if count == 5 and story95.enabled(job):
        from references97 import summary
        result['reference_plan'] = summary(job)
    if idea_path(job):
        result['film_idea'] = job['film_idea']
    if writing93(job):
        result['writing_checks_revision'] = '93'
        if writing94(job):
            result['writing_review_revision'] = job['writing_review_revision']
        if count >= 5 and path is not None:
            result['story_history'] = story_gate(path, job, verify=count == 6)
            if count == 6 and writing96(job):
                result['story_history'].pop('warnings', None)
            if count == 5 and story95.enabled(job):
                result['story95_history'] = story95.history_template(path, job)
    if job.get('writing_policy_revision') == '92':
        result.update(writing_policy_revision='92', writing_policy_digest=job.get('writing_policy_digest'))
        from store_storyboard import writing_seconds
        result['duration_choices'] = list(writing_seconds(job))
        result['model_quote_required'] = True
        if count >= 4 and isinstance(job.get('writing_summary'), dict):
            result['writing_summary'] = job['writing_summary']
            if count == 6 and writing96(job):
                result['writing_summary'] = {k:v for k,v in job['writing_summary'].items() if k != 'warnings'}
        if writing96(job):
            if count == 3:
                result['timing_hint'] = ('写完对白填 writing_story.dialogue[]，无对白秒数填 silent_seconds，'
                                         '未填预留5秒。Add dialogue and optional silent_seconds (default 5s).')
            elif count in (4, 5):
                result.update(timing_advice(job, count))
                if job.get('story95_revision')=='95' and path:
                    result['asset_preparation'] = ['python','.thinknova-run.py','film-direct',
                        '--project-key',job.get('project_key') or 'default','--job',str(path),'--prepare-assets']
    if count >= 2 and 'selected_card_id' in job:
        result['selected_card_id'] = job['selected_card_id']
    if count >= 3 and all(k in job for k in ('writing_choice', 'opening_type', 'story_structure')):
        result.update(choice=job['writing_choice'], opening_type=job['opening_type'], structure=job['story_structure'])
        if form(job) == 'music_brand' or idea_path(job) or writing96(job):
            return result
        result['examples'] = [x for x in read(RULES/'writing-openings.json')['examples']
                              if x['type'] == job['opening_type']]
    return result


def step_context(path, step=None):
    job = read(path)
    if not isinstance(job, dict):
        raise ValueError('FILM_SCRIPT_DRAFT_INVALID')
    route_name = route(job, path.parent)
    if route_name in ('resume', 'numbered_story', 'customer_directed'):
        return dict(status=route_name, next_action='use_original_snapshot' if route_name != 'customer_directed'
                    else 'follow_customer_direction', allow_create=False)
    if ordinary_fiction(job):
        return fiction_guidance(path)
    if retry_state(path, job) == 'stopped':
        return DraftStopped('WRITING_REVIEW_FAILED').result()
    # Only initialize an unsaved workflow in memory. Never bind or create a run here.
    if not job.get('writing_version') and 'writing_review_revision' not in job:
        initialize_policy(job)
    count = completed(job)
    current = step or count + 1
    if current == 7:
        return dict(status='complete', completed=count, next_action='film-preflight --script-only')
    rules = writing_rules(job)
    if form(job) == 'music_brand':
        from music_brand import steps
        rules = rules[:3] + steps(job)
    result = dict(status='writing', completed=count, step=current, next=rules[current-1])
    if current == 6 and count == 5:
        result.update(review_steps(path, job))
    if idea_path(job) and current in (3, 4):
        result['film_idea'] = job['film_idea']
    if writing96(job):
        sections = ('1', '2', '3', '4', '4.5–7', '8')
        result['reference'] = 'workflow/story96.md §' + sections[current-1]
        if current == 4:
            result['style_reference'] = 'workflow/styles96.md'
    return result


def step_context_cli(argv):
    parser = argparse.ArgumentParser(prog='film-step-context', allow_abbrev=False)
    parser.add_argument('job', type=Path)
    parser.add_argument('--step', type=int, choices=range(1, 7))
    args = parser.parse_args(argv)
    result = step_context(args.job, args.step)
    emit(result)
    return 2 if result.get('next_action') == 'stop_this_draft' else 0


def batch_check(path, *, host=None):
    state = advance(path, None)
    if 'completed' not in state:
        return state
    if not state['completed']:
        raise ValueError('WRITING_STEP_REQUIRED: 1')
    from server_writer import prepare as server_draft
    writer = server_draft(path, host) if state['completed'] in (2,3) else None
    groups = {}
    dialogue_timing = {}
    for step in range(state['completed'] + 1, 6):
        if writer and writer.get('tool'):
            return dict(state, status='writing', server_writer=writer, next_action=writer['tool'],
                        creates_task=False, reserves_credits=False)
        try:
            result = advance(path, step, _probe=bool(groups))
            if result is not None:
                if 'completed' not in result:
                    return result
                state = result
                if step in (2,3) and not groups and (not writer or writer['status']=='keep_original'):
                    writer = server_draft(path, host)
                if step == 4:
                    dialogue_timing = {key: state[key] for key in (
                        'estimated_seconds_at_1_25x', 'duration_target_warning', 'timing_hint',
                        'long_dialogue_lines', 'silent_seconds_assumed') if key in state}
        except DraftStopped:
            raise
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
            message = str(exc)
            cause = message.partition(':')[0]
            group = groups.setdefault(cause, dict(cause=cause, steps=[], details=[]))
            issue = writing_field_issue(exc)
            if issue:
                group['next_action'] = issue['next_action']
                group.setdefault('missing_fields', []).extend(issue['missing_fields'])
            group['steps'].append(step)
            if message not in group['details']:
                group['details'].append(message)
    if dialogue_timing:
        state['step_four_timing'] = dialogue_timing
    if groups:
        return dict(status='blocked', server_writer=writer, completed=state['completed'], step=state['completed'] + 1,
                    issues=list(groups.values()), next_action='fix_then_repeat_batch',
                    step_four_timing=dialogue_timing, creates_task=False, reserves_credits=False)
    return dict(state, status='checked', server_writer=writer, creates_task=False, reserves_credits=False)


def run(argv, host=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('job', type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--complete', type=int, choices=range(1,7))
    action.add_argument('--server-draft', action='store_true')
    action.add_argument('--writer-response', type=Path)
    action.add_argument('--batch', action='store_true', help='Check steps 2-5 after completing step 1')
    action.add_argument('--import-history', type=Path, help='Import authorized local story history for this project')
    args = parser.parse_args(argv)
    if args.import_history:
        from creative_review import import_story_history
        payload = read(args.import_history)
        with state_lock(args.job):
            job = read(args.job)
            project = job.get('project_key') or '__workspace_default__'
            if not isinstance(payload, dict) or payload.get('project_key') != project:
                raise ValueError('STORY_PROJECT_MISMATCH')
            rows = payload.get('rows')
            state = args.job.with_name('.' + args.job.name + '.film-state.json')
            current_run = read(state).get('run_id') if state.is_file() else None
            if (not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows)
                    or any(row.get('work_id') in (current_run, job.get('film_run_id')) for row in rows)):
                raise ValueError('STORY_IMPORT_INVALID_OR_SELF')
            added = import_story_history(args.job, project, rows, authorization=payload.get('authorization'))
        emit(dict(status='imported', project_key=project, added=added, creates_task=False,
                  reserves_credits=False))
        return 0
    try:
        from server_writer import prepare as server_draft
        if args.server_draft or args.writer_response:
            emit(server_draft(args.job, host, args.writer_response))
            return 0
        if args.complete is None:
            seed = read(args.job)
            if isinstance(seed,dict) and ordinary_fiction(seed) and seed.get('story_seed') and not (seed.get('clips') or seed.get('segments')):
                emit(server_draft(args.job, host))
                return 0
        result = batch_check(args.job, host=host) if args.batch else advance(args.job, args.complete)
        if args.complete in (2,3) and result.get('completed') == args.complete:
            writer = server_draft(args.job, host)
            result['server_writer'] = writer
            if writer.get('tool') or writer.get('next_action'):
                result['next_action'] = writer.get('tool') or writer['next_action']
        emit(result)
        return 2 if result.get('status') == 'blocked' else 0
    except DraftStopped as exc:
        emit(exc.result())
        return 2
    except ReviewRequired as exc:
        emit(exc.result)
        return 2
