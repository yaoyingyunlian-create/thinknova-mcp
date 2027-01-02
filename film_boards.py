"""Prepare Story95 image dependencies. Never replace a submitted video or infer consent."""
from copy import deepcopy
import re

from automation import atomic
from draft_recovery97 import backup, read, recoverable, scoped_policy
from local_state import state_lock
from store_film import ASSET
from story95 import allocate_references, enabled, _capacity
import film_direct as direct


def asset(value):
    if not isinstance(value,str) or not ASSET.fullmatch(value):
        raise ValueError('FILM_BOARD_ASSET_INVALID')
    return value


def visible(clip):
    speakers = [line['speaker'].strip() for line in clip.get('dialogue',[])]
    names = list(dict.fromkeys(speakers + clip.get('appearing_cast',[])))
    if any(not name or not isinstance(name,str) for name in names):
        raise ValueError('FILM_BOARD_CAST_INVALID')
    return names


def clips(job):
    return job.get('segments') or job.get('clips') or []


def assign(mapping,field,value):
    if mapping.get(field) and mapping[field] != value:
        raise ValueError('FILM_BOARD_CONFLICT')
    mapping[field] = asset(value)


def discover(source):
    job = deepcopy(source)
    refs = job.setdefault('story95_references',{})
    cast = refs.setdefault('cast',{})
    frames = clips(job)
    if not frames:
        raise ValueError('STORY95_REFERENCE_REQUIRED: segments')
    names = list(dict.fromkeys(n for c in frames for n in visible(c)))
    for row in [job,*frames]:
        board = row.get('reference_boards') or {}
        for n,v in (board.get('cast') or {}).items() if isinstance(board.get('cast'),dict) else ():
            if n in names:
                assign(cast,n,v)
        if board.get('scene') and row.get('scene_scope')!='offsite':
            assign(refs,'scene',board['scene'])
        if row.get('continuity_asset_id'):
            assign(job,'continuity_asset_id',row['continuity_asset_id'])
    for c in frames:
        if c.get('project_key',job.get('project_key'))!=job.get('project_key') or c.get('film_run_id',job.get('film_run_id'))!=job.get('film_run_id'):
            raise ValueError('FILM_PROJECT_MISMATCH')
        ids,roles = c.get('reference_asset_ids') or [],c.get('reference_roles') or []
        if ids and (not roles or roles[0]=='first_frame'):
            assign(c,'first_frame_asset_id',ids[0])
        people = visible(c)
        for v,role in zip(ids,roles):
            if role=='scene' and c.get('scene_scope')!='offsite':
                assign(refs,'scene',v)
            if role in ('customer','staff','cast','subject'):
                matches = [n for n in people if (refs.get('cast_roles') or {}).get(n)==role]
                if len(people)==1:
                    matches = people
                if len(matches)==1:
                    assign(cast,matches[0],v)
    for card in job.get('material_refs') or []:
        if (card.get('authorized') is not True or not card.get('authorization_source')
                or card.get('privacy_checked') is not True or not card.get('asset_id')
                or card.get('project_key',job.get('project_key'))!=job.get('project_key')):
            continue
        role = card.get('reference_role')
        if role=='cast' and card.get('character') in names:
            assign(cast,card['character'],card['asset_id'])
        if role=='scene':
            assign(refs,'scene',card['asset_id'])
        if role=='first_frame' and card.get('film_run_id')==job['film_run_id']:
            n = card.get('segment')
            if type(n) is int and 1<=n<=len(frames):
                assign(frames[n-1],'first_frame_asset_id',card['asset_id'])
    common = [n for n in names if all(n in visible(c) for c in frames)]
    if not job.get('continuity_asset_id'):
        fixed = next((cast[n] for n in common if n in cast),None)
        if fixed or (not common and refs.get('scene')):
            job['continuity_asset_id'] = fixed or refs['scene']
    return job,names


def missing(job,names):
    refs = job['story95_references']
    needs = [('cast',n) for n in names if not refs['cast'].get(n)]
    if not refs.get('scene'):
        needs.append(('scene','store'))
    needs.extend(('frame',i) for i,c in enumerate(clips(job),1) if not c.get('first_frame_asset_id'))
    return needs


def request_id(job,role,key):
    return 'board97-'+job['film_run_id']+'-'+role+'-'+direct.digest(str(key).encode())[:16]


def check_anchor(job):
    anchor = job['continuity_asset_id']
    for i,c in enumerate(clips(job),1):
        if anchor not in c['reference_asset_ids'][1:]:
            raise ValueError(f'STORY95_CONTINUITY_REQUIRED: segment {i} anchor')


def opening_description(clip,number,hints):
    """Build an image-only instruction without changing the approved script."""
    frames = hints.get('frames')
    override = frames.get(str(number)) if isinstance(frames,dict) else None
    for value in (clip.get('first_frame_prompt'),override,clip.get('prompt')):
        if isinstance(value,str) and value.strip():
            return value
    shots = clip.get('storyboard')
    first = shots[0] if isinstance(shots,list) and shots and isinstance(shots[0],dict) else {}
    action = first.get('action')
    if not isinstance(action,str) or not action.strip():
        raise ValueError(f'FILM_FRAME_PROMPT_REQUIRED: segment {number} storyboard[0].action')
    # Use the opening beat only. Later actions, dialogue and audio cues do not
    # belong on a still and should never be rendered as text.
    parts = []
    for label,value in (('Location',clip.get('location')),('Framing',first.get('framing'))):
        if isinstance(value,str) and value.strip():
            parts.append(label+': '+value.strip())
    parts.append('Freeze the beginning of this action: '+action.strip())
    return '. '.join(parts)


def reference_request(job,role,key):
    refs = job['story95_references']
    hints = job.get('reference_prompts') or {}
    ids = []
    if role=='cast':
        # Real identities must come from scoped authorized assets.
        if not isinstance(job.get('fictional_cast'),list) or key not in job['fictional_cast']:
            raise ValueError('FILM_CAST_SOURCE_REQUIRED')
        prompt = 'Fictional character reference, one person, face and outfit clearly visible. ' + (
            (hints.get('cast') or {}).get(key) or key)
    elif role=='scene':
        if hints.get('fictional_scene') is not True or not hints.get('scene'):
            raise ValueError('FILM_SCENE_SOURCE_REQUIRED')
        prompt = 'Unoccupied fictional set, no people, not a real venue. ' + hints['scene']
    else:
        clip = clips(job)[key-1]
        people = visible(clip)
        ids = [refs['cast'][n] for n in people]
        if clip.get('scene_scope','store')=='store':
            ids.append(refs['scene'])
        for value in (clip.get('product_photo_asset_id'),clip.get('product_sheet_asset_id'),
                      (clip.get('reference_boards') or {}).get('product')):
            if value and value not in ids:
                ids.append(asset(value))
        if not ids:
            raise ValueError(f'STORY95_REFERENCE_REQUIRED: segment {key}')
        if len(ids)>9:
            raise ValueError('STORY95_REFERENCE_LIMIT')
        prompt = ('Opening still only. Preserve each referenced face, clothing, product and location. '
                  'Character references in order: '+', '.join(people)+'. '+opening_description(clip,key,hints))
    rid = request_id(job,role,key)
    if role=='frame' and clip.get('first_frame_request_id'):
        rid = clip['first_frame_request_id']
    args = dict(project_key=job.get('project_key') or 'default',client_request_id=rid,
                prompt=prompt+' No added lettering or watermarks.',ratio='9:16',
                visual_subject='customer_identity' if ids else 'generic')
    if ids:
        args['reference_asset_ids']=ids
    return dict(tool='edit_image' if ids else 'generate_image',arguments=args)


def recover_asset(client,task):
    if not isinstance(task,str) or not re.fullmatch('task_[a-zA-Z0-9_-]{1,59}',task):
        raise ValueError('FILM_TASK_INVALID')
    status = client.call('get_task',dict(task_id=task))
    if status.get('task_id')!=task:
        raise ValueError('FILM_RESULT_MISMATCH')
    if status.get('status') in ('failed','cancelled','canceled','refunded'):
        raise ValueError('FILM_IMAGE_TERMINAL_CHECK_ORIGINAL')
    if status.get('status') not in ('succeeded','queued','pending','processing','persisting','running'):
        raise RuntimeError('FILM_REQUEST_UNCERTAIN')
    if status.get('status')!='succeeded':
        return None
    result = client.call('get_result',dict(task_id=task))
    images = [a for a in result.get('assets',[]) if a.get('type')=='image']
    if result.get('task_id')!=task or result.get('status')!='succeeded' or len(images)!=1:
        raise ValueError('FILM_BOARD_RESULT_UNVERIFIED')
    return asset(images[0]['asset_id']),result.get('charged_credits'),images[0].get('download_url')


def bind(job,role,key,value):
    if role=='frame':
        assign(clips(job)[key-1],'first_frame_asset_id',value)
    elif role=='cast':
        assign(job['story95_references']['cast'],key,value)
    else:
        assign(job['story95_references'],'scene',value)


def budget(job,role,ledger,cap):
    checks = job.get('writing_checks') or (job.get('quality91_review') or {}).get('writing_checks') or {}
    b = (checks.get('standards') or {}).get('budget') or {}
    from film_intake97 import _budget
    errors = {}
    _budget(job,errors)
    if errors or job.get('image_first_authorized') is not True or any(job.get(k) for k in ('script_only','preview_only')):
        return 0
    parts = ['reference_images','first_frames','video','retries']
    if (any(type(b.get(k))!=int or b[k]<0 for k in [*parts,'authorized_credits'])
            or b['video']<=0 or sum(b[k] for k in parts)>b['authorized_credits']):
        return 0
    kind = 'first_frames' if role=='frame' else 'reference_images'
    if any(type(v.get('cost')) is not int or not 0<=v['cost']<=1000000 for v in ledger.values()):
        return 0
    spent = sum(v['cost'] for v in ledger.values())
    used = sum(v['cost'] for v in ledger.values() if v['kind']==kind)
    return max(0,min(cap-spent,b[kind]-used))


def index_frames(path,job,ledger,observations,pending):
    from film_index import run
    from film_materials import check_job_materials
    analysis = job.get('material_analysis') or {}
    if job.get('material_refs') or job.get('material_root') or analysis.get('kind') not in ('product','service'):
        return
    root = path.parent/('boards-'+job['film_run_id'])
    if root.is_symlink():
        raise ValueError('FILM_BOARD_CONFLICT')
    refs = []
    for i,c in enumerate(clips(job),1):
        frame = c['first_frame_asset_id']
        entry = ledger.get('frame:'+str(i),{})
        if not entry.get('sha256'):
            continue
        if not entry.get('task_id') or frame!=entry.get('asset_id'):
            raise ValueError('FILM_BOARD_CONFLICT')
        name = frame+'.png'
        loaded = run(root,preview=True,source=name,project_key=job['project_key'])['materials']
        card = loaded['frames'][0]['card'] if loaded['frames'] else {}
        if not card or card['sha256']!=entry['sha256']:
            raise ValueError('FILM_BOARD_FILE_CHANGED')
        seen = observations.get(str(i),{})
        if (seen.get('first_frame_asset_id')!=frame or seen.get('sha256')!=card['sha256']
                or seen.get('task_id',entry['task_id'])!=entry['task_id'] or seen.get('segment',i)!=i
                or seen.get('privacy_checked') is not True or type(seen.get('in_use')) is not bool
                or not isinstance(seen.get('visual_observation'),str) or not seen['visual_observation'].strip()):
            if not any(x['segment']==i for x in pending):
                pending.append(dict(segment=i,first_frame_asset_id=frame,task_id=entry['task_id']))
            continue
        card.update(asset_id=frame,generation_task_no=entry['task_id'],kind=analysis['kind'],facts={},
                    authorization_source='project image order '+entry['task_id'],privacy_checked=True,
                    authorized=True,in_use=seen['in_use'],segment=i,image_origin='ai_generated',budget_source=entry['task_id'],
                    visual_observation=seen['visual_observation'])
        dest = root/(frame+'.card.json')
        atomic(dest,card)
        run(root,project_key=job['project_key'],save_card=dest)
        refs.append({k:card[k] for k in ('source','sha256','at_ms','asset_id')})
    if refs and not pending:
        job.update(material_root=root.name,material_refs=refs)
        if check_job_materials(job,path)['blocks_quote']:
            raise ValueError('FILM_MATERIAL_UNVERIFIED')


def plan_images(path,job,rules,ledger,*,probe=False):
    # A three-slot route can retain both actors if the actual opening image
    # already shows the scene. An edit request alone is not visual evidence.
    from story95 import _valid
    caps = rules['video_reference_capabilities']
    proof = path.parent/('.'+job['film_run_id']+'.scene-check.json')
    if proof.is_symlink():
        raise ValueError('FILM_BOARD_CONFLICT')
    observations = read(proof) if proof.is_file() and not probe else {}
    scene = job['story95_references']['scene']
    pending = []
    for i,c in enumerate(clips(job),1):
        if (_capacity(caps)!=3 or len(visible(c))!=2 or c.get('scene_scope','store')!='store'
                or c.get('first_frame_coverage')):
            continue
        frame = c['first_frame_asset_id']
        seen = observations.get(str(i),{})
        expected_sha = ledger.get('frame:'+str(i),{}).get('sha256')
        if (seen.get('first_frame_asset_id')==frame and seen.get('scene')==scene
                and (not expected_sha or seen.get('sha256')==expected_sha)
                and _valid(seen.get('evidence'))):
            c['first_frame_coverage'] = dict(first_frame_asset_id=frame,scene=scene,evidence=seen['evidence'])
        else:
            pending.append(dict(segment=i,first_frame_asset_id=frame,scene=scene,
                                task_id=ledger.get('frame:'+str(i),{}).get('task_id')))
    if not probe:
        index_frames(path,job,ledger,observations,pending)
        for item in pending:
            entry = ledger.get('frame:'+str(item['segment']),{})
            if entry.get('sha256'):
                item.update(sha256=entry['sha256'],file=str(path.parent/('boards-'+job['film_run_id'])/(entry['asset_id']+'.png')))
    if pending and not probe:
        return dict(status='inspect_frames',frames=pending,observation_file=str(proof),
                    next_action='inspect_actual_frames_then_resume_same_job')
    if pending:
        # Check the two-actor combination only, without inventing a review.
        for row in pending:
            c = clips(job)[row['segment']-1]
            if c.get('customer_product') or c.get('product_required') or c.get('product_photo_asset_id') or c.get('product_sheet_asset_id'):
                raise ValueError('STORY95_REFERENCE_LIMIT')
            c.update(scene_scope='offsite',location='capacity check')
    draft = allocate_references(job,rules)
    check_anchor(draft)
    return draft


def checkpoint_for(path,source):
    from film_handoff import run, read as load
    from types import SimpleNamespace
    checkpoint = path.with_name('.'+path.name+'.film-handoff.json')
    if not checkpoint.exists():
        return None
    old = load(checkpoint)
    if checkpoint.is_symlink() or old.get('handoff_version')!=2:
        raise ValueError('INVALID_HANDOFF')
    run(SimpleNamespace(job=path,command='film-resume',project_key=source.get('project_key'),
                        run_id=source['film_run_id'],rules_version=old['binding']['rules_version']))
    return old


def save_prepared(path,source,draft,old):
    from film_handoff import digest,core_fields,backup_checkpoint,draft_core
    backup(path,source)
    if not old:
        atomic(path,draft)
        return
    checkpoint = path.with_name('.'+path.name+'.film-handoff.json')
    with state_lock(checkpoint):
        if read(checkpoint)!=old or read(path)!=source:
            raise ValueError('WRITING_INPUT_CHANGED')
        backup_checkpoint(checkpoint,checkpoint.read_bytes())
        # Journal the exact new field hashes before publishing the new job. Either
        # side of a crash can be resumed; never accept an arbitrary changed job.
        old.pop('checksum')
        old['prepared_core_sha256'] = digest(core_fields(draft))
        atomic(checkpoint,dict(old,checksum=digest(old)))
        atomic(path,draft)
        from file_integrity import sha256
        old.pop('prepared_core_sha256')
        old.update(job_sha256=sha256(path),core_fields=core_fields(draft),draft_core=draft_core(draft),
                   core_sha256=digest(core_fields(draft)),boards_prepared=True)
        atomic(checkpoint,dict(old,checksum=digest(old)))


def prepare(client,path,cap=None,execute=False,*,guard=None,patrol_caps=None,patrol_run=None):
    from film_writing import ordinary, completed
    from film_recover import business_day, in_window, valid_caps, check_usage
    from production_day import resolve
    path = path.resolve()
    with state_lock(client.directory/'asset-preparation'), state_lock(path):
        source = read(path)
        run = source.get('film_run_id')
        if ((source.get('project_key') or 'default')!=client.project or not isinstance(run,str)
                or not re.fullmatch('[a-f0-9]{32}',run)):
            raise ValueError('FILM_PROJECT_MISMATCH')
        if (source.get('writing_stopped') or source.get('draft_status')=='stopped' or not enabled(source) or not ordinary(source) or source.get('paused') or source.get('automation_paused')
                or not recoverable(path,source) or completed(source)<4):
            return dict(status='resume_original',next_action='verify_original_quote_or_task_on_server')
        from draft_recovery97 import retry_state
        if retry_state(path,source)=='stopped':
            return dict(status='stopped',next_action='preserve_original')
        journal = read(path.with_name('.'+path.name+'.film-state.json'))
        if journal.get('project_key',client.project)!=client.project:
            raise ValueError('FILM_PROJECT_MISMATCH')
        checkpoint = checkpoint_for(path,source)
        job,names = discover(source)
        if not names:
            raise ValueError('FILM_BOARD_CAST_INVALID')
        rules = client.call('get_content_rules',dict(project_key=client.project,film_run_id=run))
        recovery = rules.get('recovery') or {}
        if (recovery.get('run_id',recovery.get('film_run_id'))!=run or recovery.get('project_key')!=client.project
                or recovery.get('tasks')!=[]):
            return dict(status='resume_original',next_action='recover_original_tasks')
        rules = scoped_policy(rules,client.project,run)
        if (rules.get('writing_policy_revision','92')!='92' or not job.get('writing_policy_digest')
                or rules.get('writing_policy_digest')!=job['writing_policy_digest']):
            raise ValueError('WRITING_POLICY_SNAPSHOT_MISMATCH')
        _capacity(rules.get('video_reference_capabilities') or {})
        # Old approved scripts may lack typed roles. The assistant can supply a
        # run-scoped description without editing or re-signing the original job.
        plan = path.parent/('.'+run+'.image-plan.json')
        if plan.is_symlink():
            raise ValueError('FILM_BOARD_CONFLICT')
        hints = read(plan) if plan.is_file() else {}
        if hints and (hints.get('project_key')!=client.project or hints.get('film_run_id')!=run):
            raise ValueError('FILM_PROJECT_MISMATCH')
        for field in ('fictional_cast','reference_prompts'):
            if field in hints and field not in job:
                job[field] = hints[field]
        # Per-run notes may add missing frame guidance to an older embedded cast plan.
        frames = (hints.get('reference_prompts') or {}).get('frames')
        if frames and 'reference_prompts' in source:
            job['reference_prompts'].setdefault('frames',frames)
        permitted = (rules.get('effective_rules') or {}).get('authorized_asset_ids') or []
        supplied = hints.get('reference_boards') or {}
        for key,value in (supplied.get('cast') or {}).items():
            if key not in names or value not in permitted:
                raise ValueError('FILM_BOARD_SCOPE_INVALID')
            bind(job,'cast',key,value)
        if supplied.get('scene'):
            if supplied['scene'] not in permitted:
                raise ValueError('FILM_BOARD_SCOPE_INVALID')
            bind(job,'scene','store',supplied['scene'])
        job,_ = discover(job)
        file = client.directory/(run+'.boards.json')
        if file.is_symlink():
            raise ValueError('FILM_BOARD_CONFLICT')
        ledger = read(file) if file.exists() else {}
        # Slot names are stable across reconnects. A changed script must not
        # create a second set of cast images under different character names.
        from film_handoff import digest
        script_key = digest([source.get('writing_steps',[])[:4],names,[
            [c.get(k) for k in ('dialogue','storyboard','prompt','first_frame_prompt','appearing_cast','scene_scope','location')]
            for c in clips(source)]])
        if any(row.get('script_key')!=script_key for row in ledger.values()):
            raise ValueError('FILM_BOARD_SCRIPT_CHANGED')
        paid = execute and type(cap) is int and 0<cap<=1000000
        cross_day = False
        day,date_source = resolve(path,source,bind=paid)
        schedule = dict(day=day.isoformat() if day else None,date_source=date_source)
        if paid:
            paid = in_window(day,recovery)
            cross_day = day != business_day(recovery)
            if cross_day and recovery.get('image_guard_version') != 99:
                paid = False
            if patrol_run is not None or patrol_caps is not None or day!=business_day(recovery):
                paid = (paid and patrol_run==run and journal.get('run_id')==run
                        and valid_caps(patrol_caps) and cap<=min(patrol_caps))
        # Resolve every prior order before considering any spend. A lost reply never
        # causes a second order, even if the status endpoint is eventually consistent.
        for role,key in missing(job,names):
            label = role+':'+str(key)
            existing = ledger.get(label,{})
            rid = request_id(job,role,key)
            prior = existing.get('task_id')
            if existing.get('asset_id') and prior:
                saved = existing['asset_id']
                if role!='frame' or not existing.get('sha256'):
                    bind(job,role,key,saved)
                    continue
                from file_integrity import sha256
                local = path.parent/('boards-'+run)/(asset(saved)+'.png')
                if local.parent.is_symlink() or local.is_symlink():
                    raise ValueError('FILM_BOARD_CONFLICT')
                if local.exists():
                    if sha256(local)!=existing['sha256']:
                        raise ValueError('FILM_BOARD_FILE_CHANGED')
                    bind(job,role,key,saved)
                    continue
            if role=='frame':
                c = clips(job)[key-1]
                prior = prior or c.get('first_frame_task_id')
                rid = c.get('first_frame_request_id') or rid
            if existing.get('recovery_request_id'):
                rid = existing['recovery_request_id']
                if not isinstance(rid,str) or not re.fullmatch(
                        rf'fi99-{run}-[0-9]{{8}}-(?:[0-9]{{1,8}}-){{3}}[a-f0-9]{{16}}', rid):
                    raise ValueError('FILM_BOARD_CONFLICT')
            if not prior:
                lookup = client.call('get_task',dict(client_request_id=rid))
                prior = lookup.get('task_id')
                if not prior:
                    if existing or lookup.get('status')!='not_found' or (
                            rid!=request_id(job,role,key) and c.get('first_frame_quote_only') is not True):
                        raise RuntimeError('FILM_REQUEST_UNCERTAIN')
                    continue
            result = recover_asset(client,prior)
            if not result:
                return dict(status='processing',task_id=prior,slot=label,next_action='check_original')
            value,cost,url = result
            bind(job,role,key,value)
            ledger[label] = dict(kind='first_frames' if role=='frame' else 'reference_images',
                                 cost=cost if type(cost)==int and cost>=0 else existing.get('cost',1000001),
                                 task_id=prior,asset_id=value,script_key=script_key)
            if role=='frame' and url:
                from file_integrity import sha256
                folder = path.parent/('boards-'+run)
                if folder.is_symlink():
                    raise ValueError('FILM_BOARD_CONFLICT')
                folder.mkdir(exist_ok=True)
                dest = folder/(value+'.png')
                if dest.is_symlink():
                    raise ValueError('FILM_BOARD_CONFLICT')
                if not dest.exists():
                    direct.download_original(client, prior, value, url, dest, image=True)
                elif sha256(dest)!=existing.get('sha256'):
                    raise ValueError('FILM_BOARD_FILE_CHANGED')
                ledger[label]['sha256'] = sha256(dest)
            atomic(file,ledger)
        job,_ = discover(job)
        slots = missing(job,names)
        if slots:
            if source.get('privacy_requirements') or (rules.get('effective_rules') or {}).get('privacy_requirements'):
                return dict(status='prepare_mapped_frames',next_action='use_privacy_first_frame_request')
            if any(role=='cast' and key not in (job.get('fictional_cast') or []) or
                   role=='scene' and not (job.get('reference_prompts') or {}).get('fictional_scene')
                   for role,key in slots):
                return dict(status='prepare_image_plan',plan_file=str(plan),project_key=client.project,
                            film_run_id=run,missing=slots,next_action='derive_fictional_references_from_script_or_use_project_images')
            # Dry-run allocation with local placeholders only. Never send or persist them.
            probe = deepcopy(job)
            for i,(role,key) in enumerate(slots):
                bind(probe,role,key,'asset_preview'+str(i))
            probe,_ = discover(probe)
            # A read-only quote for a dependency must not require future frame
            # prompts. Before spending, check all remaining inputs locally.
            if paid:
                for role,key in slots:
                    reference_request(probe,role,key)
            plan_images(path,probe,rules,ledger,probe=True)
            role,key = slots[0]
            label = role+':'+str(key)
            request = reference_request(job,role,key)
            if execute and not paid:
                return dict(status='free_only',slot=label,next_action='recover_existing_assets_only',
                            reason=date_source if not day else 'verify_original_authorization',**schedule)
            remaining = budget(source,role,ledger,cap or 0)
            if execute and not remaining:
                return dict(status='budget_blocked',slot=label)
            if cross_day:
                args = request['arguments']
                slot_digest = direct.digest(args['client_request_id'].encode())[:16]
                args['client_request_id'] = (
                    f'fi99-{run}-{day:%Y%m%d}-{min(cap,patrol_caps[0])}-'
                    f'{patrol_caps[1]}-{patrol_caps[2]}-{slot_digest}')
            def reserve(cost):
                if read(path)!=source or not recoverable(path,source) or resolve(path,source)[0]!=day:
                    raise ValueError('WRITING_INPUT_CHANGED')
                ledger[label] = dict(kind='first_frames' if role=='frame' else 'reference_images',cost=cost,script_key=script_key)
                if cross_day:
                    ledger[label]['recovery_request_id'] = request['arguments']['client_request_id']
                atomic(file,ledger)
            spend_guard = guard(label,ledger) if guard else None

            def verify(cost,balance,rid):
                if patrol_caps is not None:
                    check_usage(patrol_caps,cost,balance,rid)
                if spend_guard:
                    spend_guard(cost,balance,rid)

            state = direct.generate(client,request,remaining,execute,before_image=reserve,spend_guard=verify)
            if not state.get('task_id'):
                return dict(state,slot=label,**schedule,
                            next_action='continue_with_existing_budget' if day else 'recover_existing_assets_only')
            ledger[label]=dict(kind='first_frames' if role=='frame' else 'reference_images',
                               cost=state['estimated_credits'],task_id=state['task_id'],script_key=script_key)
            atomic(file,ledger)
            return dict(status='processing',slot=label,task_id=state['task_id'],next_action='resume_same_job',**schedule)
        draft = plan_images(path,job,rules,ledger)
        if draft.get('status')=='inspect_frames':
            return draft
        for key in ('fictional_cast','reference_prompts'):
            if key in source:
                draft[key] = source[key]
            else:
                draft.pop(key,None)
        if draft != source:
            if not recoverable(path,source):
                raise ValueError('FILM_SNAPSHOT_RECOVERY_ONLY')
            if 'writing_checks' not in draft and (draft.get('quality91_review') or {}).get('writing_checks'):
                draft['writing_checks'] = draft['quality91_review']['writing_checks']
            for field in ('quality91_review','story_review','story_receipt'):
                draft.pop(field,None)
            draft['writing_steps']=draft['writing_steps'][:4]
            save_prepared(path,source,draft,checkpoint)
        return dict(status='bound',next_action='film-writing',run_id=run,changed=draft!=source,
                    continuity_asset_id=draft['continuity_asset_id'])
