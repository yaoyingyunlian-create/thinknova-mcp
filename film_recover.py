"""One patrol of existing work. Never publish or create a new run."""
import argparse
from collections import Counter
from datetime import date, datetime
import json
from pathlib import Path
import re
from types import SimpleNamespace

import film_direct as direct
from film_worklist import scan, read, sidecar, local_media
from film_recovery import record_external_event, pending_events
from local_state import state_lock


def work_date(job, relative):
    raw = job.get('plan_date') or job.get('usage_date')
    if not raw:
        dates = set(re.findall(r'(?<!\d)\d{4}-\d\d-\d\d(?!\d)',relative))
        if len(dates) != 1:
            return None
        raw = dates.pop()
    return date.fromisoformat(str(raw))


def parse_day(raw):
    try:
        value = date.fromisoformat(raw)
        return value if value.isoformat()==raw else None
    except (TypeError,ValueError):
        return None


def business_day(snapshot):
    return parse_day(snapshot['business_date']) if 'business_date' in snapshot else date.today()


def in_window(day,snapshot):
    today = business_day(snapshot)
    return bool(day and today and 0 <= (today-day).days < 7
                and (day==today or 'business_date' in snapshot))


def valid_caps(caps):
    return (isinstance(caps,(list,tuple)) and len(caps)==3
            and all(type(c) is int and 0<c<100000000 for c in caps))


def check_usage(caps,cost,balance,rid):
    if type(cost) is not int or cost<0:
        raise RuntimeError('FILM_COST_UNKNOWN')
    for limit,field in zip(caps[1:],('daily_used_or_reserved','weekly_used_or_reserved')):
        # Today's spend is also a lower bound on this week's spend.
        used = balance.get(field,balance.get('daily_used_or_reserved'))
        if type(used) is not int or used<0 or used+cost>limit:
            raise RuntimeError('FILM_BUDGET_INSUFFICIENT')


def decide(rows, number, day, caps, paid_retake, snapshot=None):
    same = [t for t in rows if t['segment'] == number]
    ok = [t for t in same if t['status'] == 'succeeded']
    if len(ok) == 1:
        return 'collect',ok[0]['task_id']
    if any(t['status'] != 'failed' for t in same):
        return 'wait_original',None
    snapshot = snapshot or {}
    if not valid_caps(caps) or not in_window(day,snapshot) or not rows:
        return 'free_only',None
    # Later patrols can include segments completed after the original work day.
    if any(not in_window(parse_day(t.get('date')),snapshot) for t in rows):
        return 'free_only',None
    if any(t['status'] not in ('failed','succeeded') for t in rows):
        return 'wait_original',None
    if not same:
        return 'quote',None
    if len(same) > 1 or same[0]['recovery']:
        return 'limit_reached',None
    t = same[0]
    if (paid_retake is True and t.get('original_exhausted') is True and t.get('has_asset') is False and t['credit_status']=='refunded'
            and t['error_code'] in ('MCP_DELIVERY_CHECK_TIMEOUT','GENERATION_FAILED')):
        return 'quote',t['task_id']
    return 'verify_refund_or_permission',None


def prepare_images(client,path,job,run,allowance,caps):
    from film_writing import completed, ordinary
    from film_boards import prepare, enabled, discover, missing
    if not enabled(job) or not ordinary(job) or completed(job)<4:
        return None
    candidate,names = discover(job)
    if (not missing(candidate,names) and job.get('continuity_asset_id')
            and job.get('story95_references',{}).get('video_reference_capabilities')):
        return None
    if not client.key.exists():
        return 'use_existing_oauth'
    result = prepare(client,path,allowance,bool(allowance),patrol_caps=caps,patrol_run=run)
    return {'bound':'resume_writing','quoted':'prepare_with_image_budget',
            'processing':'resume_image_task'}.get(result['status'],result['status'])


def recover(client,path,item,day,caps,allowance=None,*,approved_run=None):
    job,raw = read(path)
    run = item['run_id']
    if job.get('paused') or job.get('automation_paused'):
        return 'paused'
    if item['status'] == 'unknown':
        return item.get('error') or 'verify_original'
    if item['status'] == 'stopped':
        return 'alternate_draft'
    if job.get('film_run_id',run) != run or (job.get('project_key') or 'default') != client.project:
        return 'identity_unknown'
    if not valid_caps(caps) or approved_run not in (None,run):
        caps = None
    if not caps or type(allowance) is not int or not 0<allowance<=min(caps):
        allowance = None
    if item['status'] == 'writing':
        return item.get('next_action') or prepare_images(client,path,job,run,allowance,caps) or 'resume_writing'
    edit,saved = direct.edit_job(path,job)
    clips = saved['clips']
    delivered = sidecar(edit,'.film-state.json') or {}
    if delivered.get('last_delivery_event_id'):
        return 'check_delivery_receipt'
    if all(c.get('file') and local_media(path.parent,c['file']) for c in clips):
        return film_result(direct.local('film',edit if edit.exists() else path))
    if (path.parent/'sources').is_symlink():
        return 'verify_existing_file'
    if not client.key.exists():
        return 'use_existing_oauth'
    snapshot = client.call('get_content_rules',dict(project_key=client.project,film_run_id=run)).get('recovery') or {}
    rows = snapshot.get('tasks')
    if (snapshot.get('run_id') != run or snapshot.get('project_key') != client.project
            or not isinstance(rows,list) or any(not 1 <= t['segment'] <= len(clips) for t in rows)):
        return 'snapshot_unavailable'
    if not rows:
        if not in_window(day,snapshot) or (day!=business_day(snapshot) and not allowance):
            return 'free_only'
        checkpoint = sidecar(path,'.film-handoff.json') or {}
        cards = path.parent/'reviewed-materials.json'
        if checkpoint.get('stage')=='writing' and not checkpoint.get('reviewed_materials') and cards.is_file() and not cards.is_symlink():
            bound = direct.local('film-resume',path,'--project-key',client.project,'--run-id',run,'--bind-materials',cards)
            if bound.get('status')!='resumed':
                return bound.get('error') or 'verify_materials'
        prepared = prepare_images(client,path,read(path)[0],run,allowance,caps)
        if prepared:
            return prepared
        check = direct.local('film-preflight',path,'--script-only')
        return 'resume_preflight' if check.get('status')=='ready' else check.get('error') or 'revise_once'
    today = business_day(snapshot)
    if (day!=today or any(parse_day(t.get('date'))!=today for t in rows)) and (
            approved_run!=run or job.get('film_run_id')!=run):
        caps = None
    if job.get('script_only') or job.get('preview_only'):
        caps = None
    actions = []
    for n,clip in enumerate(clips,1):
        if clip.get('file'):
            if not local_media(path.parent,clip['file']):
                actions.append(('verify_existing_file',n,None))
            continue
        action,task = decide(rows,n,day,caps,snapshot.get('paid_retake'),snapshot)
        if action != 'collect':
            actions.append((action,n,task))
            continue
        prior = clip.get('task_id') or clip.get('task_no')
        replacement = next((t for t in rows if t['task_id']==task and t['recovery']),None)
        replaces = prior if replacement and any(t['segment']==n and t['task_id']==prior
                        and t['credit_status']=='refunded' for t in rows) else None
        result = direct.collect(client,task,0,path.parent / 'sources')
        if result.get('type') != 'video':
            return 'wait_original'
        args = SimpleNamespace(execute=True,job=path,segment=n,replace_task=replaces)
        attached = direct.attach(args,raw,result)
        if 'film' in attached:
            return film_result(attached['film'])
        if 'edit_job' not in attached:
            return attached['next_action']
    if not actions:
        return 'verify_assembly'
    for action,n,task in actions:
        if action != 'quote':
            return action
    # At most one new request per pass. Server repeats the checks under the billing lock.
    _,n,task = actions[0]
    if item['status'] not in ('ready','producing') or path.read_bytes()!=raw:
        return 'verify_job'
    if (clips[n-1].get('task_id') or clips[n-1].get('task_no')) not in (None,task):
        return 'verify_job'
    from film_budget_plan import amount
    spent = sum(amount(t.get('credits')) for t in rows if t.get('credit_status')!='refunded')
    ledger = client.directory/(run+'.boards.json')
    if ledger.is_symlink():
        return 'verify_job'
    if ledger.exists():
        from film_boards import read as read_ledger
        spent += sum(amount(row.get('cost')) for row in read_ledger(ledger).values())
    remaining = min(caps[0]-spent,*caps[1:])
    if remaining<=0:
        return 'budget_blocked'
    if task:
        original = client.call('get_task',dict(task_id=task))
        if (original.get('task_id')!=task or original.get('status')!='failed' or original.get('assets')
                or original.get('credit_status','refunded')!='refunded'):
            return 'wait_original'
    inputs = path.parent / f'shot{n}.json'
    if inputs.is_symlink():
        return 'verify_existing_file'
    rid = '-'.join(['fr97',task or 'new',*map(str,caps),run,str(n)])
    args = SimpleNamespace(execute=True,job=path,segment=n,task=None,wait=0,folder=path.parent/'sources',
                           limit=remaining,inputs=inputs if inputs.is_file() else None,recovery_id=rid,
                           spend_guard=lambda cost,balance,rid: check_usage(caps,cost,balance,rid),
                           run_id=run,replace_task=task)
    # Never renew the grant or increase its limit in a patrol.
    with state_lock(client.key):
        limit = direct.secure_state.load(client.key)['limit']
    if type(limit) is not int or limit<=0:
        return 'free_only'
    args.limit = min(limit,args.limit)
    result = direct.run(args,client)
    if 'film' in result:
        return film_result(result['film'])
    return result.get('error') or result.get('reason_code') or result.get('status') or 'check_preflight'


def film_result(result):
    return 'delivered' if result.get('delivery_status')=='delivered' else result.get('reason_code') or result.get('status') or 'check_film'


def report(client,path,action):
    code = 'PATROL_' + re.sub('[^A-Z0-9_]','_',action.upper())[:56]
    record_external_event(Path(__file__).resolve().parent,path,'patrol','started',code,
                          fingerprint=datetime.now().strftime('%Y%m%d%H'),project_key=client.project)
    batch = [e for e in pending_events(path,[]) if e['stage']=='patrol' and e.get('project_key')==client.project]
    if batch and not client.key.exists():
        from film_sync import sync
        sync(path)
        ids = {e['event_id'] for e in batch}
        return 'queued' if any(e['event_id'] in ids for e in pending_events(path,[])) else 'confirmed'
    if not batch:
        return 'queued'
    ack = set(client.call('report_film_events',dict(events=batch))['acknowledged'])
    ids = {e['event_id'] for e in batch}
    pending_events(path,ids & ack)
    return 'confirmed' if ids <= ack else 'queued'


def main(argv,host=None):
    parser = argparse.ArgumentParser(prog='film-recover',allow_abbrev=False)
    parser.add_argument('root',type=Path)
    parser.add_argument('--project-key',required=True)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--asset-budget',type=int,help='Approved remaining image allowance for one run / 本片剩余图片额度')
    parser.add_argument('--asset-run-id')
    parser.add_argument('--run-id',help='Scope paid segment recovery to this original run (required across days)')
    for name in ('film','daily','weekly'):
        parser.add_argument('--'+name+'-budget',type=int)
    a = parser.parse_args(argv)
    for run_id in (a.run_id,a.asset_run_id):
        if run_id is not None and not re.fullmatch('[a-f0-9]{32}',run_id):
            parser.error('FILM_RUN_ID_INVALID')
    root = a.root.resolve()
    if root != Path.cwd().resolve():
        raise ValueError('FILM_WORKSPACE_REQUIRED')
    client = direct.Production(a.project_key)
    caps = (a.film_budget,a.daily_budget,a.weekly_budget)
    if not a.execute or not valid_caps(caps):
        caps = None
    work = []
    results = []
    for item in scan(root,a.project_key):
        path = root/item['job']
        run = item.get('run_id')
        if item['status']=='completed' or not run or path.name.endswith('.direct.json'):
            continue
        try:
            day = work_date(read(path)[0],item['job'])
        except (TypeError,ValueError,OSError):
            day = None
        if not day:
            results.append(dict(run_id=run,action='verify_date'))
        elif 0 <= (date.today()-day).days < 7 or run in (a.run_id,a.asset_run_id):
            work.append((day,path,item))
    if work and host is not None and not client.key.exists():
        direct.auto_bind(host,client.bind(0))
    counts = Counter(i['run_id'] for _,_,i in work)
    for day,path,item in sorted(work,key=lambda w:w[0],reverse=True):
        run = item['run_id']
        action = 'retry_original'
        sync = 'queued'
        try:
            with state_lock(client.directory / ('patrol-'+run)):
                journal = sidecar(path,'.film-state.json') or {}
                if (counts[run]!=1 or journal.get('run_id')!=run
                        or journal.get('project_key',client.project)!=client.project):
                    action = 'verify_journal'
                else:
                    try:
                        allowance = None
                        if caps and run==a.asset_run_id and a.asset_budget and 0<a.asset_budget<=min(caps):
                            allowance = a.asset_budget
                        scoped_caps = caps if not a.asset_run_id or a.run_id or run==a.asset_run_id else None
                        action = recover(client,path,item,day,scoped_caps,allowance,approved_run=a.run_id)
                    except Exception as exc:
                        action = str(exc) if re.fullmatch('[A-Z0-9_]{1,56}',str(exc)) else 'retry_original'
                    if not isinstance(action,str) or not re.fullmatch('[A-Za-z0-9_]{1,64}',action):
                        action = 'verify_local_report'
                    sync = report(client,path,action)
        except Exception:
            sync = 'unconfirmed'
        results.append(dict(run_id=run,day=str(day),action=action,report=sync))
    print(json.dumps(dict(project_key=client.project,results=results),ensure_ascii=False))
    return 0
