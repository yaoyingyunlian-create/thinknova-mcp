"""3.1.96 local evidence binding. Judgments belong to independent readers, not this module."""
from creative_review import _meaning, normalize, story_gate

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


def allocate_references(job, rules):
    """Return a new draft. Never re-plan even one segment of a quoted film."""
    from copy import deepcopy
    from draft_recovery97 import committed
    clips = job.get('segments', job.get('clips'))
    if not isinstance(clips, list) or not clips or not all(isinstance(c, dict) for c in clips):
        raise ValueError('STORY95_REFERENCE_REQUIRED: segments')
    if committed(job):
        raise ValueError('FILM_SNAPSHOT_RECOVERY_ONLY: 已报价或已生成，请按原回执续做')
    draft = deepcopy(job)
    refs = _obj(draft.get('story95_references'))
    caps = _obj(_obj(rules).get('video_reference_capabilities'))
    refs['video_reference_capabilities'] = deepcopy(caps)
    refs.pop('limit', None)
    _continuity(draft, allocate=True)
    return draft


def _capacity(caps):
    count = caps.get('supported_reference_count')
    expanded = caps.get('expanded_board_supported')
    combos = caps.get('reference_role_combinations')
    minimum = caps.get('minimum_reference_count', 1)
    if (caps.get('status', 'configured') != 'configured'
            or type(minimum) is not int or not 1 <= minimum <= 9
            or type(count) is not int or count < minimum or type(expanded) is not bool
            or not isinstance(combos, list)
            or any(not isinstance(c, list) or not c or c[0] != 'first_frame'
                   or not all(isinstance(r, str) for r in c) for c in combos)):
        raise ValueError('STORY95_REFERENCE_LIMIT: 请读取 get_content_rules.video_reference_capabilities')
    return min(count, 9 if expanded else 3)


def _check_scope_and_coverage(clip, index, cast, scene, names):
    error = f'STORY95_CONTINUITY_REQUIRED: 第{index}段 / Segment {index}: '
    scope = clip.get('scene_scope', 'store')
    if scope not in ('store', 'offsite') or scope == 'offsite' and not _valid(clip.get('location')):
        raise ValueError(error + 'scene_scope 店内填 store，外景填 offsite 并注明地点 location。'
                         'Use store for in-store or offsite with a specific location.')
    coverage = clip.get('first_frame_coverage', {})
    if not isinstance(coverage, dict):
        raise ValueError(error + 'first_frame_coverage 必须是对象 / must be an object')
    observed = coverage.get('cast', {})
    if not isinstance(observed, dict) or any(
            name not in names or cast.get(name) != asset for name, asset in observed.items()):
        raise ValueError(error + 'first_frame_coverage.cast 必须是本段出镜名字到对应资产号的映射，不是列表。'
                         'Map visible names to matching asset IDs, not a list: {"小林":"asset_lin"}')
    ids, roles = clip.get('reference_asset_ids'), clip.get('reference_roles')
    if isinstance(ids, list) and isinstance(roles, list) and any(
            asset == scene and role != 'scene' for asset, role in zip(ids, roles)):
        raise ValueError(error + '门店场景只能用 scene，不能用 subject。Use scene, not subject, for the store.')


def _segment_refs(clip, index, refs, names, limit, baseline):
    from store_film import ASSET
    cast, scene = refs['cast'], refs['scene']
    caps = refs['video_reference_capabilities']
    error = f'STORY95_CONTINUITY_REQUIRED: 第{index}段 '
    ids, roles = clip.get('reference_asset_ids', []), clip.get('reference_roles')
    if not isinstance(ids, list) or any(not isinstance(v, str) or not ASSET.fullmatch(v) for v in ids):
        raise ValueError(error + 'reference_asset_ids')
    first = clip.get('first_frame_asset_id')
    if first is None and ids and isinstance(roles, list) and roles[:1] == ['first_frame']:
        first = ids[0]
    if (not isinstance(first, str) or not ASSET.fullmatch(first) or first in cast.values()
            or first == scene or ids and ids[0] != first or len(set(ids)) != len(ids)):
        raise ValueError(error + 'first_frame_asset_id')
    coverage = clip.get('first_frame_coverage', {})
    covered = set()
    # Only explicit, frame-bound observations can replace an independent identity/scene.
    if coverage.get('first_frame_asset_id') == first and _valid(coverage.get('evidence')):
        covered.update(coverage.get('cast', {}).values())
        if coverage.get('scene') == scene:
            covered.add(scene)

    people = {cast[n]: _obj(refs.get('cast_roles')).get(n, 'cast') for n in names}
    products, props = [], []
    if roles is not None and (not isinstance(roles, list) or len(roles) != len(ids)
                              or not roles or roles[0] != 'first_frame'):
        raise ValueError(error + 'reference_roles')
    for j, asset in enumerate(ids[1:], 1):
        role = roles[j] if roles else None
        if asset in people:
            if role is not None:
                people[asset] = role
        elif asset == scene and role in (None, 'scene'):
            continue
        elif role == 'prop':
            props.append(asset)
        elif role == 'product' or (roles is None and asset in (
                clip.get('product_photo_asset_id'), clip.get('product_sheet_asset_id'),
                _obj(clip.get('reference_boards')).get('product'))):
            products.append(asset)
        else:
            raise ValueError(error + '参考图与出镜角色或场景不符')
    for asset, role in people.items():
        if role not in ('cast', 'customer', 'staff', 'subject') or baseline.setdefault(asset, role) != role:
            raise ValueError(error + '参考角色变化')
    for asset in (clip.get('product_photo_asset_id'), clip.get('product_sheet_asset_id'),
                  _obj(clip.get('reference_boards')).get('product')):
        if asset is not None and asset not in products:
            products.append(asset)
    if (clip.get('customer_product') or clip.get('product_required')) and not products:
        raise ValueError(error + '缺少必要商品图')
    if any(not isinstance(v, str) or not ASSET.fullmatch(v) or v in cast.values()
           or v in (scene, first) for v in products + props) or set(products).intersection(props):
        raise ValueError(error + '商品或道具图无效')

    ordered = [(first, 'first_frame'), *people.items(), *((v, 'product') for v in products),
               (scene, 'scene'), *((v, 'prop') for v in props)]
    scope = clip.get('scene_scope', 'store')
    if scope == 'offsite':
        ordered = [(v, role) for v, role in ordered if role != 'scene']
    required = {v for v, _ in ordered} - covered
    for v in (clip.get('character_sheet_asset_id'), clip.get('same_scene_reference_asset_id')):
        if v is not None:
            if not isinstance(v, str):
                raise ValueError(error + '必要参考图无效')
            required.add(v)
    if not required.issubset(v for v, _ in ordered):
        raise ValueError(error + '必要参考图未绑定')
    if len(required) > limit:
        raise ValueError(f'STORY95_REFERENCE_LIMIT: 第{index}段必需{len(required)}图，上限{limit}，请补首帧覆盖证据或调整分镜')
    optional = [v for v, _ in ordered if v not in required]
    minimum = max(len(required), caps.get('minimum_reference_count', 1))
    for size in range(min(len(ordered), limit), minimum - 1, -1):
        keep = required.union(optional[:size - len(required)])
        selected = [(v, role) for v, role in ordered if v in keep]
        result = [v for v, _ in selected]
        labels = [role for _, role in selected]
        allowed = caps.get('expanded_supplement_roles', labels[1:])
        if caps['expanded_board_supported'] and isinstance(allowed, list) and all(r in allowed for r in labels[1:]):
            return result, labels
        for combo in caps['reference_role_combinations']:
            if sorted(combo) == sorted(labels):
                return [v for v, role in sorted(selected, key=lambda item: combo.index(item[1]))], combo
        # Legacy one/two-image inputs are positional. Never lose a role-only product/prop.
        if size <= 2 and not props and (not products or clip.get('product_photo_asset_id')
                or clip.get('product_sheet_asset_id') or _obj(clip.get('reference_boards')).get('product')):
            return result, None
    raise ValueError(error + '模型不支持该 reference_roles 组合，不能用 subject 代替 scene。'
                     'Unsupported role combination; do not substitute subject for scene.')


def continuity(job):
    _continuity(job, allocate=False)


def _continuity(job, *, allocate):
    from store_film import ASSET
    refs = _obj(job.get('story95_references'))
    cast, scene, limit = _obj(refs.get('cast')), refs.get('scene'), refs.get('limit')
    assets = [*cast.values(), scene]
    if (not cast or any(not _valid(k) or k != k.strip() for k in cast)
            or any(not isinstance(v, str) or not ASSET.fullmatch(v) for v in assets)
            or len(set(assets)) != len(assets) or job.get('continuity_asset_id') not in assets):
        raise ValueError('STORY95_REFERENCE_REQUIRED: 每个角色独立形象、门店独立场景，固定连续性资产')
    planned = 'video_reference_capabilities' in refs
    if planned:
        limit = _capacity(_obj(refs['video_reference_capabilities']))
    elif type(limit) is not int or limit < 2:
        raise ValueError('STORY95_REFERENCE_LIMIT: 核对每段首帧、出场角色及场景的参考图上限')
    baseline = {}
    for i, clip in enumerate(job.get('segments', job.get('clips')), 1):
        ids, roles = clip.get('reference_asset_ids'), clip.get('reference_roles')
        dialogue = clip.get('dialogue', [])
        if not isinstance(dialogue, list) or any(not isinstance(_obj(line).get('speaker'), str) for line in dialogue):
            raise ValueError(f'STORY95_CONTINUITY_REQUIRED: 第{i}段 dialogue')
        speaking = list(dict.fromkeys(line['speaker'].strip() for line in dialogue))
        speakers = set(speaking)
        appearing = clip.get('appearing_cast')
        if appearing is not None and (not isinstance(appearing, list)
                or any(not isinstance(name, str) or name not in cast for name in appearing)
                or not speakers.issubset(appearing)):
            raise ValueError(f'STORY95_CONTINUITY_REQUIRED: 第{i}段出场角色不一致')
        names = speaking + [n for n in (appearing or []) if n not in speakers]
        _check_scope_and_coverage(clip, i, cast, scene, names)
        if planned:
            if (not speakers.issubset(cast)
                    or clip.get('continuity_asset_id', job['continuity_asset_id']) != job['continuity_asset_id']):
                raise ValueError(f'STORY95_CONTINUITY_REQUIRED: 第{i}段角色或连续性资产不符')
            expected, labels = _segment_refs(clip, i, refs, names, limit, baseline)
            if allocate:
                clip.update(first_frame_asset_id=expected[0], reference_asset_ids=expected)
                if labels is None:
                    clip.pop('reference_roles', None)
                else:
                    clip['reference_roles'] = labels
            elif ids != expected or roles != labels:
                raise ValueError(f'STORY95_CONTINUITY_REQUIRED: 第{i}段参考分配已变化')
            continue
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
    try:
        continuity(job)
    except ValueError as exc:
        missing.append(str(exc))
    try:
        _compare(job, report)
    except ValueError as exc:
        missing.append(str(exc))


def summary(job):
    """Only called after quote_fields has validated the bound independent report."""
    from quality91 import sha256
    report = job['quality91_review']
    count, minimum = _compare(job, report)
    continuity(job)
    info = _obj(report.get('story95'))
    story = _obj(job.get('writing_story'))
    checks = _obj(report.get('checks'))
    mechanisms = info.get('mechanisms')
    changes = story.get('escalations')
    reversals = sum(_valid(v) for v in mechanisms) if isinstance(mechanisms, list) else 0
    escalations = sum(_valid(v) for v in changes) if isinstance(changes, list) else 0
    return dict(revision='96', status='pass', reversals=reversals, escalations=escalations, history_count=count,
                example_count=len(EXAMPLES), minimum_differences=minimum, continuity=True,
                evidence_sha256=sha256([report['draft_sha256'], info, report['story95_history'],
                                        {k: checks[k] for k in SEMANTICS if k in checks}]))
