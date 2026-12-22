"""Deterministic draft references only. Never infer judgments or authorization."""
from copy import deepcopy
import re

from story_plan import effective_line


SEMANTICS = {
    'real_world_causality': '去掉夸张后，解释麻烦为何发生、服务为何能解决，指出因果断点。',
    'opening_three_lines': '逐句核对前三句是谁、在哪家店、遇到什么麻烦、为何着急、对话怎样承接。',
    'visible_usage_result': '核对谁怎样实际使用、对象发生什么可见变化；仅展示或口述不算。',
}


def _fill(item, key, value):
    if isinstance(item, dict) and item.get(key) in (None, '', [], [''], ['', ''], ['', '', '']):
        item[key] = value


def _at(items, number):
    return items[number-1] if type(number) is int and 1 <= number <= len(items) else {}


def references(job, original):
    report = deepcopy(original)
    clips = job.get('segments', job.get('clips'))
    shots = [shot for clip in clips for shot in clip['storyboard']]
    spoken = [line['text'] for clip in clips for line in clip['dialogue']]
    turns = job['reversals']
    shop = job.get('shop_profile')
    shop = shop if isinstance(shop, dict) else {}
    action = report.get('action_evidence')
    if isinstance(action, dict) and 'spec' not in action:
        _fill(action, 'text', shop.get('viewer_action'))
    confirmed = job.get('confirmed_closing_lines')
    _fill(action, 'closing_lines', deepcopy(confirmed) if confirmed else [spoken[-1]])
    facts = shop.get('confirmed_facts')
    evidence = report.get('fact_evidence')
    for fact in evidence if isinstance(evidence, list) else []:
        if isinstance(fact, dict) and isinstance(facts, dict) and isinstance(fact.get('group'), str):
            values = facts.get(fact['group'])
            i = fact.get('index')
            if isinstance(values, list) and type(i) is int and 0 <= i < len(values):
                _fill(fact, 'text', values[i])
    proof = report.get('writing_checks')
    if not isinstance(proof, dict):
        return report
    rows = proof.get('lines')
    for clip, row in zip(clips, rows if isinstance(rows, list) else []):
        for line, item in zip(clip['dialogue'], row if isinstance(row, list) else []):
            _fill(item, 'text', line['text'])
    _fill(proof, 'closing_destination', shop.get('name'))
    clip = _at(clips, proof.get('customer_segment'))
    number = proof.get('customer_line')
    line = _at(clip.get('dialogue', []), number)
    if line:
        _fill(proof, 'customer_request', line['text'])
        _fill(proof, 'customer_speaker', line['speaker'].strip())
        _fill(proof, 'customer_location', clip.get('location'))
        for shot in clip['storyboard']:
            if shot['dialogue_indexes'] == [number]:
                _fill(proof, 'customer_interaction', shot['action'])
    clip = _at(clips, proof.get('usage_segment'))
    shot = _at(clip.get('storyboard', []), proof.get('usage_shot'))
    if shot:
        _fill(proof, 'usage_action', shot['action'])
        cards = job.get('knowledge_cards')
        for card in cards if isinstance(cards, list) else []:
            if isinstance(card, dict) and card.get('id') == job.get('selected_card_id'):
                _fill(proof, 'usage_result', card.get('visible_result'))
    standards = proof.get('standards')
    if not isinstance(standards, dict) or len(turns) < 4:
        return report
    solution = turns[3]['shot']
    after = sum(len(s['dialogue_indexes']) for s in shots[:solution])
    refs = dict(causal_chain=dict(cause=spoken[0], solution=turns[3]['result']),
                opening_two_lines=dict(lines=spoken[:2]),
                three_new_consequences=dict(results=[t['result'] for t in turns[:3]],
                                            actions=[shots[t['shot']-1]['action'] for t in turns[:3]]),
                resolved_without_repeating_trouble=dict(after_lines=spoken[after:]),
                closing_service_place_time=dict(line=spoken[-1]),
                silent_epilogue=dict(action=shots[-1]['action']),
                ending_visual=dict(action=shots[-1]['action']))
    for key, fields in refs.items():
        for field, value in fields.items():
            _fill(standards.get(key), field, value)
    for key in ('reaction', 'reveal_closeup', 'service_steps', 'two_twists'):
        item = standards.get(key)
        if not isinstance(item, dict):
            continue
        shot = _at(shots, item.get('shot'))
        if shot:
            _fill(item, 'action', shot['action'])
            if key == 'reveal_closeup':
                _fill(item, 'framing', shot['framing'])
        numbers = item.get('shots')
        if isinstance(numbers, list) and all(_at(shots, n) for n in numbers):
            _fill(item, 'actions', [shots[n-1]['action'] for n in numbers])
    return report


def duplicates(clips):
    seen = {}
    for i, clip in enumerate(clips):
        for j, line in enumerate(clip['dialogue']):
            path = f'segments[{i}].dialogue[{j}]'
            key = effective_line(line['text'])
            if key in seen:
                yield f'{path}: 重复对白，首次在 {seen[key]}'
            else:
                seen[key] = path


def example(path):
    if 'independent_context' in path:
        return '独立读稿后记录实际输入及依据 / Record actual isolated inputs: evidence=["<原稿位置 + 读者复述>"]'
    if 'closing' in path:
        return '按真实店铺资料引用 / Quote the source: "<行动><店名>，约<时间>做<服务>"'
    if 'usage' in path:
        return '引用实际使用镜头 / Cite visible use: "<第几镜> <谁使用> <可见变化>"'
    if 'fact' in path or 'knowledge' in path:
        return '核对资料 / Check source: "<已确认资料位置> → <逐字引用>"'
    if 'dialogue' in path:
        return '改写重复句 / Revise: "<上一句的问题> → <新回答或动作>"'
    return '独立说明 / Explain: "<段号及原句> → <判断理由>"'


def compact(result):
    if result['status'] != 'blocked':
        return result
    groups = {}
    for field in ('writing_fixes', 'missing_fields'):
        for msg in result.get(field, []):
            path = msg.split(':', 1)[0]
            key = re.sub(r'\[\d+\]|\.\d+\b', '[*]', path)
            if key.startswith('quality91_review.checks.'):
                key = 'quality91_review.checks'
            groups.setdefault(key, (field, msg))
    result['issue_group_count'] = len(groups)
    result['repair_examples'] = {key: example(key) for key in list(groups)[:5]}
    for field in ('writing_fixes', 'missing_fields'):
        if field in result:
            result[field] = [msg for kind, msg in list(groups.values())[:5] if kind == field]
    return result
