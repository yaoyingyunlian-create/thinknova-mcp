"""Ask the official writer only for new creative content. Never import a remote JOB."""
import hashlib
import json
import re
from pathlib import Path

from automation import atomic
from local_state import state_lock
from quality_policy import ordinary_fiction, experimental_store
from quality91 import check_structure, form, writing96
from store_storyboard import writing_seconds
from writing_refs96 import snapshot

TOOL = 'write_film_script'


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def public(value):
    if not isinstance(value, str):
        return ''
    if re.search(r'https?://|file://|[a-z]:[\\/]|/(?:Users|home)/|Bearer\s', value, re.I):
        return ''
    return value.strip()[:1200]


def request(path, job):
    from film_writing import completed, history, route
    from film_recovery import film_run_id
    if (job.get('server_writer') is False or experimental_store(job)
            or route(job, path.parent) in ('customer_directed','resume','numbered_story')
            or snapshot(job, path.parent) or any(job.get(k) for k in (
                'segments','clips','writing_story','quality91_review','writing_rejected_drafts',
                'automation_paused','paused','writing_stopped','client_request_id','story_plan',
                'server_script','task_nos','independent_review'))
            or job.get('draft_status') == 'stopped'
            or path.with_name('.'+path.name+'.film-handoff.json').exists()
            or path.with_name(path.stem+'.direct.json').exists()):
        return None
    project = job.get('project_key') or 'default'
    shop = job.get('shop_profile') or {}
    fiction = ordinary_fiction(job)
    mode = ('fiction' if fiction else 'music_brand' if form(job)=='music_brand'
            else 'event_promo' if form(job)=='event_promo' else 'store')
    brief = dict(mode=mode, language=job.get('speech_language') or 'zh')
    if fiction:
        brief['subject'] = public(job.get('story_seed'))
    else:
        if (completed(job) != (2 if mode=='store' else 3)
                or mode=='store' and (not writing96(job) or job.get('writing_choice') or job.get('writing_candidates'))):
            return None
        card = next(c for c in job['knowledge_cards'] if c['id']==job['selected_card_id'])
        event = job.get('event_profile') or {}
        event_name = public(event.get('name')) if event.get('confirmed') is True and mode!='store' else ''
        closing = event.get('action_text') if event_name and event.get('action_confirmed') is True else shop.get('viewer_action')
        brief.update(subject=event_name or public(shop.get('featured_service')), shop=public(shop.get('name')),
                     fact=public(card['fact']), pain=public(card['pain']), action=public(card['visible_action']),
                     result=public(card['visible_result']), closing=public(closing))
        if not brief['fact']:
            return None
        idea = job.get('film_idea') or {}
        brief['idea'] = public(' / '.join(public(idea.get(k)) for k in (
            'trouble','escalation','cast','scene','resolution','twist'))) if idea else ''
    if not brief['subject']:
        return None
    assigned = job.get('writing_choice') or {}
    direction = [public(job.get('writing_direction')),public(assigned.get('scene')),
                 public(assigned.get('opening_image')),public(assigned.get('pain'))]
    brief['direction'] = public(' / '.join(filter(None,direction)))
    recent = [public(r.get('opening_line')) for r in history(path,project)[-3:]]
    brief['recent'] = public(' / '.join(filter(None,recent)))
    seconds = writing_seconds(job)
    if 'server_durations' in job:
        times = job['server_durations']
    elif 15 in seconds:
        times = [15]*3
    elif seconds:
        n = max(seconds)
        times = [n]*max(3,round(50/n))
    else:
        return None
    if not isinstance(times,list) or any(type(t) is not int or (not fiction and t not in seconds) for t in times):
        return None
    brief['durations'] = times
    journal = path.with_name('.'+path.name+'.film-state.json')
    if journal.exists():
        state = json.loads(journal.read_text(encoding='utf-8-sig'))
        if (state.get('run_id') != job.get('film_run_id') and job.get('film_run_id')
                or state.get('spent_credits') or state.get('last_delivery_event_id')
                or any(e.get('task_no') or e.get('stage') in ('generation','download','assembly','delivery')
                       for e in state.get('events',[]))):
            return None
    run = job.get('film_run_id') or film_run_id(path)
    return dict(project_key=project, film_run_id=run,
                brief_json=json.dumps({k:v for k,v in brief.items() if v},ensure_ascii=False,sort_keys=True))


def merge(job, args, reply):
    from film_writing import fiction_script
    brief = json.loads(args['brief_json'])
    mode = brief['mode']
    if (reply.get('status')!='draft' or reply.get('brief_sha256')!=digest(args['brief_json'])
            or any(reply.get(k)!=args[k] for k in ('film_run_id','project_key'))
            or reply.get('creates_task') is not False or reply.get('reserves_credits') is not False):
        raise ValueError('writer_response')
    def text(value):
        if not isinstance(value,str) or not value.strip():
            raise ValueError('writer_text')
        return value.strip()
    clips = []
    for c in reply['segments']:
        lines = [dict(speaker=text(d['speaker']),text=text(d['text'])) for d in c['dialogue']]
        shots = [dict(start_seconds=s['start_seconds'],end_seconds=s['end_seconds'],
                      framing=text(s['framing']),action=text(s['action']),sound=text(s['sound']),
                      dialogue_indexes=s['dialogue_indexes']) for s in c['storyboard']]
        if not shots or not isinstance(c['appearing_cast'],list):
            raise ValueError('writer_board')
        clips.append(dict(location=text(c['location']), duration_seconds=c['duration_seconds'],
                          appearing_cast=[text(n) for n in c['appearing_cast']],
                          scene_scope='store' if c['scene_scope']=='store' else 'offsite',
                          dialogue=lines,storyboard=shots))
    if not clips or [c['duration_seconds'] for c in clips]!=brief['durations']:
        raise ValueError('writer_timing')
    topic = text(reply['topic'])
    story = dict(synopsis=text(reply['synopsis']))
    result = dict(job, film_run_id=args['film_run_id'],writing_story=story,
                  server_script=dict(topic=topic,brief_sha256=reply['brief_sha256']))
    beats = reply.get('beats')
    if isinstance(beats,dict):
        order = [beats.get(k) for k in ('problem','choice','result')]
        if all(type(i) is int for i in order) and 0 < order[0] < order[1] < order[2] <= sum(len(c['storyboard']) for c in clips):
            result['server_script']['beats'] = dict(zip(('problem','choice','result'),order))
    if mode=='fiction':
        for clip in clips:
            cursor = 0
            indexes = []
            for shot in clip['storyboard']:
                if shot['start_seconds']!=cursor or not cursor < shot['end_seconds'] <= clip['duration_seconds']:
                    raise ValueError('writer_timing')
                cursor = shot['end_seconds']
                indexes.extend(shot['dialogue_indexes'])
            if cursor!=clip['duration_seconds'] or indexes!=list(range(1,len(clip['dialogue'])+1)):
                raise ValueError('writer_binding')
        result['clips'] = clips
        fiction_script(result)
    else:
        result['segments'] = clips
        if mode=='store':
            result['writing_choice'] = dict(audience=text(reply['audience']), pain=text(reply['pain']),
                scene=clips[0]['location'], opening_image=clips[0]['storyboard'][0]['action'], reason=topic)
        else:
            story['absurd_element'] = 'none'
            if mode=='event_promo':
                result['reversals'] = [dict(shot=r['shot'],result=text(r['result'])) for r in reply['reversals']]
            if mode=='music_brand':
                story.update(beat_plan=story['synopsis'],brand_plan=brief['subject'])
        check_structure(result)
    return result


def prepare(path, host=None, response=None):
    from film_writing import read
    from film_direct import Production
    fallback = dict(status='local_fallback',blocks_quote=False,creates_task=False,reserves_credits=False)
    try:
        job = read(path)
        if path.is_symlink() or not path.resolve().is_relative_to(Path.cwd().resolve()):
            return dict(fallback,status='keep_original')
        args = request(path,job)
        if not args:
            return dict(fallback,status='keep_original')
        fallback['guidance'] = ('先拍麻烦，再拍人物的选择和选择造成的结果。对白接上句，无对白片靠动作。'
                                'Show trouble, choice and consequence. Reply to the previous line or use silent action.')
        if response:
            reply = read(response)
            if reply.get('isError') or reply.get('error'):
                return fallback
            reply = reply.get('structuredContent', reply)
        else:
            if host is None and not (Path.cwd()/'.thinknova-toolkit.json').is_file():
                return dict(fallback,tool=TOOL,arguments=args)
            if host is not None and not (Path.cwd()/'.thinknova-toolkit.json').is_file():
                raw = host.call(TOOL,dict(args))
                if raw.get('isError') or raw.get('error'):
                    return fallback
                reply = raw.get('structuredContent',raw)
            else:
                client = Production(args['project_key'],host)
                if not client.key.exists() and (client.directory/'readonly.bin').exists():
                    client.key = client.directory/'readonly.bin'
                if host is None and not client.key.exists():
                    return dict(fallback,tool=TOOL,arguments=args)
                reply = client.call(TOOL,args)
        if reply.get('status')=='local_fallback':
            return fallback
        result = merge(job,args,reply)
        with state_lock(path):
            if read(path)!=job or request(path,job)!=args:
                return dict(fallback,status='keep_original')
            atomic(path,result)
        return dict(status='draft',blocks_quote=False,creates_task=False,reserves_credits=False,
                    segments=len(reply['segments']),topic=result['server_script']['topic'],
                    next_action='film-preflight --script-only' if 'clips' in result else 'film-writing --batch')
    except Exception:
        # Never leak credential/brief data or turn a creative suggestion into a new production gate.
        return fallback
