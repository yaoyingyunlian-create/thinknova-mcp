"""Advance one saved writing stage; all state stays in the project's job JSON."""
import argparse
import json
import random
from datetime import date
from pathlib import Path

from automation import atomic
from creative_review import normalize, story_gate
from local_state import state_lock
from quality91 import check_structure, form, preflight, sha256, writing93, writing94, writing96
from quality_policy import EXP_QUALITY, experimental_store, require_experiment_rules

RULES = Path(__file__).parent / 'rules'


def writing_rules(job, *, review_context=False):
    if job.get('writing_policy_revision') == '92':
        rules = read(RULES/'writing-v03.json')
        # Retain the exact original review context for saved drafts.
        if not review_context or job.get('writing_review_revision') in ('95', '96'):
            rules[4][2] = rules[4][3]
        if job.get('writing_review_revision') in ('95', '96'):
            rules[5][3] += ' ' + rules[5][4]
        if writing96(job):
            rules[3][1] += '; film_type, style, absurdity=none/light/medium/heavy, body_service=true/false'
            rules[3][2] += ' ' + rules[3][3]
            rules[4][2] = rules[4][4]
            rules[5][3] += ' ' + rules[5][5]
            if not review_context:
                rules[5][3] += (' 原稿引用按定位自动补齐；独立审稿分别说明现实因果、前三句承接、实际使用及可见结果。'
                                '全片不重复对白。')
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
    if step == 6 and writing93(job):
        data.update(story_review=job.get('story_review'), story_receipt=job.get('story_receipt'))
    return data


def completed(job):
    saved = job.get('writing_steps', [])
    if not isinstance(saved, list) or job.get('writing_version') != '0.2':
        return 0
    for n, digest in enumerate(saved[:6], 1):
        if sha256(material(job, n)) != digest:
            return n-1
    return min(len(saved), 6)


def check_ready(job):
    n = completed(job)
    if n < 6:
        raise ValueError(f'WRITING_STEP_REQUIRED: {n+1} ' + writing_rules(job)[n][0])
    if writing93(job) and job.get('story_receipt') != story_receipt(job):
        raise ValueError('STORY_FINALIZATION_REQUIRED')


def story_receipt(job):
    from quality91 import draft_sha256
    return sha256([draft_sha256(job), job.get('story_review'), job.get('quality91_review')])


def history(path, project):
    import hashlib
    root = next((p for p in path.resolve().parents if (p/'.thinknova-toolkit.json').is_file()), path.parent)
    file = root/'.thinknova'/'creative-review'/(hashlib.sha256(project.encode()).hexdigest()+'.json')
    return read(file).get('history', [])[-7:] if file.is_file() else []


def route(job, base=None):
    """Only a real receipt/source or an explicit alternative workflow can resume outside writing."""
    experimental = experimental_store(job)
    if job.get('story_narrative') is True or job.get('story_plan') and str(job.get('script_rules_revision')) == '65':
        return 'numbered_story'
    clips = job.get('segments') or job.get('clips') or []
    for entry in [job, *(clips if isinstance(clips, list) else [])]:
        if not isinstance(entry, dict):
            continue
        receipt = entry.get('generation_quote') or {}
        if (entry.get('task_id') or entry.get('task_no') or entry.get('quote_id')
                or entry.get('quote_fingerprint') or isinstance(receipt, dict) and any(
                    receipt.get(k) for k in ('quote_id', 'quote_fingerprint', 'script_rules_revision'))
                or base and entry.get('file') and (base / entry['file']).is_file()):
            return 'resume'
    if experimental:
        return 'guided'
    if form(job) == 'shop' and isinstance(job.get('customer_intro_request'), str) and job['customer_intro_request'].strip():
        return 'customer_directed'
    if (form(job) == 'music_brand' or job.get('film_profile') == 'store_v2' or job.get('shop_profile') or job.get('writing_version')
            or job.get('quality_policy_revision') or str(job.get('script_rules_revision')) == '81'
            or str(job.get('script_rules_revision')) in ('64','65')):
        return 'guided'
    return 'other'


class DraftStopped(ValueError):
    def result(self):
        return dict(status='blocked', stage='film-writing', draft_status='stopped',
                    error='WRITING_REVIEW_FAILED', detail=str(self),
                    warning='这条稿已停，可以另写一条。This draft stopped; use a new JOB for a new story.',
                    next_action='stop_this_draft', creates_task=False, reserves_credits=False)


def prepare(path):
    """Resume at the first incomplete step. Never synthesize a fact or review."""
    with state_lock(path):
        job = read(path)
        if route(job, path.parent) != 'guided':
            return None
        if len(job.get('writing_rejected_drafts', [])) >= 2:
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
            if 'completed' not in state:
                raise ValueError('FILM_RUN_CHANGED: reload original task')
        except DraftStopped as exc:
            return exc.result()
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            return dict(state, status='writing', stage='film-writing', step=step,
                        error='WRITING_STEP_REQUIRED', detail=str(exc),
                        next_action='complete_current_step_from_local_sources_then_repeat_preflight',
                        resume=['python', '.thinknova-run.py', 'film-preflight', str(path), '--script-only'],
                        creates_task=False, reserves_credits=False)
    return None


def initialize_policy(job):
    if 'writing_policy_revision' in job or route(job) != 'guided':
        return
    if (experimental_store(job) or form(job) not in ('genre', 'shop') or job.get('event_promo')
            or (job.get('shop_profile') or {}).get('category') == 'event_promo'
            or job.get('writing_version') or job.get('writing_steps')
            or any(job.get(k) for k in ('segments', 'clips', 'writing_story', 'quality91_review'))):
        return
    job.update(writing_policy_revision='92', quality_policy_revision='91', script_rules_revision='81')
    # A preselected card and the old two-reversal shot plan survive removal of clips for a rewrite.
    reversals = job.get('reversals')
    legacy_plan = (job.get('selected_card_id') and job.get('selection_reason')
                   and isinstance(reversals, list) and len(reversals) == 2
                   and all(isinstance(r, dict) and type(r.get('shot')) is int and r['shot'] > 0
                           and r.get('result') for r in reversals))
    if form(job) == 'genre' and not legacy_plan:
        job['writing_checks_revision'] = '93'
        job.setdefault('writing_review_revision', '96')


def bind_snapshot(path, job):
    from film_recovery import film_run_id
    from quality91 import bind_policy
    run_id = film_run_id(path)
    key = job.get('project_key') or 'default'
    if job.get('film_run_id', run_id) != run_id:
        raise ValueError('WRITING_POLICY_RUN_CHANGED')
    sidecar = path.with_name('.' + path.name + '.rule-check.json')
    if sidecar.exists():
        saved = read(sidecar)
        snap = saved.get('snapshot') or {}
        if (saved.get('run_id') != run_id or saved.get('project_key', key) != key
                or snap.get('project_key') != key or snap.get('source') != 'get_content_rules'):
            raise ValueError('WRITING_POLICY_SNAPSHOT_MISMATCH')
        bind_policy(job, rules=snap)
    elif 'content_rules' in job:
        rules = job['content_rules']
        if not isinstance(rules, dict) or rules.get('film_run_id') != run_id or (rules.get('project_key') or 'default') != key:
            raise ValueError('WRITING_POLICY_SNAPSHOT_MISMATCH')
        bind_policy(job, rules=rules)
    elif not job.get('writing_policy_digest') or job.get('film_run_id', run_id) != run_id:
        raise ValueError('WRITING_POLICY_UNAVAILABLE: snapshot get_content_rules for this run')
    bind_policy(job)


def story_summary(story, past, job):
    if writing96(job):
        for field in ('film_type', 'style'):
            required(story.get(field), 'writing_story.' + field)
        if (type(story.get('body_service')) is not bool
                or story.get('absurdity') not in ('none', 'light', 'medium', 'heavy')
                or story['body_service'] and story['absurdity'] == 'heavy'):
            raise ValueError('WRITING_ABSURDITY_INVALID: body services cannot use heavy')
    mode = story.setdefault('mode', 'absurd')
    if mode not in ('absurd', 'misunderstanding'):
        raise ValueError('WRITING_MODE_INVALID')
    premise = story.get('absurd_element' if mode == 'absurd' else 'misunderstanding')
    warnings = []
    if not isinstance(premise, str) or normalize(premise) in ('', 'none', '无'):
        warnings.append('WRITING_PREMISE_MISSING')
    elif any(normalize(premise) == normalize(row.get('premise', '')) for row in past[-3:]):
        raise ValueError('WRITING_RECENT_PREMISE_REPEATED')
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


def advance(path, requested):
    with state_lock(path):
        job = read(path)
        if route(job, path.parent) in ('resume', 'numbered_story'):
            return {'status':'resume_original', 'next_action':'use_original_snapshot'}
        if job.get('quality_policy_revision', '91') not in ('91', '90', 90, 91, EXP_QUALITY):
            raise ValueError('Existing versioned jobs keep their original workflow.')
        if route(job) == 'customer_directed':
            return {'status':'customer_directed', 'request':job['customer_intro_request']}
        if len(job.get('writing_rejected_drafts', [])) >= 2:
            raise DraftStopped('WRITING_REVIEW_FAILED: stop this draft after one rewrite')
        if 'writing_policy_digest' in job and job.get('writing_policy_revision') != '92':
            raise ValueError('WRITING_POLICY_REVISION_REQUIRED')
        initialize_policy(job)
        current = job.get('writing_policy_revision') == '92'
        if current and (requested or job.get('writing_version')):
            bind_snapshot(path, job)
        rules = writing_rules(job)
        n = completed(job)
        if requested is None or (requested <= n):
            return guidance(job, n, rules, path)
        if requested != n+1:
            raise ValueError(f'WRITING_STEP_REQUIRED: {n+1} {rules[n][0]}')
        project = job.get('project_key') or '__workspace_default__'
        past = history(path, project)
        if writing93(job):
            past = [r for r in past if r.get('work_id') != job.get('film_run_id')]
        previous = past[-1] if past else {}
        catalog = read(RULES/'writing-openings.json')
        music = form(job) == 'music_brand'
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
            job['selected_card_id'] = eligible[0] if eligible else min(ids, key=lambda i: max(n for n,x in enumerate(seen) if x==i))
            job['selection_reason'] = 'First unused or least recently delivered sourced selling card.'
        elif requested == 3:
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
                raise ValueError('writing_candidates: change the grid, scene and opening image')
            job['writing_choice'] = choice
            pool = catalog['event' if event else 'ordinary']
            if music:
                pool = ['低机位跟拍', '动作匹配剪辑', '环境声先入', '节拍特写', '快速推进', '远近景对切']
            available = [v for v in pool if v not in [r.get('opening_type') for r in past[-5:]]]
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
                if summary['warnings'] and not job.get('writing_revision_requested'):
                    job['writing_revision_requested'] = sha256(story)
                    atomic(path, job)
                    raise ValueError('WRITING_REVISE_ONCE: ' + ','.join(summary['warnings']))
                if summary['warnings'] and job.get('writing_revision_requested') == sha256(story):
                    raise ValueError('WRITING_REVISE_ONCE: pending revised story')
                job['writing_summary'] = summary
            elif not event:
                story.setdefault('absurd_element', 'none')
                required(story['absurd_element'], 'writing_story.absurd_element')
        elif requested == 5:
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
            from film_recovery import film_run_id
            job['creative_record'] = dict(work_id=film_run_id(path), date=date.today().isoformat(),
                           locations=[c['location'] for c in clips], customer_type=job['writing_choice']['audience'],
                           opening_line=clips[0]['storyboard'][0]['action'] if music else clips[0]['dialogue'][0]['text'])
        else:
            report = preflight(job, completing_review=True)
            rejected = job.get('writing_rejected_drafts', [])
            if report.get('error') == 'FILM_QUALITY_REVIEW_FAILED':
                digest = report['draft_sha256']
                if digest not in rejected:
                    job['writing_rejected_drafts'] = rejected + [digest]
                    atomic(path, job)
                fixes = ''.join(' ' + s for s in report.get('writing_fixes', []))
                if len(job['writing_rejected_drafts']) >= 2:
                    raise DraftStopped('WRITING_REVIEW_FAILED: stop this draft after one rewrite' + fixes)
                raise ValueError('WRITING_REVIEW_FAILED: revise once' + fixes)
            if report['draft_sha256'] in rejected:
                raise ValueError('WRITING_REVIEW_FAILED: revise the rejected draft before review')
            if report['status'] != 'ready':
                issues = report.get('missing_fields', []) + report.get('writing_fixes', [])
                if report.get('repair_examples'):
                    raise ValueError(json.dumps(dict(issues=issues, examples=report['repair_examples']),
                                                ensure_ascii=False))
                raise ValueError(str(issues or report['next_action']))
            if writing93(job):
                story_gate(path, job, finalize=True)
                job['story_receipt'] = story_receipt(job)
        job['writing_steps'] = job.get('writing_steps', [])[:n] + [sha256(material(job, requested))]
        atomic(path, job)
        return guidance(job, requested, rules, path)


def repeated_setup(candidate, past):
    fields = ('audience', 'scene', 'opening_image', 'pain')
    return any(sum(bool(old.get(field)) and normalize(candidate[field]) == normalize(old[field])
                   for field in fields) >= 2 for old in past[-7:])


def guidance(job, count, rules, path=None):
    if form(job) == 'music_brand':
        from music_brand import steps
        rules = rules[:3] + steps(job)
    result = {'completed':count, 'next':rules[count] if count < 6 else None}
    if writing93(job):
        result['writing_checks_revision'] = '93'
        if writing94(job):
            result['writing_review_revision'] = job['writing_review_revision']
        if count >= 5 and path is not None:
            result['story_history'] = story_gate(path, job, verify=count == 6)
    if job.get('writing_policy_revision') == '92':
        result.update(writing_policy_revision='92', writing_policy_digest=job.get('writing_policy_digest'))
        from store_storyboard import writing_seconds
        result['duration_choices'] = list(writing_seconds(job))
        result['model_quote_required'] = True
        if count >= 4:
            result['writing_summary'] = job['writing_summary']
    if count >= 2:
        result['selected_card_id'] = job['selected_card_id']
    if count >= 3:
        result.update(choice=job['writing_choice'], opening_type=job['opening_type'], structure=job['story_structure'])
        if form(job) == 'music_brand':
            return result
        result['examples'] = [x for x in read(RULES/'writing-openings.json')['examples']
                              if x['type'] == job['opening_type']]
    return result


def run(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('job', type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--complete', type=int, choices=range(1,7))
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
        print(json.dumps(dict(status='imported', project_key=project, added=added, creates_task=False,
                              reserves_credits=False), ensure_ascii=False))
        return 0
    try:
        print(json.dumps(advance(args.job, args.complete), ensure_ascii=False))
    except DraftStopped as exc:
        print(json.dumps(exc.result(), ensure_ascii=False))
        return 2
    return 0
