"""Read-only new-store checklist. Never a quote, payment or publication gate."""
from privacy91 import normalize
from quality90 import FACT_GROUPS, filled
from story_plan import effective_line


_COSTS = dict(video='视频 / video', reference_images='参考图 / reference images',
              first_frames='首帧 / first frames', retries='重试 / retries')
_PREFIX = 'writing_checks.standards.budget.'


def _obj(value):
    return value if isinstance(value, dict) else {}


def _budget(job, missing):
    report = _obj(job.get('quality91_review'))
    checks = _obj(job.get('writing_checks', report.get('writing_checks')))
    budget = _obj(_obj(checks.get('standards')).get('budget'))
    total = 0
    for key, label in _COSTS.items():
        cost = budget.get(key)
        if type(cost) is not int or cost < (1 if key == 'video' else 0):
            missing[_PREFIX + key] = label + '（积分 / credits）'
        else:
            total += cost
    limit = budget.get('authorized_credits')
    if type(limit) is not int or limit < 1 or total > limit:
        missing[_PREFIX + 'authorized_credits'] = '本人授权总预算 / owner-approved credit limit'
    if total > 300:
        missing[_PREFIX[:-1]] = '调低分项合计至 300 以内 / reduce total to at most 300'
    if not filled(budget.get('authorization_source')):
        missing[_PREFIX + 'authorization_source'] = '预算授权出处 / budget approval source'
    if not filled(budget.get('reason')):
        missing[_PREFIX + 'reason'] = '估算依据 / cost basis'
    decision = job.get('image_first_authorized')
    if type(decision) is not bool:
        missing['image_first_authorized'] = '是否允许先出图 / allow image generation first?'
    elif decision is False and any(type(budget.get(k)) is int and budget[k] > 0
                                   for k in ('reference_images', 'first_frames')):
        missing['image_first_authorized'] = '未授权先出图，请调整方案 / no image-first consent; revise plan'
    return None if any(_PREFIX + key in missing for key in _COSTS) else total


def intake(job: dict, rules: dict) -> dict:
    missing = {}
    preview = job.get('script_only') is True or job.get('preview_only') is True
    if (('project_key' in rules and (rules['project_key'] or 'default') != (job.get('project_key') or 'default'))
            or (not rules.get('project_key') and rules.get('project_keys'))):
        missing['project_key'] = '核对本项目规则 / check project scope'
        rules = {}
    effective = _obj(rules.get('effective_rules', rules))
    shop = {**_obj(effective.get('shop_profile')), **_obj(job.get('shop_profile'))}
    names = set()
    for key, label in [('name', '店名 / store name'), ('featured_service', '主推 / featured service')]:
        if filled(shop.get(key)) and effective_line(shop[key]):
            names.add(effective_line(shop[key]))
        else:
            missing['shop_profile.' + key] = label
    facts = _obj(shop.get('confirmed_facts'))
    if not any(filled(value) and effective_line(value) not in names | {''}
               for key in FACT_GROUPS if isinstance(facts.get(key), list) for value in facts[key]):
        missing['shop_profile.confirmed_facts'] = '已确认可公开事实 / confirmed public facts'
    spec = _obj(shop.get('viewer_action_spec'))
    visit = spec.get('mode') == 'visit' and filled(spec.get('location'))
    message = (spec.get('mode') == 'message' and spec.get('channel') in ('dm', 'pm', 'whatsapp')
               and filled(spec.get('keyword')))
    if not (filled(shop.get('viewer_action')) or visit or message):
        missing['shop_profile.viewer_action'] = '希望观众做什么 / viewer action'

    refs = job.get('material_refs', [] if preview else None)
    cards = [_obj(row) for row in refs] if isinstance(refs, list) else []
    if not isinstance(refs, list) or any(card.get('authorized') is not True
                                       or not filled(card.get('authorization_source')) for card in cards):
        missing['material_refs'] = '素材使用授权及出处或明确不用 / material rights and source or no use'
    if any(card.get('privacy_checked') is not True for card in cards):
        missing['material_refs.privacy_checked'] = '逐项核对素材隐私 / check each asset for privacy'
    requirements = [source['privacy_requirements'] for source in (job, effective)
                    if source.get('privacy_requirements') is not None]
    if not requirements and job.get('privacy_checked') is not True:
        missing['privacy_requirements'] = '隐私限制或核实无额外限制 / privacy restrictions or confirmed none'
    try:
        restrictions = [normalize(value)['rules'] for value in requirements]
        if len(restrictions) == 2 and any(rule not in restrictions[0] for rule in restrictions[1]):
            missing['privacy_requirements'] = '核对未沿用的项目隐私限制 / reconcile project privacy rules'
    except ValueError:
        missing['privacy_requirements'] = '核实隐私规则 / verify privacy rules'

    total = None if preview else _budget(job, missing)
    prompt = ('请一次补齐 / Please provide: ' + '；'.join(missing.values())) if missing else ''
    return dict(status='needs_input' if missing else 'ready', missing_fields=list(missing),
                prompt=prompt, preview_only=preview, estimated_credits=total,
                charge_authorized=False)
