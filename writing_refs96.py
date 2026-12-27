"""Deterministic draft references only. Never infer judgments or authorization."""
from copy import deepcopy
import json
import re

from story_plan import effective_line


SEMANTICS = {
    'real_world_causality': '去掉夸张后，解释麻烦为何发生、服务为何能解决，指出因果断点。',
    'opening_three_lines': '逐句核对前三句是谁、在哪家店、遇到什么麻烦、为何着急、对话怎样承接。',
    'visible_usage_result': '核对谁怎样实际使用、对象发生什么可见变化；仅展示或口述不算。',
}


def snapshot(job, base=None):
    clips = job.get('segments') or job.get('clips') or []
    for row in [job, *(clips if isinstance(clips, list) else [])]:
        if not isinstance(row, dict):
            continue
        receipt = row.get('generation_quote')
        if (isinstance(receipt, dict) and receipt.get('quote_only') is True
                and receipt.get('creates_task') is False and receipt.get('reserves_credits') is False
                and type(receipt.get('estimated_credits')) is int and receipt['estimated_credits'] >= 0):
            return True
        for entry in (row, receipt if isinstance(receipt, dict) else {}):
            if (any(isinstance(entry.get(k), str) and entry[k].strip()
                    for k in ('task_no', 'task_id', 'quote_id'))
                    or type(entry.get('task_id')) is int and entry['task_id'] > 0
                    or re.fullmatch('[a-f0-9]{64}', str(entry.get('quote_fingerprint', '')))):
                return True
        if base and row.get('file') and (base / row['file']).is_file():
            return True
    return False


def contradictory(reason):
    # Only explicit negative findings, not a verdict about the underlying script.
    return isinstance(reason, str) and bool(re.search(
        r'不通过|未通过|不合格|语义不完整|句子不完整|断在半句|无法复述|看不懂|因果不成立|'
        r'缺乏因果|逻辑不通|没有实际使用|未展示使用|没有可见结果|前后矛盾|'
        r'不通過|語義不完整|無法復述|因果不通|未展示使用過程|'
        r'\b(?:fails?|failed|incomplete sentence|not complete|cannot retell|no visible result|'
        r'not demonstrated|does not follow|not shown)\b', reason, re.I))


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
    turns = job.get('reversals')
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
    if (not isinstance(standards, dict) or not isinstance(turns, list) or len(turns) < 4
            or not all(isinstance(t, dict) and type(t.get('shot')) is int
                       and 1 <= t['shot'] <= len(shots) and isinstance(t.get('result'), str)
                       for t in turns[:4])):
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
    if 'blind_retelling' in path:
        return '独立复述麻烦、发现、结局，source_quotes 分别引用开场、破局、尾声 / Cite opening, solution and ending.'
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


def issue_summary(result):
    return json.dumps(dict(issues=result.get('writing_fixes', []) + result.get('missing_fields', []),
                           total=result['issue_group_count'], remaining=result['remaining_issue_group_count'],
                           examples=result['repair_examples']), ensure_ascii=False)


def compact(result):
    if result['status'] != 'blocked':
        return result
    groups = {}
    for field in ('writing_fixes', 'missing_fields'):
        for msg in result.get(field, []):
            path = msg.split(':', 1)[0]
            key = re.sub(r'\[\d+\]|\.\d+\b', '[*]', path)
            key = key.removeprefix('quality91_review.checks.').removeprefix('writing_checks.standards.')
            key = key.removesuffix('.reason')
            if 'closing' in msg:
                key = 'closing'
            elif 'blind_retelling' in msg:
                key = 'blind_retelling'
            elif 'usage_' in msg or key == 'visible_usage_result':
                key = 'usage'
            elif '重复对白' in msg:
                key = 'dialogue.duplicate'
            elif 'short_reason' in msg:
                key = 'dialogue.short_reason'
            elif 'customer_' in msg:
                key = 'customer'
            elif key.startswith('segments[') and '(' in msg and msg.endswith(')'):
                key = msg.rsplit('(', 1)[1][:-1]
            groups.setdefault(key, (field, msg))
    result['issue_group_count'] = len(groups)
    result['remaining_issue_group_count'] = max(0, len(groups) - 5)
    result['repair_examples'] = {key: example(key) for key in list(groups)[:5]}
    for field in ('writing_fixes', 'missing_fields'):
        if field in result:
            result[field] = [msg for kind, msg in list(groups.values())[:5] if kind == field]
    return result
