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
from film_recovery import ASR_DETAIL, record_external_event, pending_events
from local_state import state_lock
from production_day import resolve as production_day


def work_date(job, relative):
    from production_day import sources
    return sources(job,relative,{})[0]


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


def segment_limit(job, rows, images, caps, replacement):
    from film_budget_plan import amount
    from film_intake97 import _budget
    paid = [t for t in rows if t.get('credit_status')!='refunded']
    total = images + sum(amount(t.get('credits')) for t in paid)
    remaining = min(caps[0]-total,*caps[1:])
    checks = job.get('writing_checks') or (job.get('quality91_review') or {}).get('writing_checks') or {}
    standards = checks.get('standards') or {}
    if 'budget' not in standards and not job.get('writing_version'):
        return remaining  # Legacy jobs use explicit run-scoped limits.
    errors = {}
    _budget(job,errors)
    if errors:
        return 0
    budget = standards['budget']
    # fr97-new is the first purchase for a missing slot, not a paid retake.
    replaced = {t['segment'] for t in rows if t.get('credit_status')=='refunded'}
    used = sum(t['credits'] for t in paid if (t['segment'] in replaced)==replacement)
    return min(remaining,budget['authorized_credits']-total,
               budget['retries' if replacement else 'video']-used)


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
    if not client.key.exists() and getattr(client,'host',None) is None:
        return 'use_existing_oauth'
    result = prepare(client,path,allowance,bool(allowance),patrol_caps=caps,patrol_run=run)
    return {'bound':'resume_writing','quoted':'prepare_with_image_budget',
            'processing':'resume_image_task'}.get(result['status'],result['status'])


def after_script_ready(check,item):
    advice = check.get('post_preflight') or {}
    item['post_preflight'] = advice
    if advice.get('next_action'):
        return advice['next_action']
    if check.get('next_action') in ('quote_standard_video','use_original_snapshot'):
        return check['next_action']
    return 'verify_original_quote_and_authorization'


def resume_writing(path,job,item):
    from draft_recovery97 import recoverable
    from film_writing import completed, prepare, route
    # Do not migrate an old contract, edit a paid job, or interpret an unbound
    # workspace file as the current run. prepare uses the normal six gates.
    if (job.get('film_run_id') != item['run_id'] or item.get('task_nos')
            or job.get('writing_version') != '0.2' or job.get('writing_policy_revision') != '92'
            or job.get('quality_policy_revision') != '91' or job.get('script_rules_revision') != '81'
            or route(job,path.parent) != 'guided' or not recoverable(path,job)):
        return item.get('next_action') or 'resume_writing'
    if completed(job) >= 5 and 'writing_story' not in job:
        item['writing'] = dict(missing_fields=['writing_story'], step=4)
        return 'WRITING_FIELD_REQUIRED'
    pending = prepare(path)
    if pending:
        item['writing'] = {k:pending[k] for k in ('step','completed','missing_fields','next_action')
                           if k in pending}
        if pending.get('draft_status') == 'stopped':
            return 'alternate_draft'
        return pending.get('error') or 'resume_writing'
    check = direct.local('film-preflight',path,'--script-only')
    return after_script_ready(check,item) if check.get('status')=='ready' else check.get('error') or 'verify_original'


def source_evidence(path,project,run):
    """Prepare local observations once per source set. Never write review answers."""
    from file_integrity import sha256
    from quality91 import writing93
    target,saved = direct.edit_job(path,read(path)[0])
    if not target.exists():
        target = path
    if (not writing93(saved) or saved.get('film_run_id')!=run or saved.get('project_key')!=project
            or not saved.get('clips') or not all(local_media(path.parent,c.get('file') or '')
                                              for c in saved['clips'])):
        return {}
    privacy = direct.privacy91.validate(saved,media=True,base=path.parent,direct=True)
    if privacy and privacy.get('status')!='ready':
        return {}
    hashes = [sha256(path.parent/c['file']) for c in saved['clips']]
    key = direct.digest(json.dumps([run,project,sha256(target),hashes]).encode())
    cache = path.parent / ('.review-'+key[:24]+'.json')
    if cache.is_symlink():
        return {}
    if cache.exists():
        evidence = read(cache)[0]
    else:
        evidence = direct.local('film-source-review',target,'--transcribe')
        if evidence.get('status')!='review_required':
            return dict(evidence_error=film_result(evidence))
    report = evidence.get('source_review93') or {}
    folder = Path(evidence.get('samples',''))
    if (folder.parent!=path.parent or not re.fullmatch('review93-[a-f0-9]{24}',folder.name)
            or report.get('project_key')!=project or report.get('film_run_id')!=run
            or [c.get('source_sha256') for c in report.get('clips',[])]!=hashes):
        return {}
    sheets = report.get('contact_sheets',[])
    for sheet in sheets:
        name = sheet['name']
        if (not re.fullmatch(r'contact-\d+\.jpg',name)
                or not local_media(path.parent,folder.name+'/'+name)
                or sha256(folder/name)!=sheet['sha256']):
            return {}
    if not sheets:
        return {}
    if not cache.exists():
        with cache.open('x',encoding='utf-8') as stream:
            json.dump(evidence,stream,ensure_ascii=False)
    return dict(evidence_report=str(cache),contact_sheet_paths=[str(folder/s['name']) for s in sheets])


def cached_timestamp_job(path,project,run):
    # Older than the purchase window: only retry a proven local render failure.
    from store_storyboard import resolve_film_profile
    from film_recovery import render_binding
    try:
        job = read(path)[0]
        if (job.get('film_run_id')!=run or job.get('project_key')!=project
                or any(job.get(k) for k in ('paused','automation_paused','writing_stopped','preview_only','script_only'))
                or job.get('draft_status')=='stopped'):
            return None
        edit,saved = direct.edit_job(path,job)
        target = edit if edit.exists() else path
        if target == path:
            saved = job
        state = sidecar(target,'.film-state.json') or {}
        report = state.get('result') or {}
        if (state.get('run_id')!=run or state.get('project_key',project)!=project
                or not state.get('code') or state.get('last_delivery_event_id') or state.get('operation')
                or state.get('manual_result') or state.get('repairs') or state.get('automatic_rechecks')
                or report.get('timestamp_check_v2') or film_result(report)!='FILM_ASR_TIMESTAMP_INVALID'
                or not saved.get('clips') or not all(local_media(path.parent,c.get('file') or '') for c in saved['clips'])):
            return None
        resolve_film_profile(saved)
        fingerprint,sources = render_binding(Path(__file__).resolve().parent,target,saved)
        if not all(sources.values()) or state.get('input_digest')!=fingerprint:
            return None
        privacy = direct.privacy91.validate(saved,media=True,base=path.parent,direct=True)
        if not privacy or privacy.get('status')=='ready':
            return target
    except (OSError,ValueError,KeyError,AttributeError,TypeError):
        return None


def recover(client,path,item,day,caps,allowance=None,*,approved_run=None,images_only=False):
    job,raw = read(path)
    run = item['run_id']
    if job.get('paused') or job.get('automation_paused') or job.get('writing_stopped') or job.get('draft_status')=='stopped':
        return 'paused'
    if job.get('film_run_id',run) != run or (job.get('project_key') or 'default') != client.project:
        return 'identity_unknown'
    if item['status']=='unknown' and item.get('error')=='JOB_CHANGED':
        # Only the handoff verifier may accept a change. Evidence still needs full preflight.
        resumed = direct.local('film-resume',path,'--project-key',client.project,'--run-id',run)
        if (resumed.get('status')!='resumed' or resumed.get('project_key')!=client.project
                or resumed.get('run_id')!=run or path.read_bytes()!=raw):
            return resumed.get('error') or 'JOB_CHANGED'
        if not resumed.get('task_nos'):
            return resumed.get('next_action') or 'resume_preflight'
        item = dict(item,status='producing',task_nos=resumed['task_nos'])
        if resumed.get('recovery')!='review_evidence':
            caps = None
    if item['status'] == 'unknown':
        return item.get('error') or 'verify_original'
    if item['status'] == 'stopped':
        return 'alternate_draft'
    if (not day or not valid_caps(caps) or approved_run not in (None,run)
            or job.get('script_only') or job.get('preview_only')):
        caps = None
    if not caps or type(allowance) is not int or not 0<allowance<=min(caps):
        allowance = None
    if item['status'] == 'writing':
        if not item.get('next_action'):
            prepared = prepare_images(client,path,job,run,allowance,caps)
            if prepared:
                return prepared
        return resume_writing(path,job,item)
    edit,saved = direct.edit_job(path,job)
    clips = saved['clips']
    delivered = sidecar(edit,'.film-state.json') or {}
    if delivered.get('last_delivery_event_id'):
        return 'check_delivery_receipt'
    if any(c.get('file') and not local_media(path.parent,c['file']) for c in clips):
        return 'verify_existing_file'
    if client.key.exists() and any(c.get('file') for c in clips):
        issue = direct.refresh_privacy(client,path)
        if issue:
            return issue
        edit,saved = direct.edit_job(path,job)
        clips = saved['clips']
    if all(c.get('file') and local_media(path.parent,c['file']) for c in clips):
        privacy = direct.privacy91.validate(saved,media=True,base=path.parent,direct=True)
        if privacy and privacy.get('status')!='ready':
            return privacy.get('error') or 'FILM_PRIVACY_REVIEW_REQUIRED'
        return film_result(direct.local('film',edit if edit.exists() else path))
    if (path.parent/'sources').is_symlink():
        return 'verify_existing_file'
    if not client.key.exists() and getattr(client,'host',None) is None:
        return 'use_existing_oauth'
    snapshot = client.call('get_content_rules',dict(project_key=client.project,film_run_id=run)).get('recovery') or {}
    rows = snapshot.get('tasks')
    if (snapshot.get('status')=='unavailable' or snapshot.get('run_id') != run or snapshot.get('project_key') != client.project
            or not isinstance(rows,list) or any(not isinstance(t,dict) or type(t.get('segment')) is not int
                                                 or not 1 <= t['segment'] <= len(clips) for t in rows)):
        return 'snapshot_unavailable'
    ledger = client.directory/(run+'.boards.json')
    image_rows = {}
    if caps and ledger.is_symlink():
        caps = allowance = None
    if caps and ledger.exists():
        from film_boards import read as read_ledger
        image_rows = read_ledger(ledger)
    image_ids = {v.get('task_id') for v in image_rows.values()}
    prior_tasks = set(item.get('task_nos',[])) - image_ids
    if not prior_tasks.issubset(t['task_id'] for t in rows):
        caps = allowance = None
    if not rows:
        if prior_tasks or any(c.get('task_id') or c.get('task_no') or c.get('file') for c in clips):
            return 'verify_submission'
        if not in_window(day,snapshot):
            allowance = None
        checkpoint = sidecar(path,'.film-handoff.json') or {}
        cards = path.parent/'reviewed-materials.json'
        if checkpoint.get('stage')=='writing' and not checkpoint.get('reviewed_materials') and cards.is_file() and not cards.is_symlink():
            bound = direct.local('film-resume',path,'--project-key',client.project,'--run-id',run,'--bind-materials',cards)
            if bound.get('status')!='resumed':
                return bound.get('error') or 'verify_materials'
        if any(c.get('client_request_id') for c in [job, *clips]):
            return 'verify_submission'
        prepared = prepare_images(client,path,read(path)[0],run,allowance,caps)
        if prepared:
            return prepared
        check = direct.local('film-preflight',path,'--script-only')
        if check.get('status') != 'ready':
            return check.get('error') or 'revise_once'
        return after_script_ready(check,item)
    today = business_day(snapshot)
    if (day!=today or any(parse_day(t.get('date'))!=today for t in rows)) and (
            approved_run!=run or job.get('film_run_id')!=run):
        caps = None
    if images_only or any((t['status']=='succeeded' and t.get('credit_status')!='charged')
                          or (t['status']=='failed' and t.get('credit_status')!='refunded') for t in rows):
        caps = None
    actions = []
    for n,clip in enumerate(clips,1):
        if clip.get('file'):
            if not local_media(path.parent,clip['file']):
                actions.append(('verify_existing_file',n,None))
            continue
        action,task = decide(rows,n,day,caps,snapshot.get('paid_retake'),snapshot)
        if action == 'quote' and not task and (clip.get('client_request_id') or clip.get('task_id') or clip.get('task_no')):
            action = 'verify_submission'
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
        attached = direct.attach(args,raw,result,client=client)
        if attached.get('status')=='blocked':
            return attached.get('error') or 'verify_original'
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
    images = sum(amount(row.get('cost')) for row in image_rows.values())
    remaining = segment_limit(job,rows,images,caps,task is not None)
    if remaining<=0:
        return 'budget_blocked'
    if task:
        original = client.call('get_task',dict(task_id=task))
        if (original.get('task_id')!=task or original.get('status')!='failed' or original.get('assets')
                or original.get('credit_status')!='refunded'):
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
    if not client.key.exists():
        return 'free_only'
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
    if result.get('delivery_status')=='delivered':
        return 'delivered'
    reason = result.get('reason_code') or result.get('error') or result.get('status') or 'check_film'
    if isinstance(reason,str):
        code = reason.partition(':')[0]
        if code in ('FILM_91_ASR_UNVERIFIED','FILM_TRANSCRIPT_FAILED'):
            return ASR_DETAIL.get(result.get('asr_reason'),code)
        if re.fullmatch('FILM_[A-Z0-9_]{1,51}',code):
            return code
    return reason


def next_step(action):
    return {
        'resume_writing': 'open_current_writing_step',
        'WRITING_STEP_REQUIRED': 'open_current_writing_step',
        'WRITING_POLICY_SNAPSHOT_MISMATCH': 'compare_run_project_and_original_rule_snapshot',
        'MCP_STORE_CONTINUITY_REQUIRED': 'verify_run_and_authorized_continuity_asset',
        'FILM_ASR_TIMESTAMP_INVALID': 'verify_original_word_times_and_recheck',
        'FILM_SOURCE_REVIEW_93_REQUIRED': 'review_original_contact_sheets_and_audio',
        'resume_preflight': 'verify_original_quote_and_authorization',
        'FILM_QUALITY_REVIEW_REQUIRED': 'review_original_draft',
        'FILM_QUALITY_REVIEW_FAILED': 'check_remaining_revision',
        'FILM_PRIVACY_REVIEW_REQUIRED': 'verify_privacy_evidence',
        'MCP_PRIVACY_ENGINE_NOT_CONFIGURED': 'retain_original_retry_privacy_after_engine_ready',
        'MCP_PRIVACY_REVIEW_BUSY': 'retry_privacy_next_run',
        'DELIVERY_HTTP_403': 'refresh_original_asset_access',
        'WRITING_FIELD_REQUIRED': 'resume_missing_field_from_verified_facts',
        'FILM_PREVIEW_UNREADABLE': 'rebuild_preview_from_verified_source',
        'FILM_PRIVACY_TASK_UNBOUND': 'check_original_request_before_quote',
        'FILM_CREATIVE_REPEAT': 'compare_prior_work_ids',
        'JOB_CHANGED': 'compare_handoff',
        'FILM_MATERIAL_UNVERIFIED': 'verify_original_materials',
        'FILM_REQUEST_UNCERTAIN': 'query_original_request',
        'free_only': 'verify_original_authorization',
        'budget_blocked': 'check_remaining_budget',
        'FILM_BUDGET_INSUFFICIENT': 'check_remaining_budget',
    }.get(action,action)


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
    parser.add_argument('--run-id',help='Original run authorized for paid segment recovery')
    for name in ('film','daily','weekly'):
        parser.add_argument('--'+name+'-budget',type=int)
    a = parser.parse_args(argv)
    if a.asset_run_id and a.run_id and a.asset_run_id != a.run_id:
        parser.error('FILM_RECOVERY_MISMATCH')
    for run_id in (a.run_id,a.asset_run_id):
        if run_id is not None and not re.fullmatch('[a-f0-9]{32}',run_id):
            parser.error('FILM_RUN_ID_INVALID')
    root = a.root.resolve()
    if root != Path.cwd().resolve():
        raise ValueError('FILM_WORKSPACE_REQUIRED')
    client = direct.Production(a.project_key,host,executing=a.execute)
    caps = (a.film_budget,a.daily_budget,a.weekly_budget)
    if not a.execute or not valid_caps(caps):
        caps = None
    work = []
    results = []
    today_runs = set()
    undated = False
    for item in scan(root,a.project_key):
        path = root/item['job']
        run = item.get('run_id')
        if path.name.endswith('.direct.json'):
            continue
        try:
            if 'date_source' in item:
                day = parse_day(item.get('day'))
            else:
                day,item['date_source'] = production_day(path,read(path)[0])
        except (TypeError,ValueError,OSError):
            day = None
        if not day or not run:
            undated = True
        elif day==date.today():
            today_runs.add(run)
        if item['status']=='completed' or not run:
            continue
        if not day or 0 <= (date.today()-day).days < 7 or run in (a.run_id,a.asset_run_id):
            work.append((day,path,item))
        elif (day<date.today() and item['status']=='producing'
              and cached_timestamp_job(path,a.project_key,run)):
            item['local_only'] = True
            work.append((day,path,item))

    counts = Counter(i['run_id'] for _,_,i in work)
    # Within the same work day collect already paid footage before opening an unfinished draft.
    for day,path,item in sorted(work,key=lambda w:(w[0] or date.min, w[2]['status']=='producing'),reverse=True):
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
                        if (day and a.execute and item['status'] in ('writing','ready','producing')
                                and not item.get('local_only')):
                            checked,source = production_day(path,read(path)[0],bind=True)
                            if checked!=day:
                                day = None
                                item['date_source'] = source if not checked else 'FILM_SCHEDULE_CONFLICT'
                        allowance = None
                        if caps and run==a.asset_run_id and a.asset_budget and 0<a.asset_budget<=min(caps):
                            allowance = a.asset_budget
                        # A project-wide ceiling alone is not a per-film authorization.
                        scoped_caps = caps if run==a.run_id or allowance else None
                        if item.get('local_only'):
                            target = cached_timestamp_job(path,client.project,run)
                            action = film_result(direct.local('film',target)) if target else 'verify_original'
                        else:
                            action = recover(client,path,item,day,scoped_caps,allowance,
                                             approved_run=a.run_id or a.asset_run_id,
                                             images_only=not a.run_id)
                    except direct.ContinuityRequired as exc:
                        action = 'MCP_STORE_CONTINUITY_REQUIRED'
                        item['missing_fields'] = exc.missing_fields
                    except Exception as exc:
                        code = str(exc).partition(':')[0]
                        action = code if re.fullmatch('[A-Z0-9_]{1,56}',code) else 'retry_original'
                    if not isinstance(action,str) or not re.fullmatch('[A-Za-z0-9_]{1,64}',action):
                        action = 'verify_local_report'
                    if action in ('FILM_SOURCE_REVIEW_93_REQUIRED','FILM_ASR_TIMESTAMP_INVALID'):
                        try:
                            item['observations'] = source_evidence(path,client.project,run)
                        except (OSError,RuntimeError,ValueError,KeyError,AttributeError,TypeError):
                            item['observations'] = dict(evidence_error='FILM_REVIEW_PREPARATION_FAILED')
                    if not day and action == 'prepare_with_image_budget':
                        action = 'free_only'
                    sync = report(client,path,item.get('date_source',action) if not day and action=='free_only' else action)
        except Exception:
            sync = 'unconfirmed'
        row = dict(run_id=run,day=str(day) if day else None,action=action,
                   next_action=next_step(action),report=sync)
        row['date_source'] = item.get('date_source','FILM_SCHEDULE_UNAVAILABLE')
        if not day and action=='free_only':
            row.update(next_action='recover_existing_assets_only',allow_charge=False,reason=row['date_source'])
        if item.get('post_preflight'):
            row.update(post_preflight=item['post_preflight'], allow_create=False)
        if 'writing' in item:
            row['writing'] = item['writing']
        if 'missing_fields' in item:
            row.update(missing_fields=item['missing_fields'],allow_create=False)
        if action in ('resume_writing','WRITING_STEP_REQUIRED','WRITING_FIELD_REQUIRED'):
            row.update(allow_create=False, context=['film-step-context',item['job']],
                       resume=['film-preflight',item['job'],'--script-only'])
        if action in ('FILM_SOURCE_REVIEW_93_REQUIRED','FILM_ASR_TIMESTAMP_INVALID'):
            row.update(allow_create=False,allow_delivery=False)
            row.update(item.get('observations',{}))
            try:
                edit, saved = direct.edit_job(path,read(path)[0])
                target = str(edit.relative_to(root)) if edit.exists() else item['job']
                privacy = direct.privacy91.validate(saved,media=True,base=path.parent,direct=True)
                if ((not privacy or privacy.get('status')=='ready')
                        and saved.get('film_run_id')==run and saved.get('project_key')==client.project
                        and all(local_media(path.parent,c.get('file') or '') for c in saved['clips'])):
                    row.update(evidence=['film-source-review',target,'--transcribe'],
                               after_review=['film',target,'--recheck'])
            except (OSError,ValueError,KeyError,TypeError,AttributeError):
                row['next_action']='verify_original_run'
        if action == 'JOB_CHANGED':
            row.update(changed_fields=item.get('changed_fields', []), allow_create=False,
                       resume=['film-resume', item['job'], '--project-key', client.project, '--run-id', run])
        if action in ('FILM_QUALITY_REVIEW_REQUIRED', 'recheck_original_draft_once'):
            from film_writing import review_steps
            try:
                row['review'] = review_steps(path, read(path)[0])
            except (TypeError, OSError, ValueError, AttributeError, KeyError, RuntimeError):
                row.update(next_action='verify_original_run', allow_create=False)
        results.append(row)
    # A blocked previous day must not consume today's independently approved slot.
    action = ('verify_daily_slot' if undated or today_runs else 'check_independent_daily_slot')
    output = dict(project_key=client.project,results=results,today_runs=sorted(today_runs),
                  next_action=action,allow_charge=False,new_work_requires_separate_approval=True)
    # Receipt synchronization must never interrupt recovery or publish a second time.
    from browser_receipt import drain
    try:
        bindings = drain(root, host, client.project)
        if bindings:
            output['receipt_bindings'] = bindings
    except (OSError, RuntimeError, ValueError):
        output['receipt_sync'] = 'queued'
    # Drain indexed diagnostics even if all works have already completed.
    from film_sync import sync as flush_events
    health = flush_events(None, host=host).get('film_sync')
    if health:
        output['film_sync'] = health
    # A read-only account snapshot after patrol, independent of recovery and posting.
    if host is not None or client.key.exists():
        try:
            output['daily_usage'] = direct.project_usage(client.call('get_balance', {}), client.project)
        except (RuntimeError, OSError, ValueError, TypeError, AttributeError, KeyError):
            output['daily_usage'] = dict(status='unavailable', project_key=client.project)
    print(json.dumps(output,ensure_ascii=False))
    return 0
