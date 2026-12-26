"""3.1.96 local evidence binding. Judgments belong to independent readers, not this module."""
from creative_review import _meaning, normalize, story_gate
from writing_refs96 import contradictory

SEMANTICS = {
    'distinct_twist_mechanisms': '两次各推翻什么预期？为什么不是同一机关换人重演？',
    'visible_escalation_ladder': '按镜头解释三级可见后果如何逐级加重，不接受只加音量或复述。',
    'early_store_change': '指出门店或本店服务如何以真实动作解决剧情中的问题，不限出场时间，口播贴牌不算。',
    'service_area_action_time': '核实末句服务与具体行动；片区和时间可省略，若提供须真实。',
    'cast_store_continuity': '逐段核对实际出场者（含无台词角色）和场景参考图，复现角色形象一致，不要求全员出场。',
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


def _blank_comparisons():
    return {axis: dict(same=None, reason='') for axis in AXES}


def _blank_history():
    return dict(source='', original={axis: '' for axis in AXES}, comparisons=_blank_comparisons())


def history_template(path, job):
    """Invoke before story_gate finalizes the run. Do not put this context into blind review."""
    from quality91 import sha256
    gate = story_gate(path, job)
    if 'context' not in gate:
        return gate
    recent = gate['context']['recent']
    context = _context(job, recent)
    template = dict(context_sha256=sha256(context), recent=recent, coverage='unknown', source='',
                    reviewer='', provenance='independent', isolated=False,
                    current={key: '' for key in AXES},
                    history={r['work_id']: _blank_history() for r in recent},
                    examples={key: _blank_comparisons() for key in EXAMPLES})
    return dict(context=context, report_template=template, unverified_work_ids=gate['unverified_work_ids'],
                history_status=gate['history_status'], next_action='independent_comparison')


def _compare(job, report, warnings=None):
    from quality91 import _reason, sha256
    proof = _obj(report.get('story95_history'))
    recent = proof.get('recent')
    if (not isinstance(recent, list) or any(
            not isinstance(r, dict) or not _valid(r.get('work_id')) or r['work_id'] == job['film_run_id']
            or not isinstance(r.get('cells'), dict) for r in recent)):
        raise ValueError('STORY95_HISTORY_REQUIRED: 使用本地实际记录，无历史时使用空列表')
    ctx = _context(job, recent)
    ids = {r['work_id'] for r in recent}
    history = proof.get('history')
    examples = proof.get('examples')
    current = _obj(proof.get('current'))
    if (len(ids) != len(recent) or proof.get('context_sha256') != sha256(ctx)
            or proof.get('coverage') not in ('unknown', 'complete_project', 'recent_five_days', 'latest_five', 'latest_seven')
            or proof.get('coverage') == 'latest_seven' and len(ids) != 7
            or proof.get('coverage') == 'latest_five' and len(ids) != 5
            or (proof.get('coverage') != 'unknown' and not _valid(proof.get('source')))
            or proof.get('isolated') is not True
            or proof.get('provenance') != 'independent' or not _valid(proof.get('reviewer'))
            or not isinstance(history, dict) or set(history) != ids
            or not isinstance(examples, dict) or set(examples) != set(EXAMPLES)
            or not all(_valid(current.get(k)) for k in AXES)):
        raise ValueError('STORY95_HISTORY_UNVERIFIED: 核实历史快照、来源、独立审稿和示例')
    minimum = 3
    compared = 0
    for group, rows in (('history', history), ('examples', examples)):
        for key, row in rows.items():
            row = _obj(row)
            if group == 'history':
                # Keep the bound five-cell snapshot even if the original script is unavailable.
                if proof['coverage'] == 'unknown' and row == _blank_history():
                    if warnings is not None:
                        warnings.append(dict(code='history_source_unverified', work_id=key))
                    continue
                if not _valid(row.get('source')):
                    raise ValueError('STORY95_HISTORY_SOURCE_REQUIRED: ' + key)
                compared += 1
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
            if differences < 2 and warnings is not None:
                warnings.append(dict(group=group, work_id=key, differences=differences))
            minimum = min(minimum, differences)
    return compared, minimum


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
            if (record.get('story_receipt') != job.get('story_receipt') or not job.get('story_receipt')
                    or record.get('context', {}).get('recent') != report['story95_history']['recent']):
                raise ValueError('STORY95_HISTORY_UNVERIFIED: 定稿历史缺证')
        return
    if expected['context']['recent'] != report['story95_history']['recent']:
        raise ValueError('STORY95_HISTORY_CHANGED: 历史快照已变化，请重新对比')


def template():
    return dict(mechanisms=['', ''])


def continuity(job):
    from store_film import ASSET
    refs = _obj(job.get('story95_references'))
    cast, scene, limit = _obj(refs.get('cast')), refs.get('scene'), refs.get('limit')
    assets = [*cast.values(), scene]
    if (not cast or any(not _valid(k) or k != k.strip() for k in cast)
            or any(not isinstance(v, str) or not ASSET.fullmatch(v) for v in assets)
            or len(set(assets)) != len(assets) or job.get('continuity_asset_id') not in assets):
        raise ValueError('STORY95_REFERENCE_REQUIRED: 每个角色独立形象、门店独立场景，固定连续性资产')
    if type(limit) is not int or limit < 2:
        raise ValueError('STORY95_REFERENCE_LIMIT: 核对每段首帧、出场角色及场景的参考图上限')
    baseline = {}
    for i, clip in enumerate(job.get('segments', job.get('clips')), 1):
        ids, roles = clip.get('reference_asset_ids'), clip.get('reference_roles')
        speakers = {line['speaker'].strip() for line in clip['dialogue']}
        appearing = clip.get('appearing_cast')
        if appearing is not None and (not isinstance(appearing, list)
                or any(not isinstance(name, str) or name not in cast for name in appearing)
                or not speakers.issubset(appearing)):
            raise ValueError(f'STORY95_CONTINUITY_REQUIRED: 第{i}段出场角色不一致')
        people = {'cast', 'customer', 'staff', 'subject'}
        if (not isinstance(ids, list) or not isinstance(roles, list) or not ids
                or len(ids) != len(roles) or len(ids) > min(limit, 9)
                or any(not isinstance(v, str) or not ASSET.fullmatch(v) for v in ids)
                or len(set(ids)) != len(ids) or roles[0] != 'first_frame'
                or clip.get('first_frame_asset_id', ids[0]) != ids[0]
                or clip.get('continuity_asset_id', job['continuity_asset_id']) != job['continuity_asset_id']
                or not speakers.issubset(cast)
                or any(role not in ('cast', 'customer', 'staff', 'subject', 'scene', 'prop', 'product')
                       for role in roles[1:])
                or [v for v, role in zip(ids, roles) if role == 'scene'] != [scene]
                or any(v in assets and role not in people | {'scene'} for v, role in zip(ids, roles))):
            raise ValueError(f'STORY95_CONTINUITY_REQUIRED: 第{i}段首帧、角色或店面引用缺失/不一致')
        mapping = {v: role for v, role in zip(ids, roles) if role in people}
        if (not set(mapping).issubset(cast.values()) or not {cast[name] for name in speakers}.issubset(mapping)
                or appearing is not None and set(mapping) != {cast[name] for name in appearing}
                or any(baseline.get(v, role) != role for v, role in mapping.items())):
            raise ValueError(f'STORY95_CONTINUITY_REQUIRED: 第{i}段参考角色变化')
        baseline.update(mapping)


def validate(job, report, missing, failures):
    from quality91 import _reason
    try:
        continuity(job)
    except ValueError as exc:
        missing.append(str(exc))
    try:
        _compare(job, report)
    except ValueError as exc:
        missing.append(str(exc))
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
    clips = job.get('segments', job.get('clips'))
    shots = [shot for clip in clips for shot in clip['storyboard']]
    ladder = [turn['shot'] for turn in job['reversals'][:3]]
    if ladder != sorted(set(ladder)) or len({normalize(shots[n-1]['action']) for n in ladder} - {''}) != 3:
        failures.append('story95.escalations: 需要三级不同的可见动作与后果')
    first, change = info.get('store_shot'), info.get('change_shot')
    if first is None and change is None:
        if not _valid(_obj(job.get('writing_story')).get('product_resolution')):
            failures.append('story95.store_change: 指出门店真实解决问题的动作')
    elif not all(type(n) is int and 1 <= n <= len(shots) for n in (first, change)):
        missing.append('story95.store_shot/change_shot: 按全片镜号定位门店入戏及变化')
    elif (change < first or not _valid(shots[change-1]['action'])
          or not _valid(_obj(job.get('writing_story')).get('product_resolution'))):
        failures.append('story95.store_change: 指出门店真实解决问题的动作')


def summary(job):
    """Only called after quote_fields has validated the bound independent report."""
    from quality91 import sha256
    report = job['quality91_review']
    count, minimum = _compare(job, report)
    return dict(revision='96', status='pass', reversals=2, escalations=3, history_count=count,
                example_count=len(EXAMPLES), minimum_differences=minimum, continuity=True,
                evidence_sha256=sha256([report['draft_sha256'], report['story95'], report['story95_history'],
                                        {k: report['checks'][k] for k in SEMANTICS}]))
