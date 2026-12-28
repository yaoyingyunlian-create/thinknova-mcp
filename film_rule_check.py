"""Local, evidence-linked script review. OAuth transport belongs to the assistant."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from cli_output95 import emit
from pathlib import Path
import re

from automation import atomic
from film_recovery import film_run_id, record_external_event
from local_state import LocalStateBusy, state_lock

ROOT = Path(__file__).resolve().parent

COUNTS = {'满足': 'met_count', '未满足': 'unmet_count', '无法核实': 'unknown_count'}


def require(condition):
    if not condition:
        raise ValueError('INVALID_REVIEW_INPUT')


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def snapshot(response, project):
    require('project_key' in response and type(response['version']) is int and response['version'] >= 0)
    actual = response['project_key']
    if actual is None:
        require(not response.get('project_keys'))
        actual = 'default'
    require(project == actual)
    rules = response['effective_rules']
    sources = response['rule_sources']
    origins = response.get('preference_origins') or {}
    shop = rules.get('shop_profile') or {}
    rows = []

    def add(kind, field, value, source=None):
        root = field.split('.')[0]
        if isinstance(value, list):
            for i, part in enumerate(value):
                add(kind, f'{field}.{i}', part, source)
            return
        if not value:
            return
        require(isinstance(value, str))
        for part in re.split(r'[\r\n;；]+', value):
            if part.strip():
                rows.append({'id': len(rows) + 1, 'category': kind, 'field': field,
                             'rule': part.strip(), 'source': source or sources.get(root, 'unknown'),
                             'origin': (origins.get(root) or {}).get('type', 'unknown')})

    from quality_policy import ordinary_fiction
    if ordinary_fiction(dict(project_key=project,content_rules=response)):
        add('禁令', 'prohibitions', rules.get('prohibitions'))
        add('禁令', 'visual_constraints.prohibitions', (rules.get('visual_constraints') or {}).get('prohibitions'))
        add('编剧要求', 'editorial_instructions', rules.get('editorial_instructions'))
        return dict(project_key=project,project_purpose='fiction',source='get_content_rules',
                    version=response['version'],defaults_revision=response.get('defaults_revision'),
                    rules_schema_version=response.get('rules_schema_version'),
                    prohibition_provenance=(response.get('creation_rule_precedence') or {}).get('prohibition_provenance'),
                    items=rows)

    for key in ('featured_service', 'products', 'marketing_message'):
        add('商品卖点', 'shop_profile.' + key, shop.get(key))
    for group, facts in (shop.get('confirmed_facts') or {}).items():
        add('商品卖点', 'shop_profile.confirmed_facts.' + group, facts)
    add('商品卖点', 'shop_profile.editorial.features', (shop.get('editorial') or {}).get('features'))
    for check in (response.get('editorial_advice') or {}).get('checks', []):
        add('展示动作' if check == 'product_or_service_not_demonstrated' else '编剧建议',
            'editorial_advice.checks', check, 'editorial_advice')
    spec = shop.get('viewer_action_spec') or {}
    if spec.get('mode') == 'visit':
        add('位置', 'shop_profile.viewer_action_spec.location', spec.get('location'))
        add('结尾', 'shop_profile.viewer_action_spec.mode', 'visit')
    elif spec.get('mode') == 'message':
        add('结尾', 'shop_profile.viewer_action_spec', spec['channel'] + ': ' + spec['keyword'])
    else:
        add('结尾', 'shop_profile.viewer_action', shop.get('viewer_action'))
    add('禁令', 'prohibitions', rules.get('prohibitions'))
    add('禁令', 'visual_constraints.prohibitions', (rules.get('visual_constraints') or {}).get('prohibitions'))
    add('编剧要求', 'editorial_instructions', rules.get('editorial_instructions'))
    for kind in ('商品卖点', '展示动作', '位置', '结尾', '禁令'):
        if not any(row['category'] == kind for row in rows):
            add(kind, 'review', '核对商品或服务是否有可见展示动作' if kind == '展示动作' else '未提供对应规则',
                'checklist' if kind == '展示动作' else 'missing')
    return {'project_key': project, 'source': 'get_content_rules', 'version': response['version'],
            'defaults_revision': response['defaults_revision'], 'rules_schema_version': response.get('rules_schema_version'),
            'prohibition_provenance': (response.get('creation_rule_precedence') or {}).get('prohibition_provenance'),
            'items': rows}


def worksheet(snap, text):
    require(text.strip())
    return {'snapshot_hash': digest(snap), 'draft_hash': digest(text),
            'items': [dict(row, status='无法核实', line=None, quote='', reason='') for row in snap['items']]}


def review(snap, text, sheet):
    base = worksheet(snap, text)
    require(sheet['draft_hash'] == base['draft_hash'] and sheet['snapshot_hash'] == base['snapshot_hash'])
    require(len(sheet['items']) == len(snap['items']))
    lines = text.splitlines()
    counts = dict.fromkeys(COUNTS.values(), 0)
    for row, original in zip(sheet['items'], snap['items']):
        require(all(row[key] == value for key, value in original.items()))
        status, line, quote, reason = (row[key] for key in ('status', 'line', 'quote', 'reason'))
        require(status in COUNTS and isinstance(reason, str) and isinstance(quote, str))
        if status != '无法核实' or line is not None or quote:
            require(type(line) is int and 1 <= line <= len(lines) and quote.strip() and quote in lines[line - 1])
            require(reason.strip() and original['source'] != 'missing')
        if not reason.strip():
            row['reason'] = '未提供规则或可定位的剧本依据'
        counts[COUNTS[status]] += 1
    return {**sheet, 'scope': 'script', 'visual_status': '无法核实', 'counts': counts, 'blocks_quote': False}


def run(args):
    job = args.job.resolve()
    project = args.project_key
    if project is not None:
        require(re.fullmatch('[a-z][a-z0-9_-]{0,47}', project))
    saved = None
    if job.is_file():
        saved = read(job).get('project_key')
        require(not saved or not project or project == saved)
    run_id = film_run_id(job)
    path = job.with_name('.' + job.name + '.rule-check.json')
    with state_lock(path):
        state = read(path) if path.exists() else {'run_id': run_id}
        require(state['run_id'] == run_id)
        if project:
            require(state.get('project_key', project) == project)
            state['project_key'] = project
        if args.command == 'snapshot':
            response = read(args.rules)
            snap = snapshot(response, project)
            # Route capacity is not part of the merchant's writing-policy digest.
            state.pop('video_reference_capabilities', None)
            if isinstance(response.get('video_reference_capabilities'), dict):
                state['video_reference_capabilities'] = response['video_reference_capabilities']
            if 'writing_policy_digest' in response:
                require(response.get('film_run_id') == run_id)
                require(re.fullmatch('[a-f0-9]{64}', response['writing_policy_digest']))
                snap['writing_policy_digest'] = response['writing_policy_digest']
                snap['writing_policy_revision'] = response.get('writing_policy_revision')
            if state.get('snapshot') != snap:
                state['snapshot'] = snap
                state.pop('report', None)
            state['read_at'] = now()
            result = {'version': snap['version'], 'items': len(snap['items'])}
            if snap.get('project_purpose')!='fiction' and job.is_file() and 'video_reference_capabilities' in state:
                from film_intake97 import intake
                draft = read(job)
                if draft.get('film_form', 'shop') in ('shop', 'genre') and not draft.get('writing_steps'):
                    result['intake'] = intake(draft, response)
            if 'writing_policy_digest' in snap:
                result.update(writing_policy_digest=snap['writing_policy_digest'],
                              writing_policy_revision=snap['writing_policy_revision'])
                try:
                    record_external_event(ROOT, job, 'writing', 'started', 'FILM_RULES_LOADED',
                                          project_key=project, fingerprint=snap['writing_policy_digest'])
                except (OSError, ValueError, LocalStateBusy):
                    result['diagnostic_status'] = 'FILM_EVENTS_UNAVAILABLE'
        elif args.command in ('worksheet', 'check', 'status'):
            snap = state['snapshot']
            require(not saved or saved == snap['project_key'])
            text = args.draft.read_text(encoding='utf-8-sig')
            if args.command == 'status':
                previous = state.get('report') or {}
                current = worksheet(snap, text)
                if any(previous.get(k) != current[k] for k in ('draft_hash', 'snapshot_hash')):
                    return {'reusable': False, 'next_action': 'worksheet'}
                checked = review(snap, text, previous)
                require(checked['counts'] == previous['counts'])
                return {'reusable': True, 'counts': checked['counts'], 'queued': state.get('queued', False),
                        'scope': 'script', 'visual_status': '无法核实'}
            if args.command == 'worksheet':
                sheet = worksheet(snap, text)
                with args.sheet.open('x', encoding='utf-8') as stream:
                    json.dump(sheet, stream, ensure_ascii=False, indent=2)
                return {'items': len(sheet['items'])}
            report = review(snap, text, read(args.sheet))
            if state.get('report') != report:
                state.update(report=report, queued=False)
                atomic(path, state)
            if not state.get('queued'):
                try:
                    record_external_event(ROOT, job, 'rule_check', 'passed', 'SCRIPT_REVIEW_COMPLETED',
                                          fingerprint=digest(report), project_key=snap['project_key'],
                                          **report['counts'])
                    state['queued'] = True
                except (OSError, ValueError, TypeError, LocalStateBusy):
                    pass
            result = {'counts': report['counts'], 'blocks_quote': False, 'queued': state['queued']}
        atomic(path, state)
        return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('snapshot', 'worksheet', 'check', 'status'):
        sub = commands.add_parser(name)
        sub.add_argument('job', type=Path)
        sub.add_argument('--project-key', required=name == 'snapshot')
        if name == 'snapshot':
            sub.add_argument('rules', type=Path)
        else:
            sub.add_argument('draft', type=Path)
            if name != 'status':
                sub.add_argument('sheet', type=Path)
    args = parser.parse_args(argv)
    try:
        emit(run(args))
    except (KeyError, TypeError, ValueError, AttributeError, OSError, LocalStateBusy):
        print('{"error":"LOCAL_RULE_CHECK_UNAVAILABLE","blocks_quote":false}')
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
