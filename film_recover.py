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


def decide(rows, number, day, caps, paid_retake):
    same = [t for t in rows if t['segment'] == number]
    ok = [t for t in same if t['status'] == 'succeeded']
    if len(ok) == 1:
        return 'collect',ok[0]['task_id']
    if any(t['status'] != 'failed' for t in same):
        return 'wait_original',None
    if not caps or day != date.today() or not rows or any(t['date'] != day.isoformat() for t in rows):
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


def prepare_images(client,path,job,day,allowance):
    from film_writing import completed, ordinary
    from film_boards import prepare, enabled, discover, missing
    if not enabled(job) or not ordinary(job) or completed(job)<4:
        return None
    candidate,names = discover(job)
    if (not missing(candidate,names) and job.get('continuity_asset_id')
            and job.get('story95_references',{}).get('video_reference_capabilities')):
        return None
    if not client.key.exists() and getattr(client,'host',None) is None:
        return 'use_existing_oauth'
    result = prepare(client,path,allowance,bool(allowance and day==date.today()))
    return {'bound':'resume_writing','quoted':'prepare_with_image_budget',
            'processing':'resume_image_task'}.get(result['status'],result['status'])


def recover(client,path,item,day,caps,allowance=None):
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
    if item['status'] == 'writing':
        return item.get('next_action') or prepare_images(client,path,job,day,allowance) or 'resume_writing'
    edit,saved = direct.edit_job(path,job)
    clips = saved['clips']
    delivered = sidecar(edit,'.film-state.json') or {}
    if delivered.get('last_delivery_event_id'):
        return 'check_delivery_receipt'
    if all(c.get('file') and local_media(path.parent,c['file']) for c in clips):
        return film_result(direct.local('film',edit if edit.exists() else path))
    if (path.parent/'sources').is_symlink():
        return 'verify_existing_file'
    if not client.key.exists() and getattr(client,'host',None) is None:
        return 'use_existing_oauth'
    snapshot = client.call('get_content_rules',dict(project_key=client.project,film_run_id=run)).get('recovery') or {}
    rows = snapshot.get('tasks')
    if (snapshot.get('run_id') != run or snapshot.get('project_key') != client.project
            or not isinstance(rows,list) or any(not 1 <= t['segment'] <= len(clips) for t in rows)):
        return 'snapshot_unavailable'
    if not rows:
        if day != date.today():
            return 'free_only'
        checkpoint = sidecar(path,'.film-handoff.json') or {}
        cards = path.parent/'reviewed-materials.json'
        if checkpoint.get('stage')=='writing' and not checkpoint.get('reviewed_materials') and cards.is_file() and not cards.is_symlink():
            bound = direct.local('film-resume',path,'--project-key',client.project,'--run-id',run,'--bind-materials',cards)
            if bound.get('status')!='resumed':
                return bound.get('error') or 'verify_materials'
        prepared = prepare_images(client,path,read(path)[0],day,allowance)
        if prepared:
            return prepared
        check = direct.local('film-preflight',path,'--script-only')
        return 'resume_preflight' if check.get('status')=='ready' else check.get('error') or 'revise_once'
    actions = []
    for n,clip in enumerate(clips,1):
        if clip.get('file'):
            if not local_media(path.parent,clip['file']):
                actions.append(('verify_existing_file',n,None))
            continue
        action,task = decide(rows,n,day,caps,snapshot.get('paid_retake'))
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
    if task:
        original = client.call('get_task',dict(task_id=task))
        if original.get('task_id')!=task or original.get('status')!='failed' or original.get('assets'):
            return 'wait_original'
    inputs = path.parent / f'shot{n}.json'
    if inputs.is_symlink():
        return 'verify_existing_file'
    rid = '-'.join(['fr97',task or 'new',*map(str,caps),run,str(n)])
    args = SimpleNamespace(execute=True,job=path,segment=n,task=None,wait=0,folder=path.parent/'sources',
                           limit=min(caps),inputs=inputs if inputs.is_file() else None,recovery_id=rid,
                           run_id=run,replace_task=task)
    # Never renew the grant or increase its limit in a patrol.
    if not client.key.exists():
        return 'free_only'
    with state_lock(client.key):
        limit = direct.secure_state.load(client.key)['limit']
    if not limit:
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
        return 'no_new_event'
    from film_sync import sender_lock
    with sender_lock():
        batch = [e for e in pending_events(path,[]) if e['stage']=='patrol' and e.get('project_key')==client.project]
        if not batch:
            return 'confirmed'
        from film_transport import enqueue_job
        enqueue_job(path)
        response = client.call('report_film_events',dict(events=batch))
        ack = response.get('acknowledged')
        if not isinstance(ack, list):
            return 'queued'
        ids = {e['event_id'] for e in batch}
        pending_events(path,ids.intersection(ack))
        return 'confirmed' if ids.issubset(ack) else 'queued'


def main(argv,host=None):
    parser = argparse.ArgumentParser(prog='film-recover',allow_abbrev=False)
    parser.add_argument('root',type=Path)
    parser.add_argument('--project-key',required=True)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--asset-budget',type=int,help='Approved remaining image allowance for one run / 本片剩余图片额度')
    parser.add_argument('--asset-run-id')
    for name in ('film','daily','weekly'):
        parser.add_argument('--'+name+'-budget',type=int)
    a = parser.parse_args(argv)
    root = a.root.resolve()
    if root != Path.cwd().resolve():
        raise ValueError('FILM_WORKSPACE_REQUIRED')
    client = direct.Production(a.project_key,host,executing=a.execute)
    caps = (a.film_budget,a.daily_budget,a.weekly_budget)
    if not a.execute or not all(c and 0<c<100000000 for c in caps):
        caps = None
    from browser_receipt import drain
    bindings = drain(root, host, client.project)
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
        elif 0 <= (date.today()-day).days < 7:
            work.append((day,path,item))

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
                        action = recover(client,path,item,day,caps,allowance)
                    except Exception as exc:
                        action = str(exc) if re.fullmatch('[A-Z0-9_]{1,56}',str(exc)) else 'retry_original'
                    if not isinstance(action,str) or not re.fullmatch('[A-Za-z0-9_]{1,64}',action):
                        action = 'verify_local_report'
                    sync = report(client,path,action)
        except Exception:
            sync = 'unconfirmed'
        results.append(dict(run_id=run,day=str(day),action=action,report=sync))
    output = dict(project_key=client.project,results=results)
    # Drain indexed diagnostics even if all works have already completed.
    from film_sync import sync as flush_events
    health = flush_events(None, host=host).get('film_sync')
    if health:
        output['film_sync'] = health
    if bindings:
        output['receipt_bindings'] = bindings
    # A read-only account snapshot after patrol, independent of recovery and posting.
    if host is not None or client.key.exists():
        try:
            output['daily_usage'] = direct.project_usage(client.call('get_balance', {}), client.project)
        except (RuntimeError, OSError, ValueError, TypeError, AttributeError, KeyError):
            output['daily_usage'] = dict(status='unavailable', project_key=client.project)
    print(json.dumps(output,ensure_ascii=False))
    return 0
