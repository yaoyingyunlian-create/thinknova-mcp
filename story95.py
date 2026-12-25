"""3.1.95 local evidence binding. Judgments belong to independent readers, not this module."""
from creative_review import _meaning, normalize, story_gate
from writing_refs96 import contradictory

SEMANTICS = {
    'distinct_twist_mechanisms': '两次各推翻什么预期？为什么不是同一机关换人重演？',
    'visible_escalation_ladder': '按镜头解释三级可见后果如何逐级加重，不接受只加音量或复述。',
    'early_store_change': '指出门店或本店服务首次真实入戏及随后五秒内改变局面的动作，不算口播贴牌。',
    'service_area_action_time': '核实末句服务、真实片区、具体行动和时间，店名不代替片区。',
    'cast_store_continuity': '逐段核对人物、无台词角色及店面与参考图；一人一形象，不能用首帧替代。',
}
AXES = ('cause', 'relationship', 'reversal')
# Fictional comparisons from styles96.md; the soup story is also in story96.md.
EXAMPLES = {
    'shoulders': ('反复退回方案导致缩肩', '职员和上司', '上司也缩肩，由职员带去按摩'),
    'rain': ('冷气失修屋里下雨', '楼上楼下邻居', '洗完放晴，楼上也开始下雨'),
    'soup': ('家人喝汤不回家', '夫妻和家人', '不断续汤，催人者也留下'),
    'boarding': ('出差时家中监控中断', '主人和同事', '担心拆家却忘了自己已送狗寄养'),
    'cake': ('被要求清空桌面', '主管和新人', '以为被辞退，原来电脑和电话都是蛋糕'),
    'helmet': ('戴头盔吃饭不肯脱', '夫妻', '肩抬不起并非生气，丈夫招认后反而真生气'),
}


def enabled(job):
    from quality91 import writing96
    return writing96(job) and job.get('story95_revision') == '95'


def _obj(value):
    return value if isinstance(value, dict) else {}


def _valid(text):
    return _meaning(text) and normalize(text) not in ('待核', '待补', '待确认', 'na', 'tbd', 'unverified')


def _context(job, recent):
    from quality91 import draft_sha256
    return dict(project_key=job.get('project_key') or '__workspace_default__',
                work_id=job['film_run_id'], draft_sha256=draft_sha256(job), recent=recent,
                examples={key: dict(zip(AXES, values)) for key, values in EXAMPLES.items()})


def history_template(path, job):
    """Invoke before story_gate finalizes the run. Do not put this context into blind review."""
    from quality91 import sha256
    gate = story_gate(path, job)
    if 'context' not in gate:
        return gate
    recent = gate['context']['recent']
    context = _context(job, recent)
    def row():
        return {key: dict(same=None, reason='') for key in AXES}
    template = dict(context_sha256=sha256(context), recent=recent, coverage='unknown', source='',
                    reviewer='', provenance='independent', isolated=False,
                    current={key: '' for key in AXES},
                    history={r['work_id']: dict(source='', original={key: '' for key in AXES},
                                                comparisons=row()) for r in recent},
                    examples={key: row() for key in EXAMPLES})
    return dict(context=context, report_template=template, unverified_work_ids=gate['unverified_work_ids'],
                next_action='supplement_history_before_quote' if gate['unverified_work_ids'] else 'independent_comparison')


def _compare(job, report):
    from quality91 import _reason, sha256
    proof = _obj(report.get('story95_history'))
    recent = proof.get('recent')
    if (not isinstance(recent, list) or len(recent) > 7 or any(
            not isinstance(r, dict) or not _valid(r.get('work_id')) or r['work_id'] == job['film_run_id']
            or not isinstance(r.get('cells'), dict) for r in recent)):
        raise ValueError('STORY95_HISTORY_REQUIRED: 补齐本项目最近七条，未知仅预览')
    ctx = _context(job, recent)
    ids = {r['work_id'] for r in recent}
    history = proof.get('history')
    examples = proof.get('examples')
    current = _obj(proof.get('current'))
    if (len(ids) != len(recent) or proof.get('context_sha256') != sha256(ctx)
            or proof.get('coverage') != ('latest_seven' if len(ids) == 7 else 'complete_project')
            or not _valid(proof.get('source')) or proof.get('isolated') is not True
            or proof.get('provenance') != 'independent' or not _valid(proof.get('reviewer'))
            or not isinstance(history, dict) or set(history) != ids
            or not isinstance(examples, dict) or set(examples) != set(EXAMPLES)
            or not all(_valid(current.get(k)) for k in AXES)):
        raise ValueError('STORY95_HISTORY_UNVERIFIED: 核实全部历史范围、来源、独立审稿和示例；未知仅预览')
    minimum = 3
    for group, rows in (('history', history), ('examples', examples)):
        for key, row in rows.items():
            row = _obj(row)
            if group == 'history':
                if not _valid(row.get('source')):
                    raise ValueError('STORY95_HISTORY_SOURCE_REQUIRED: ' + key)
                original, verdict = _obj(row.get('original')), _obj(row.get('comparisons'))
            else:
                original, verdict = ctx['examples'][key], row
            differences = 0
            for axis in AXES:
                item = _obj(verdict.get(axis))
                if (not _valid(original.get(axis)) or type(item.get('same')) is not bool
                        or not _valid(item.get('reason')) or not _reason(item['reason'], '')):
                    raise ValueError(f'STORY95_COMPARISON_REQUIRED: {group}.{key}.{axis}')
                if not item['same'] and normalize(current[axis]) != normalize(original[axis]):
                    differences += 1
            if differences < 2:
                raise ValueError(f'STORY95_REWRITE_REQUIRED: {group}.{key} 起因、关系、反转至少两项不同')
            minimum = min(minimum, differences)
    return len(ids), minimum


def verify_history(path, job):
    if not enabled(job):
        return
    report = _obj(job.get('quality91_review'))
    _compare(job, report)
    expected = history_template(path, job)
    if 'context' not in expected:
        # Reuse the frozen pre-finalization window, not later works from the project.
        from creative_review import _story_file, _story_state
        from local_state import state_lock
        project = job.get('project_key') or '__workspace_default__'
        file = _story_file(path, project)
        with state_lock(file):
            state = _story_state(file, project)
            record = next((r for r in state['stories'] if r['work_id'] == job['film_run_id']), {})
            known = {r['work_id'] for r in state['stories']}
            unknown = any(r['work_id'] not in known for r in state.get('history', []))
            if (record.get('story_receipt') != job.get('story_receipt') or not job.get('story_receipt')
                    or record.get('context', {}).get('recent') != report['story95_history']['recent']
                    or record.get('history_status') == 'unverified' and (report['story95_history']['recent']
                                                                       or unknown)):
                raise ValueError('STORY95_HISTORY_UNVERIFIED: 定稿历史缺证')
        return
    if (expected['unverified_work_ids'] or
            expected['context']['recent'] != report['story95_history']['recent']):
        raise ValueError('STORY95_HISTORY_CHANGED: 补证后重新对比，当前仅可预览')


def template():
    return dict(mechanisms=['', ''], store_shot=0, change_shot=0, area='', area_source='')


def continuity(job):
    from store_film import ASSET
    refs = _obj(job.get('story95_references'))
    cast, scene, limit = _obj(refs.get('cast')), refs.get('scene'), refs.get('limit')
    assets = [*cast.values(), scene]
    if (not cast or any(not _valid(k) or k != k.strip() for k in cast)
            or any(not isinstance(v, str) or not ASSET.fullmatch(v) for v in assets)
            or len(set(assets)) != len(assets) or job.get('continuity_asset_id') not in assets):
        raise ValueError('STORY95_REFERENCE_REQUIRED: 每个角色独立形象、门店独立场景，固定连续性资产')
    if type(limit) is not int or limit < len(assets)+1 or len(assets)+1 > 9:
        raise ValueError(f'STORY95_REFERENCE_LIMIT: 含首帧需{len(assets)+1}张，核对模型上限{limit}和工具上限9；减少角色或换已授权模型，不得静默丢图')
    for i, clip in enumerate(job.get('segments', job.get('clips')), 1):
        ids, roles = clip.get('reference_asset_ids'), clip.get('reference_roles')
        if (not isinstance(ids, list) or not isinstance(roles, list) or not ids
                or len(ids) != len(roles) or len(ids) > min(limit, 9)
                or any(not isinstance(v, str) or not ASSET.fullmatch(v) for v in ids)
                or len(set(ids)) != len(ids) or roles[0] != 'first_frame'
                or clip.get('first_frame_asset_id', ids[0]) != ids[0]
                or clip.get('continuity_asset_id', job['continuity_asset_id']) != job['continuity_asset_id']
                or any(line['speaker'].strip() not in cast for line in clip['dialogue'])
                or any(role not in ('cast', 'customer', 'staff', 'subject', 'scene', 'prop', 'product')
                       for role in roles[1:])
                or [v for v, role in zip(ids, roles) if role == 'scene'] != [scene]
                or {v for v, role in zip(ids, roles) if role in ('cast','customer','staff','subject')} != set(cast.values())):
            raise ValueError(f'STORY95_CONTINUITY_REQUIRED: 第{i}段首帧、角色或店面引用缺失/不一致')
        mapping = {v: roles[ids.index(v)] for v in assets}
        if i == 1:
            baseline = mapping
        elif mapping != baseline:
            raise ValueError(f'STORY95_CONTINUITY_REQUIRED: 第{i}段参考角色变化')


def validate(job, report, missing, failures):
    from quality91 import _reason
    try:
        continuity(job)
    except ValueError as exc:
        missing.append(str(exc))
    try:
        _compare(job, report)
    except ValueError as exc:
        (failures if str(exc).startswith('STORY95_REWRITE_REQUIRED') else missing).append(str(exc))
    reasons = set()
    for key in SEMANTICS:
        item = _obj(_obj(report.get('checks')).get(key))
        if item.get('status') != 'pass':
            continue
        evidence = item.get('evidence')
        why = ' '.join(evidence) if isinstance(evidence, list) and all(_valid(s) for s in evidence) else ''
        if not _reason(why, '') or contradictory(why) or normalize(why) in reasons:
            missing.append('story95.' + key + ': 独立审稿须逐项说明具体依据')
        reasons.add(normalize(why))
    info = _obj(report.get('story95'))
    mechanisms = info.get('mechanisms')
    if not isinstance(mechanisms, list) or len(mechanisms) != 2 or not all(_valid(m) for m in mechanisms):
        missing.append('story95.mechanisms: 按 two_twists 镜号顺序说明两个反转机关')
    elif normalize(mechanisms[0]) == normalize(mechanisms[1]):
        failures.append('story95.mechanisms: 两次反转不可使用同一机关')
    shots, starts, offset = [], [], 0
    clips = job.get('segments', job.get('clips'))
    for clip in clips:
        for shot in clip['storyboard']:
            shots.append(shot)
            starts.append(offset + shot['start_seconds'])
        offset += clip['duration_seconds']
    ladder = [turn['shot'] for turn in job['reversals'][:3]]
    if ladder != sorted(set(ladder)) or len({normalize(shots[n-1]['action']) for n in ladder} - {''}) != 3:
        failures.append('story95.escalations: 需要三级不同的可见动作与后果')
    first, change = info.get('store_shot'), info.get('change_shot')
    if not all(type(n) is int and 1 <= n <= len(shots) for n in (first, change)):
        missing.append('story95.store_shot/change_shot: 按全片镜号定位门店入戏及变化')
    elif (starts[first-1] > offset / 3 or not 0 < starts[change-1] - starts[first-1] <= 5
          or normalize(shots[first-1]['action']) == normalize(shots[change-1]['action'])):
        failures.append('story95.store_change: 前1/3门店入戏，随后5秒内出现不同动作')
    shop = _obj(job.get('shop_profile'))
    spec = _obj(shop.get('viewer_action_spec'))
    areas = [shop.get('city'), shop.get('location'), spec.get('location') if spec.get('mode') == 'visit' else None]
    area = info.get('area')
    last = [line['text'] for clip in clips for line in clip['dialogue']][-1]
    if (not _valid(area) or area == shop.get('name') or area not in last
            or not any(_valid(place) and area in place for place in areas) or not _valid(info.get('area_source'))):
        missing.append('story95.area: 末句说出有出处的真实片区，不能用店名替代')


def summary(job):
    """Only called after quote_fields has validated the bound independent report."""
    from quality91 import sha256
    report = job['quality91_review']
    count, minimum = _compare(job, report)
    return dict(revision='95', status='pass', reversals=2, escalations=3, history_count=count,
                example_count=len(EXAMPLES), minimum_differences=minimum, continuity=True,
                evidence_sha256=sha256([report['draft_sha256'], report['story95'], report['story95_history'],
                                        {k: report['checks'][k] for k in SEMANTICS}]))
