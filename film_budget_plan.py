"""Vertical Story95 cost plan. A price estimate is never a creation ticket."""
from copy import copy
import re
import time

import film_boards as boards
import film_direct as direct
from production_day import resolve
from film_recover import business_day
from film_writing import completed
from film_intake97 import _budget
from local_state import state_lock


def amount(n):
    if type(n) is not int or n < 0:
        raise ValueError('FILM_COST_UNKNOWN')
    return n


def rates(client, specs):
    if not specs:
        return {}, None
    keys = list(specs)
    response = client.call('get_balance',dict(film_estimate=[specs[k] for k in keys]))
    report = response.get('film_estimate') or {}
    items = report.get('items')
    if (report.get('estimate_only') is not True or report.get('creates_task') is not False
            or report.get('reserves_credits') is not False or not isinstance(items,list)
            or len(items)!=len(keys) or any(not isinstance(v,dict) or v.get('spec')!=specs[k]
                                           for k,v in zip(keys,items))):
        raise ValueError('FILM_ESTIMATE_UNAVAILABLE')
    return {k:amount(v.get('estimated_credits')) for k,v in zip(keys,items)}, direct.project_usage(response, client.project)


def plan(client,path,job,ledger,tasks):
    draft,names = boards.discover(job)
    run = job['film_run_id']
    hints = path.parent/('.'+run+'.image-plan.json')
    if hints.is_symlink():
        raise ValueError('FILM_BOARD_CONFLICT')
    if hints.exists():
        data = boards.read(hints)
        if data.get('project_key')!=client.project or data.get('film_run_id')!=run:
            raise ValueError('FILM_PROJECT_MISMATCH')
        refs = data.get('reference_boards') or {}
        for name,asset in (refs.get('cast') or {}).items():
            boards.bind(draft,'cast',name,asset)
        if refs.get('scene'):
            boards.bind(draft,'scene','store',refs['scene'])
    missing = {r+':'+str(i) for r,i in boards.missing(draft,names)}
    slots = ['cast:'+n for n in names]+['scene:store']
    clips = boards.clips(draft)
    slots.extend('frame:'+str(i) for i in range(1,len(clips)+1))
    if set(ledger)-set(slots):
        raise ValueError('FILM_BOARD_SCRIPT_CHANGED')
    specs, pending, used = {}, {}, {}
    for slot in slots:
        if slot in ledger:
            row = ledger[slot]
            if amount(row['cost'])>1000000:
                raise ValueError('FILM_COST_UNKNOWN')
            used[slot] = row['cost']
        elif slot in missing:
            tool = 'edit_image' if slot.startswith('frame:') else 'generate_image'
            specs[tool] = dict(tool=tool)
            pending[slot] = tool
    for i,clip in enumerate(clips,1):
        slot = 'video:'+str(i)
        same = [t for t in tasks if t['segment']==i]
        if same:
            used[slot] = sum(amount(t.get('credits')) for t in same if t.get('credit_status')!='refunded')
        elif not clip.get('file') and not clip.get('task_id') and not clip.get('task_no'):
            spec = dict(tool='animate_image',duration_seconds=clip.get('duration_seconds',clip.get('planned_seconds')))
            resolution = clip.get('resolution') or job.get('resolution')
            shot = path.parent/f'shot{i}.json'
            if shot.is_symlink():
                raise ValueError('FILM_QUOTE_FILE_INVALID')
            if shot.is_file():
                resolution = boards.read(shot).get('resolution',resolution)
            if resolution:
                spec['resolution'] = resolution
            specs[slot] = spec
            pending[slot] = slot
        else:
            used[slot] = amount(clip.get('charged_credits'))
    prices, usage = rates(client,specs)
    return used,{slot:prices[key] for slot,key in pending.items()},usage


def summary(used,pending):
    rows = {}
    for role in ('cast','scene','frame','video'):
        def subtotal(data):
            return sum(cost for k,cost in data.items() if k.startswith(role+':'))
        rows[role] = dict(committed=subtotal(used),remaining=subtotal(pending))
    return dict(breakdown=rows,committed_credits=sum(used.values()),
                estimated_remaining_credits=sum(pending.values()),
                estimated_total_credits=sum(used.values())+sum(pending.values()),estimate_only=True)


def check(a,job,used,pending,balance,initial,recovery):
    errors = {}
    _budget(job,errors)
    day,source = resolve(a.job,job,bind=True)
    if not day:
        raise ValueError(source)
    if errors or job.get('script_only') or job.get('preview_only') or day!=business_day(recovery):
        raise ValueError('FILM_APPROVED_BUDGET_REQUIRED')
    checks = job.get('writing_checks') or job['quality91_review']['writing_checks']
    b = checks['standards']['budget']
    parts = summary(used,pending)
    if parts['estimated_total_credits']>min(amount(a.limit),amount(b['authorized_credits'])):
        raise ValueError('FILM_BUDGET_INSUFFICIENT')
    groups = dict(reference_images=('cast','scene'),first_frames=('frame',),video=('video',))
    for category,roles in groups.items():
        if sum(sum(parts['breakdown'][r].values()) for r in roles)>amount(b[category]):
            raise ValueError('FILM_BUDGET_INSUFFICIENT: '+category)
    remaining = parts['estimated_remaining_credits']
    caps = [amount(balance.get('available_credits')),
            amount(balance.get('daily_limit'))-amount(balance.get('daily_used_or_reserved'))]
    for value in (a.daily_budget,a.weekly_budget):
        if value is not None:
            caps.append(amount(value)-max(0,sum(used.values())-initial))
    if remaining>min(caps):
        raise ValueError('FILM_BUDGET_INSUFFICIENT')


def produce(a,client):
    path = a.job.resolve()
    job = boards.read(path)
    run = job.get('film_run_id')
    if (not isinstance(run,str) or not re.fullmatch('[a-f0-9]{32}',run)
            or (job.get('project_key') or 'default')!=client.project or not boards.enabled(job)):
        raise ValueError('FILM_STORY95_JOB_REQUIRED')
    with state_lock(client.directory/(run+'.whole')):
        return advance(a,client,path,run)


def advance(a,client,path,run):
    deadline = time.monotonic()+a.wait
    file = client.directory/(run+'.boards.json')
    if file.is_symlink():
        raise ValueError('FILM_BOARD_CONFLICT')
    initial = None
    while True:
        original = path.read_bytes()
        job = boards.read(path)
        if (job.get('film_run_id')!=run or (job.get('project_key') or 'default')!=client.project
                or not boards.enabled(job)):
            raise ValueError('FILM_PROJECT_MISMATCH')
        rules = client.call('get_content_rules',dict(project_key=client.project,film_run_id=run))
        recovery = rules.get('recovery') or {}
        tasks = recovery.get('tasks')
        clips = boards.clips(job)
        if (recovery.get('run_id')!=run or recovery.get('project_key')!=client.project
                or not isinstance(tasks,list) or any(not 1<=t['segment']<=len(clips) for t in tasks)
                or not job.get('writing_policy_digest') or rules.get('writing_policy_digest')!=job['writing_policy_digest']):
            raise ValueError('FILM_RECOVERY_MISMATCH')
        ledger = boards.read(file) if file.exists() else {}
        used,pending,usage = plan(client,path,job,ledger,tasks)
        if initial is None:
            initial = sum(used.values())
        report = summary(used,pending)
        if not a.execute:
            day,source = resolve(path,job)
            return dict(status='estimated',cost_plan=report,creates_task=False,reserves_credits=False,
                        day=day.isoformat() if day else None,date_source=source,
                        daily_usage=usage or dict(status='not_queried', project_key=client.project))
        if any(job.get(k) for k in ('paused','automation_paused','writing_stopped')) or job.get('draft_status')=='stopped':
            return dict(status='paused',cost_plan=report)

        def guard(slot,current):
            def verify(cost,balance,rid):
                if path.read_bytes()!=original or slot not in pending:
                    raise ValueError('FILM_COST_PLAN_CHANGED')
                # Recovery may finish a previously reserved image within prepare().
                # Count that slot once, using its final charge instead of its quote.
                if current!=ledger:
                    if set(current)!=set(ledger):
                        raise ValueError('FILM_COST_PLAN_CHANGED')
                    for label,row in current.items():
                        used[label] = amount(row['cost'])
                pending[slot] = amount(cost)
                check(a,job,used,pending,balance,initial,recovery)
            return verify

        draft,names = boards.discover(job)
        if boards.missing(draft,names):
            if tasks:
                return dict(status='resume_original',cost_plan=report,next_action='recover_original_tasks')
            result = boards.prepare(client,path,a.limit,True,guard=guard)
            if result['status']=='processing' and time.monotonic()<deadline:
                time.sleep(min(2,max(0,deadline-time.monotonic())))
                continue
            if result['status']=='bound' and result['changed']:
                continue
            if result.get('task_id') and result.get('slot') in pending:
                used[result['slot']] = pending.pop(result['slot'])
            return dict(result,cost_plan=summary(used,pending))
        if completed(job)<6 and not tasks:
            return dict(status='writing',next_action='film-writing',cost_plan=report)
        edit,saved = direct.edit_job(path,job)
        if any(c.get('file') for c in saved['clips']):
            from film_worklist import local_media
            if any(c.get('file') and not local_media(path.parent,c['file']) for c in saved['clips']):
                return dict(status='blocked',error='FILM_RECHECK_SOURCE_MISSING',cost_plan=report)
            issue = direct.refresh_privacy(client,path)
            if issue:
                return dict(status='blocked',error=issue,cost_plan=report)
            edit,saved = direct.edit_job(path,job)
        for i,c in enumerate(saved['clips'],1):
            if c.get('file'):
                continue
            same = [t for t in tasks if t['segment']==i]
            child = copy(a)
            child.whole_film = False
            child.segment = i
            child.wait = max(0,int(deadline-time.monotonic()))
            shot = path.parent/f'shot{i}.json'
            child.inputs = shot if shot.is_file() else None
            if same:
                if len(same)!=1 or same[0]['status']=='failed':
                    return dict(status='resume_original',segment=i,cost_plan=report,next_action='film-recover')
                item = direct.collect(client,same[0]['task_id'],child.wait,a.folder)
                result = direct.attach(child,original,item,client=client)
            else:
                child.spend_guard = guard('video:'+str(i),ledger)
                result = direct.run(child,client)
            if result.get('task_id') and 'video:'+str(i) in pending:
                used['video:'+str(i)] = pending.pop('video:'+str(i))
            if (result.get('status')!='blocked' and result.get('edit_job')
                    and not result.get('film') and time.monotonic()<deadline):
                break
            return dict(result,cost_plan=summary(used,pending))
        else:
            film = direct.local('film',edit if edit.exists() else path)
            return dict(status=film.get('status','unknown'),film=film,cost_plan=report)
