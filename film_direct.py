"""Workspace production via an existing MCP OAuth grant. Never read host credentials."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request

from automation import atomic, verify_generation_quote
from automation_client import BASE, NoRedirect
from cli_output95 import emit
from local_state import state_lock
from media_download import download
import secure_state
import privacy91

GENERATE = ('animate_image', 'generate_video', 'edit_image', 'generate_image')


def digest(data):
    return hashlib.sha256(data).hexdigest()


class ContinuityRequired(RuntimeError):
    def __init__(self, data):
        super().__init__('MCP_STORE_CONTINUITY_REQUIRED')
        fields = data.get('missing_fields')
        self.missing_fields = [key for key in ('film_run_id','continuity_asset_id','authorized_asset_ids')
                               if isinstance(fields,list) and key in fields]


class Production:
    def __init__(self, project, host=None, *, executing=False):
        root = Path.cwd().resolve()
        if not (root / '.thinknova-toolkit.json').is_file() or not re.fullmatch('[a-z][a-z0-9_-]{0,47}', project):
            raise ValueError('FILM_WORKSPACE_OR_PROJECT_REQUIRED')
        self.project = project
        self.host = host
        self.executing = executing
        self.unavailable = set()
        self.directory = Path.home() / '.thinknova' / 'production' / digest(os.fsencode(root)) / project
        self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.key = self.directory / 'production.bin'

    def bind(self, cap, renew=False):
        cap = cap if cap is not None else 0
        with state_lock(self.key):
            if (cap == 0 and self.key.name == 'production.bin'
                    and (renew or (self.key.exists() and secure_state.load(self.key)['limit'] > 0))):
                self.key = self.directory / 'readonly.bin'
                return self.bind(0, renew=renew)
            if renew or not self.key.exists():
                secure_state.save(self.key, dict(secret='mfp_' + secrets.token_hex(32), limit=cap))
            challenge = digest(secure_state.load(self.key)['secret'].encode('ascii'))
        return dict(status='bind_via_current_oauth', tool='bind_film_production',
                    arguments=dict(project_key=self.project, production_challenge=challenge, max_credits=cap))

    def _native(self, name, args):
        # Never send a write twice or switch accounts to work around a policy failure.
        for attempt in range(2):
            try:
                response = self.host.call(name, json.loads(json.dumps(args)))
                if not isinstance(response, dict):
                    return None
                data = response.get('structuredContent', response)
                if not isinstance(data, dict):
                    return None
                if (not response.get('isError') and not response.get('error')
                        and (not data.get('reason_code') or data.get('task_id'))):
                    if name == 'get_balance' and ('available_credits' not in data
                            or ('quote_request' in args and 'generation_quote' not in data)
                            or ('film_estimate' in args and 'film_estimate' not in data)):
                        return None
                    if name in ('get_task','get_result') and data.get('task_id') != args['task_id']:
                        return None
                    if name == 'get_content_rules':
                        if 'rules' not in data:
                            return None
                        if (data.get('project_key') or 'default') != self.project:
                            raise ValueError('FILM_PROJECT_MISMATCH')
                    if name == 'get_balance' and isinstance(data.get('daily_usage'), dict):
                        key = data['daily_usage'].get('project_key')
                        if key is not None and key != self.project:
                            raise ValueError('FILM_PROJECT_MISMATCH')
                    if name == 'get_film_history' and not data:
                        return None
                    return dict(data)
                error = response.get('error')
                if isinstance(error, dict) and error.get('code') == -32601:
                    return None
                code = data.get('reason_code') or 'MCP_NATIVE_ERROR'
                if code == 'MCP_STORE_CONTINUITY_REQUIRED':
                    raise ContinuityRequired(data)
            except ContinuityRequired:
                raise
            except (OSError, AttributeError, NotImplementedError, json.JSONDecodeError):
                return None
            except ValueError as exc:
                if str(exc) == 'FILM_PROJECT_MISMATCH':
                    raise
                return None
            except RuntimeError as exc:
                code = str(exc)
            except Exception:
                raise RuntimeError('MCP_NATIVE_ERROR') from None
            if code in ('MCP_AUTH_REQUIRED','HTTP_401','invalid_token'):
                if not attempt:
                    try:
                        self.host.refresh_if_needed()
                        continue
                    except Exception:
                        pass
                return None
            if code in ('MCP_SESSION_NOT_FOUND','HTTP_404','CONNECTOR_PROXY_500','MCP_TOOL_NOT_FOUND',
                        'TOOL_NOT_FOUND','METHOD_NOT_FOUND','MCP_TOOL_UNAVAILABLE','HTTP_502','HTTP_503',
                        'HTTP_504','HTTP_500','FILM_CONNECTION_PENDING'):
                return None
            raise RuntimeError(code if isinstance(code,str) and re.fullmatch('[A-Z0-9_]{1,80}',code)
                               else 'MCP_NATIVE_ERROR') from None

    def call(self, name, args):
        if name in ('get_content_rules','get_film_history','claim_film_idea','write_film_script') and args.get('project_key') != self.project:
            raise ValueError('FILM_PROJECT_MISMATCH')
        if name == 'get_balance' and 'quote_request' in args:
            quote = args['quote_request']
            if (not isinstance(quote, dict) or not isinstance(quote.get('arguments'), dict)
                    or quote['arguments'].get('project_key') != self.project or 'automation_run_id' in quote['arguments']):
                raise ValueError('FILM_PROJECT_MISMATCH')
        # Request-ID lookup is specific to film-production. Quote tickets are client-bound.
        native_read = (name in ('get_content_rules','get_film_history','write_film_script')
                       or (name == 'get_balance' and not (self.executing and 'quote_request' in args))
                       or (name in ('get_task','get_result') and bool(args.get('task_id'))))

        if name == 'get_balance':
            if args.get('project_key', self.project) != self.project:
                raise ValueError('FILM_PROJECT_MISMATCH')
            args = dict(args, project_key=self.project)
        if native_read and self.host is not None and name not in self.unavailable:
            data = self._native(name, args)
            if (data is not None and name == 'get_result' and args.get('include_film_tail')
                    and data.get('status') == 'succeeded' and ('film_tail' not in data or
                    (args.get('tail_context') and (data.get('film_tail') or {}).get('reason_code') == 'MCP_FILM_TAIL_CONTEXT_REQUIRED'))):
                # Older connectors may strip optional fields. This read never dispatches a new generation.
                data = None
            if data is not None:
                if name == 'get_balance':
                    data['daily_usage'] = project_usage(data, self.project)
                return data
            self.unavailable.add(name)
        if not self.key.exists() and self.host is not None:
            auto_bind(self.host, self.bind(0))
        return self._direct(name, args)

    def _direct(self, name, args):
        with state_lock(self.key):
            secret = secure_state.load(self.key)['secret']
        req = urllib.request.Request(BASE + '/mcp/film-production',
            data=json.dumps(dict(name=name, arguments=args), ensure_ascii=False).encode(),
            headers={'Authorization':'Bearer ' + secret, 'Content-Type':'application/json'})
        try:
            with urllib.request.build_opener(NoRedirect()).open(req, timeout=45) as response:
                body = json.loads(response.read(8*1024*1024))
        except urllib.error.HTTPError as exc:
            raise RuntimeError('HTTP_' + str(exc.code)) from None
        except (OSError, ValueError):
            raise RuntimeError('FILM_CONNECTION_PENDING') from None
        data = body.get('structuredContent')
        if not isinstance(data, dict) or body.get('isError'):
            code = data.get('reason_code') if isinstance(data, dict) else ''
            if code == 'MCP_STORE_CONTINUITY_REQUIRED':
                raise ContinuityRequired(data)
            raise RuntimeError(code if re.fullmatch('[A-Z0-9_]{1,80}', str(code or '')) else 'FILM_TOOL_FAILED')
        if name == 'get_balance':
            data['daily_usage'] = project_usage(data, self.project)
        return data


def project_usage(balance, project):
    """Never label account-wide deltas as project spend, even with an older server."""
    usage = balance.get('daily_usage')
    unknown = dict(status='unavailable', project_key=project)
    if not isinstance(usage, dict) or usage.get('project_key') != project:
        return unknown
    if usage.get('status') != 'ready':
        if usage.get('status') == 'unreconciled':
            unknown['status'] = 'unreconciled'
        return unknown
    groups = ('current_project', 'other_projects', 'unattributed')
    for key in ('account', *groups):
        row = usage.get(key)
        if not isinstance(row, dict) or any(type(row.get(k)) is not int or row[k] < 0
                for k in ('settled_credits', 'reserved_credits', 'used_or_reserved')):
            return unknown
        if row['settled_credits'] + row['reserved_credits'] != row['used_or_reserved']:
            return unknown
    if (type(balance.get('daily_used_or_reserved')) is not int
            or usage['account']['used_or_reserved'] != balance['daily_used_or_reserved']
            or any(sum(usage[g][k] for g in groups) != usage['account'][k]
                   for k in ('settled_credits', 'reserved_credits'))):
        return dict(status='unreconciled', project_key=project)
    return usage


def ordinary_context(client, request):
    args = request.get('arguments', {})
    if (request.get('tool') not in GENERATE[:2] or args.get('film_profile') or args.get('story_narrative')
            or args.get('automation_run_id') or args.get('quote_id') or not args.get('film_run_id')):
        return None
    n, total = args.get('film_segment_number'), args.get('film_segment_count')
    if type(n) is not int or type(total) is not int or not 1 <= n <= total or total < 2:
        return None
    return dict(client_request_id=args['client_request_id'], film_run_id=args['film_run_id'], project_key=client.project,
                film_segment_number=n, film_segment_count=total)


def continuation(client, request, args):
    """Resolve one ordinary predecessor, never choose between different takes by date."""
    n, total, run = (args.get(k) for k in ('film_segment_number','film_segment_count','film_run_id'))
    if (request['tool'] != 'animate_image' or args.get('film_profile') or args.get('story_narrative')
            or args.get('automation_run_id') or args.get('quote_id') or type(n) is not int or n < 2
            or not run or request.get('continue_scene') is False):
        return None
    refs = args.get('reference_asset_ids') or []
    if args.get('reference_asset_id'):
        if refs:
            raise ValueError('FILM_REFERENCE_CONFLICT')
        refs = [args['reference_asset_id']]
    previous = request.get('previous_task_id')
    rid = request.get('previous_client_request_id')
    if refs and not (previous or rid or request.get('continue_scene') is True):
        return None
    if type(total) is not int or n > total or not isinstance(refs,list):
        raise ValueError('FILM_SEGMENT_INVALID')
    if rid and not previous:
        prior = client.call('get_task',dict(client_request_id=rid))
        previous = prior.get('task_id')
        if not previous:
            raise RuntimeError('FILM_PREVIOUS_TASK_REQUIRED')
    if not previous:
        recovery = client.call('get_content_rules',dict(project_key=client.project,film_run_id=run)).get('recovery') or {}
        choices = [row['task_id'] for row in recovery.get('tasks',[])
                   if row.get('status')=='succeeded' and type(row.get('segment')) is int and row['segment']==n-1
                   and type(row.get('segment_count')) is int and row['segment_count']==total]
        if recovery.get('run_id')!=run or recovery.get('project_key')!=client.project or len(choices)!=1:
            raise RuntimeError('FILM_PREVIOUS_TASK_REQUIRED')
        previous = choices[0]
    query = dict(task_id=previous,include_film_tail=True)
    if rid:
        query['tail_context'] = dict(client_request_id=rid,project_key=client.project,film_run_id=run,
                                     film_segment_number=n-1,film_segment_count=total)
    result = client.call('get_result',query)
    tail = result.get('film_tail') or {}
    if tail.get('status')!='ready':
        raise RuntimeError(tail.get('reason_code') or 'FILM_PREVIOUS_TAIL_PENDING')
    asset = tail.get('asset_id')
    if (result.get('task_id',previous)!=previous or result.get('status','succeeded')!='succeeded'
            or type(tail.get('source_segment')) is not int or type(tail.get('ordinary_count')) is not int
            or tail.get('source_task')!=previous or tail.get('film_run_id')!=run
            or (tail.get('project_key') or 'default')!=client.project or tail.get('source_segment')!=n-1
            or tail.get('ordinary_count')!=total or not str(asset).startswith('asset_tail_')):
        raise ValueError('FILM_TAIL_SCOPE_MISMATCH')
    args.pop('reference_asset_id',None)
    args['reference_asset_ids'] = refs if refs[:1]==[asset] else [asset,*refs]
    return asset


def generate(client, request, cap, execute, guided=False, *, before_image=None, before_video=None, spend_guard=None):
    name, args = request['tool'], dict(request['arguments'])
    rid = args.get('client_request_id')
    if name not in GENERATE or not isinstance(rid,str) or not rid.strip() or rid != rid.strip():
        raise ValueError('FILM_REQUEST_INVALID')
    if args.setdefault('project_key',client.project) != client.project:
        raise ValueError('FILM_PROJECT_MISMATCH')
    path = client.directory / (digest(rid.encode()) + '.json')
    signature = digest(json.dumps([name,args],sort_keys=True,separators=(',',':')).encode())
    with state_lock(path):
        if path.is_symlink():
            raise RuntimeError('FILM_REQUEST_UNCERTAIN')
        exists = path.exists()
        state = json.loads(path.read_text(encoding='utf-8')) if exists else {}
        if exists and (not isinstance(state, dict) or not state):
            raise RuntimeError('FILM_REQUEST_UNCERTAIN')
        if state and state.get('signature') != signature:
            raise ValueError('FILM_REQUEST_CHANGED')
        if state.get('task_id'):
            return state
        context = ordinary_context(client, request)
        if state or context:
            prior = client.call('get_task',dict(client_request_id=rid))
            if (context and any(k in prior and prior[k] != v for k,v in context.items())) or (
                    prior.get('status') == 'not_found' and prior.get('task_id') is not None):
                raise RuntimeError('FILM_REQUEST_UNCERTAIN')
            if re.fullmatch('task_[A-Za-z0-9_-]{1,59}',str(prior.get('task_id',''))):
                if not state:
                    return dict(task_id=prior['task_id'],status=prior.get('status'),recovered=True)
                state['task_id'] = prior['task_id']
                atomic(path,state)
                return state
            if prior.get('status') != 'not_found' or rid.startswith('fr97-'):
                raise RuntimeError('FILM_REQUEST_UNCERTAIN')
        tail = continuation(client,request,args)
        if state and state.get('tail_asset_id') != tail:
            raise ValueError('FILM_REQUEST_CHANGED')
        balance = client.call('get_balance',dict(quote_request=dict(tool=name,arguments=args)))
        quote = balance.get('generation_quote') or {}
        cost = verify_generation_quote(name,args,quote,require_duration=name in GENERATE[:2],guided=guided)
        if tail and quote.get('applied_reference_asset_ids') != args['reference_asset_ids']:
            raise ValueError('FILM_BOARD_QUOTE_CHANGED')
        if before_image is not None and (quote.get('applied_reference_asset_ids',[]) != args.get('reference_asset_ids',[])
                or (quote.get('specification') or {}).get('ratio',args['ratio'])!=args['ratio']):
            raise ValueError('FILM_BOARD_QUOTE_CHANGED')
        if not execute:
            return dict(status='quoted',estimated_credits=cost,creates_task=False,reserves_credits=False,
                        daily_usage=project_usage(balance, client.project), **({'tail_asset_id':tail} if tail else {}))
        if cap is None or cap < cost or cost > balance['available_credits'] or (
                balance['daily_used_or_reserved'] + cost > balance['daily_limit']):
            raise RuntimeError('FILM_BUDGET_INSUFFICIENT')
        if state and cost > state['estimated_credits']:
            raise RuntimeError('FILM_QUOTE_INCREASED')
        ticket = quote.get('quote_id')
        if not isinstance(ticket,str) or not re.fullmatch('[a-f0-9]{48}',ticket):
            raise RuntimeError('FILM_QUOTE_ID_REQUIRED')
        state = dict(signature=signature,estimated_credits=cost,client_request_id=rid)
        if tail:
            state['tail_asset_id'] = tail
        if before_video is not None:
            before_video()
        if spend_guard:
            spend_guard(cost, balance, rid)
        if before_image is not None:
            before_image(cost)
        atomic(path,state)
        created = client.call(name,dict(client_request_id=rid,quote_id=ticket,max_credits=cost))
        task = created.get('task_id')
        if not isinstance(task,str) or not re.fullmatch('task_[A-Za-z0-9_-]{1,59}',task):
            raise RuntimeError('FILM_REQUEST_UNCERTAIN')
        state['task_id'] = task
        atomic(path,state)
        return state


def download_original(client, task, asset_id, url, path, *, image=False):
    """Refresh a denied link once; a different asset is never a retry."""
    def fetch(link):
        if image:
            download(link, path, task, image_id=asset_id)
        else:
            download(link, path, task_id=task)

    try:
        fetch(url)
    except RuntimeError as exc:
        if str(exc) != 'DELIVERY_HTTP_403':
            raise
        result = client.call('get_result', dict(task_id=task))
        kind = 'image' if image else 'video'
        matches = [a for a in result.get('assets', []) if a.get('asset_id') == asset_id and a.get('type') == kind]
        if (result.get('task_id') != task or result.get('status') != 'succeeded' or len(matches) != 1
                or result.get('project_key', client.project) != client.project):
            raise RuntimeError('FILM_RESULT_MISMATCH') from None
        fresh = matches[0].get('download_url')
        if not fresh or fresh == url:
            raise
        from urllib.parse import urlsplit
        if urlsplit(fresh).path != '/api/v1/assets/' + asset_id + '/media':
            raise RuntimeError('FILM_RESULT_MISMATCH') from None
        fetch(fresh)


def collect(client, task, wait, folder, tail_context=None):
    deadline = time.monotonic() + wait
    while True:
        current = client.call('get_task',dict(task_id=task))
        if current.get('task_id') != task:
            raise RuntimeError('FILM_RESULT_MISMATCH')
        status = current.get('status')
        if status == 'succeeded':
            break
        delay = min(60,max(2,int(current.get('poll_after_seconds') or 5)))
        if status not in ('pending','queued','processing','running','persisting') or time.monotonic()+delay > deadline:
            return dict(task_id=task,status=status,error=current.get('error_code'),poll_after_seconds=delay)
        time.sleep(delay)
    query = dict(task_id=task)
    if tail_context and tail_context['film_segment_number'] < tail_context['film_segment_count']:
        query.update(include_film_tail=True,tail_context=tail_context)
    result = client.call('get_result',query)
    if result.get('task_id') != task or result.get('status') != 'succeeded':
        raise RuntimeError('FILM_RESULT_MISMATCH')
    asset = next((a for a in result.get('assets',[]) if a.get('type') in ('image','video')),None)
    if not asset:
        raise RuntimeError('FILM_ASSET_PENDING')
    item = dict(task_id=task,status=status,asset_id=asset['asset_id'],type=asset['type'])
    if asset['type']=='video':
        folder.mkdir(parents=True,exist_ok=True)
        path = folder / (task+'.mp4')
        with state_lock(path):
            from file_integrity import sha256
            receipt = path.with_suffix('.source.json')
            if path.exists():
                source_hash = sha256(path)
                if not receipt.is_file() or json.loads(receipt.read_text(encoding='utf-8')) != dict(
                        task_id=task,asset_id=item['asset_id'],sha256=source_hash):
                    raise RuntimeError('FILM_EXISTING_SOURCE_UNVERIFIED')
            else:
                download_original(client, task, item['asset_id'], asset['download_url'], path)
                source_hash = sha256(path)
                atomic(receipt,dict(task_id=task,asset_id=item['asset_id'],sha256=source_hash))
        item['file'] = str(path)
        if result.get('film_tail'):
            item['film_tail'] = result['film_tail']
        report = privacy91.video_report(result, task, item['asset_id'])
        if report and report.get('source_sha256') == source_hash and report.get('project_key') == client.project:
            item['privacy_review'] = report
        if result.get('privacy_review'):
            item['privacy_review_required'] = True
        if result.get('shot_review'):
            item['shot_review'] = result['shot_review']
            from quality_policy import unavailable_shot_advice
            advice = unavailable_shot_advice(result)
            if advice:
                item['shot_review_advice'] = advice
    return item


def local(*args):
    proc = subprocess.run([sys.executable,str(Path(__file__).with_name('toolkit.py')),*map(str,args)],
        env=dict(os.environ,THINKNOVA_DISPATCHED_TOOLKIT=str(Path(__file__).resolve().parent)),
        capture_output=True,encoding='utf-8')
    try:
        return json.loads(proc.stdout)
    except ValueError:
        raise RuntimeError('FILM_LOCAL_STEP_FAILED') from None


def edit_job(path, job):
    # Execution metadata must not invalidate the reviewed script before the next quote.
    draft = job.get('segments') or job.get('clips') or []
    if not draft or (job.get('clips') and len(job['clips']) != len(draft)):
        raise ValueError('FILM_SEGMENT_INVALID')
    edit = path.with_name(path.stem + '.direct.json')
    signature = digest(json.dumps([job.get('project_key'),job.get('film_run_id'),draft,job.get('clips')],
                                  sort_keys=True,ensure_ascii=False).encode())
    if edit.is_symlink():
        raise ValueError('FILM_EDIT_CONFLICT')
    if edit.exists():
        saved = json.loads(edit.read_text(encoding='utf-8'))
        if (saved.get('direct_draft_sha256') != signature or len(saved.get('clips',[])) != len(draft)
                or any(saved.get(k) != job.get(k) for k in ('film_run_id', 'project_key', 'quality_policy_revision',
                                                           'privacy_requirements', 'privacy_review_required',
                                                           'restrictions', 'customer_restrictions', 'prohibitions',
                                                           'visual_constraints'))):
            raise ValueError('FILM_EDIT_CONFLICT')
        return edit, saved
    return edit, dict(job, direct_draft_sha256=signature, clips=[dict(c) for c in job.get('clips') or draft])


def refresh_privacy(client, path):
    """Review only existing outputs; persist only receipts from authenticated get_result."""
    path = Path(path)
    if path.is_symlink():
        return 'FILM_EDIT_CONFLICT'
    try:
        raw = path.read_bytes()
        job = json.loads(raw.decode('utf-8-sig'))
        if path.name.endswith('.direct.json'):
            edit, saved = path, job
        else:
            edit, saved = edit_job(path, job)
        policy = privacy91.validate(saved)
        if policy is None:
            return None
        if policy.get('error'):
            return policy['error']
        if saved.get('project_key') != client.project:
            return 'FILM_PROJECT_MISMATCH'
        snapshot = edit.read_bytes() if edit.exists() else None
        if snapshot is not None and json.loads(snapshot.decode('utf-8-sig')) != saved:
            return 'FILM_EDIT_CONFLICT'
        changed = False
        refreshed = {}
        for clip in saved['clips']:
            if not clip.get('file'):
                continue
            single = dict(saved, clips=[clip])
            state = privacy91.validate(single, media=True, base=path.parent, direct=True)
            if state['status'] == 'ready':
                continue
            task = clip.get('task_id') or clip.get('task_no')
            if (not isinstance(task, str) or not re.fullmatch('task_[A-Za-z0-9_-]{1,59}', task)
                    or (clip.get('task_no') and clip['task_no'] != task)):
                return 'FILM_PRIVACY_SOURCE_TASKS_REQUIRED'
            if not client.key.exists():
                return 'FILM_PRIVACY_AUTHENTICATED_RECHECK_REQUIRED'
            result = refreshed.get(task)
            if result is None:
                result = client.call('get_result', dict(task_id=task))
            video = privacy91.original_video(result, saved, task, clip.get('asset_id'))
            if not video:
                return 'FILM_RESULT_MISMATCH'
            asset = video['asset_id']
            if privacy91.review_missing(result, saved, task, asset):
                source = path.parent / clip['file']
                if source.is_symlink() or not source.is_file():
                    return 'FILM_PRIVACY_SOURCE_UNAVAILABLE'
                from file_integrity import sha256
                source_hash = sha256(source)
                summary = result.get('privacy_review') or {}
                if any(v.get('source_sha256', source_hash) != source_hash for v in (video, summary)):
                    return 'FILM_PRIVACY_SOURCE_CHANGED'
                # Never use the review response itself as delivery evidence.
                review = client.call('review_film_privacy', dict(asset_id=asset, stage='video',
                            project_key=client.project, film_run_id=saved['film_run_id'],
                            privacy_requirements=saved['privacy_requirements'], source_sha256=source_hash))
                issue = privacy91.retry_reason(review) or privacy91.retry_reason(review.get('privacy_review'))
                if issue:
                    return issue
                result = client.call('get_result', dict(task_id=task))
                if not privacy91.original_video(result, saved, task, asset):
                    return 'FILM_RESULT_MISMATCH'
            refreshed[task] = result
            issue = privacy91.retry_reason(result.get('privacy_review'))
            if issue:
                return issue
            report = privacy91.video_report(result, task, asset)
            if not report:
                return 'FILM_PRIVACY_REVIEW_REQUIRED'
            clip.update(asset_id=asset, privacy_review=report)
            state = privacy91.validate(single, media=True, base=path.parent, direct=True)
            if state['status'] != 'ready':
                return state['error']
            changed = True
        if changed:
            with state_lock(edit):
                if (path.read_bytes() != raw or edit.is_symlink()
                        or (edit.read_bytes() if edit.exists() else None) != snapshot):
                    return 'FILM_EDIT_CONFLICT'
                atomic(edit, saved)
        return None
    except RuntimeError as exc:
        if str(exc) == 'HTTP_401':
            raise
        if str(exc) in privacy91.RETRY_LATER:
            return str(exc)
        return 'FILM_PRIVACY_AUTHENTICATED_RECHECK_UNAVAILABLE'
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return 'FILM_PRIVACY_AUTHENTICATED_RECHECK_UNAVAILABLE'


def attach(a, original, item, *, client=None):
    if not a.execute or item.get('type') != 'video':
        return item
    with state_lock(a.job), state_lock(a.job.with_name(a.job.stem + '.direct.json')):
        if a.job.read_bytes() != original:
            return dict(item, next_action='reload_changed_job')
        edit, job = edit_job(a.job,json.loads(original.decode('utf-8-sig')))
        clip = job['clips'][a.segment-1]
        replaces = getattr(a, 'replace_task', None)
        if clip.get('file') or (clip.get('task_id') or clip.get('task_no')) not in (None,item['task_id'],replaces):
            return dict(item, next_action='preserve_existing_edit')
        if replaces:
            clip.pop('task_no', None)
            clip['replaces_task'] = replaces
        clip.update(file=os.path.relpath(item['file'], a.job.parent),task_id=item['task_id'],asset_id=item['asset_id'])
        clip.pop('privacy_review', None)
        if item.get('privacy_review'):
            clip['privacy_review'] = item['privacy_review']
        privacy = privacy91.validate(dict(job, clips=[clip]), media=True, base=a.job.parent, direct=True)
        if privacy is None and item.get('privacy_review_required'):
            return dict(item, status='blocked', error='FILM_PRIVACY_REQUIREMENTS_UNMAPPED',
                        next_action='verify_original_privacy_requirements')
        if privacy and privacy['status'] != 'ready':
            clip.pop('privacy_review', None)
            item = dict(item)
            item.pop('privacy_review', None)
        if item.get('shot_review'):
            clip['shot_review'] = item['shot_review']
        run_id = job.get('film_run_id')
        if run_id and re.fullmatch('[a-f0-9]{32}',run_id):
            journal = edit.with_name('.'+edit.name+'.film-state.json')
            with state_lock(journal):
                if not journal.exists():
                    atomic(journal,dict(run_id=run_id,project_key=job.get('project_key') or 'default',events=[]))
                elif json.loads(journal.read_text(encoding='utf-8')).get('run_id') != run_id:
                    raise ValueError('FILM_EDIT_CONFLICT')
        atomic(edit,job)
    item = dict(item,edit_job=str(edit))
    if client is not None and privacy and privacy.get('error') == 'FILM_PRIVACY_REVIEW_REQUIRED':
        issue = refresh_privacy(client, edit)
        if issue:
            action = {'MCP_PRIVACY_ENGINE_NOT_CONFIGURED': 'retain_original_retry_privacy_after_engine_ready',
                      'MCP_PRIVACY_REVIEW_BUSY': 'retry_privacy_next_run'}.get(issue, privacy['next_action'])
            return dict(item, status='blocked', error=issue, next_action=action)
        _, job = edit_job(a.job, json.loads(original.decode('utf-8-sig')))
        clip = job['clips'][a.segment-1]
        privacy = privacy91.validate(dict(job, clips=[clip]), media=True, base=a.job.parent, direct=True)
        if privacy['status'] == 'ready':
            item['privacy_review'] = clip['privacy_review']
    if privacy and privacy['status'] != 'ready':
        return dict(item, status='blocked', error=privacy['error'], next_action=privacy['next_action'])
    if all(c.get('file') for c in job['clips']):
        return dict(item, film=local('film',edit))
    return dict(item, next_action='review_source_then_continue')


def run(a, client):
    boards = getattr(a,'prepare_assets',False)
    if a.job and a.segment is None and not boards and not getattr(a,'whole_film',False):
        return local('film',a.job)
    prebind = a.limit is not None and not (a.job or a.task or a.request)
    if not client.key.exists() and (a.execute or prebind or getattr(client,'host',None) is None):
        return client.bind(a.limit)
    if (a.execute or prebind) and a.limit is not None:
        with state_lock(client.key):
            bound_limit = secure_state.load(client.key)['limit']
        if bound_limit == 0 and a.limit > 0:
            return client.bind(a.limit, renew=True)
    if getattr(a,'whole_film',False):
        from film_budget_plan import produce
        return produce(a,client)
    if boards:
        from film_boards import prepare
        end = time.monotonic()+a.wait
        while True:
            state = prepare(client,a.job,a.limit,a.execute)
            if state['status']!='processing' or time.monotonic()>=end:
                return state
            time.sleep(min(4,max(0,end-time.monotonic())))
    if a.task:
        if not re.fullmatch('task_[A-Za-z0-9_-]{1,59}',a.task):
            raise ValueError('FILM_TASK_INVALID')
        return collect(client,a.task,a.wait,a.folder)
    if a.job:
        original = a.job.read_bytes()
        job = json.loads(original.decode('utf-8-sig'))
        if (job.get('project_key') or 'default') != client.project:
            raise ValueError('FILM_PROJECT_MISMATCH')
        edit, saved = edit_job(a.job,job)
        clips = saved['clips']
        if not 1 <= a.segment <= len(clips):
            raise ValueError('FILM_SEGMENT_INVALID')
        clip = clips[a.segment-1]
        if clip.get('file'):
            error = refresh_privacy(client, a.job)
            if error:
                return dict(status='blocked', error=error)
            return dict(status='reuse_local',file=clip['file'],edit_job=str(edit if edit.exists() else a.job))
        source = (job.get('segments') or clips)[a.segment-1]
        if source.get('file'):
            if privacy91.validate(job) is not None:
                return dict(status='blocked', error='FILM_PRIVACY_SOURCE_TASKS_REQUIRED')
            return dict(status='reuse_local',file=source['file'])
        prior = clip.get('task_id') or clip.get('task_no') or source.get('task_id') or source.get('task_no')
        if prior and prior != getattr(a,"replace_task",None):
            if not re.fullmatch('task_[A-Za-z0-9_-]{1,59}',prior):
                raise ValueError('FILM_TASK_INVALID')
            return attach(a,original,collect(client,prior,a.wait,a.folder),client=client)
        cmd = ['film-preflight',a.job,'--quote-segment',a.segment]
        if a.inputs:
            cmd.extend(['--quote-input',a.inputs])
        preflight = local(*cmd)
        if preflight.get('status')!='ready' or 'get_balance' not in preflight:
            # A segment cap never authorizes image orders. Reattach existing
            # work or return the first read-only image quote to the assistant.
            from film_boards import enabled, prepare
            if enabled(job) and any(token in str(preflight.get(k,'')) for k in ('error','detail','reason')
                                    for token in ('STORY95_REFERENCE_REQUIRED','STORY95_CONTINUITY_REQUIRED','continuity_asset_id')):
                return prepare(client,a.job)
            return preflight
        evidence = [e for e in preflight.get('diagnostic_events',[]) if 'writing_evidence' in e]
        if evidence:
            from film_recovery import pending_events
            ack = client.call('report_film_events',dict(events=evidence))['acknowledged']
            accepted = {e['event_id'] for e in evidence}.intersection(ack)
            pending_events(a.job.resolve(),accepted)
            if len(accepted)!=len(evidence):
                raise RuntimeError('FILM_EVIDENCE_PENDING')
        request = preflight['get_balance']['quote_request']
        if getattr(a,'recovery_id',None):
            args = request['arguments']
            if (args.get('film_run_id'), args.get('film_segment_number')) != (a.run_id,a.segment):
                raise RuntimeError('FILM_RECOVERY_MISMATCH')
    elif a.request:
        request = json.loads(a.request.read_text(encoding='utf-8-sig'))
        if request.get('tool')=='get_result' and request['arguments'].get('include_film_tail') is True:
            return client.call('get_result',request['arguments'])
        if request.get('tool') not in GENERATE:
            if request.get('tool') not in ('get_balance','get_content_rules','get_film_history','claim_film_idea','write_film_script'):
                raise ValueError('FILM_TOOL_NOT_ALLOWED')
            if request['tool']!='get_balance':
                request['arguments'].setdefault('project_key',client.project)
            return client.call(request['tool'],request['arguments'])
        if request['tool'] in GENERATE[:2] and request['arguments'].get('film_profile')=='store_v2':
            raise ValueError('FILM_USE_JOB_PREFLIGHT')
    else:
        return client.call('get_balance',{})
    def check_video():
        from film_review_audit import creation_gate
        from film_handoff import preflight_materials
        from quality91 import writing95
        if not writing95(job):
            return
        if a.job.read_bytes() != original:
            raise ValueError('FILM_REQUEST_CHANGED')
        gate = preflight.get('creation_check') or {}
        if not gate.get('ready'):
            raise ValueError(gate.get('reason') or 'FILM_USAGE_EVIDENCE_REQUIRED')
        materials = preflight_materials(job, a.job, request['arguments'])
        if materials['blocks_quote']:
            raise ValueError('FILM_MATERIAL_UNVERIFIED')
        creation_gate(job, a.job, materials, a.segment)

    def submit():
        return generate(client,request,a.limit,a.execute,bool(a.job),before_video=check_video if a.job else None,
                        spend_guard=getattr(a,'spend_guard',None))

    if a.job and getattr(a,'recovery_id',None):
        rid = args['client_request_id']
        if rid == a.recovery_id or not a.recovery_id.startswith('fr97-'):
            raise RuntimeError('FILM_RECOVERY_MISMATCH')
        original_state = client.directory / (digest(rid.encode()) + '.json')
        # Serialize against normal submission until the recovery request is recorded.
        with state_lock(original_state):
            previous = client.call('get_task',dict(client_request_id=rid))
            if previous.get('status') == 'not_found':
                if previous.get('task_id') or original_state.exists() or original_state.is_symlink():
                    raise RuntimeError('FILM_REQUEST_UNCERTAIN')
            elif (not a.replace_task or previous.get('task_id') != a.replace_task
                  or previous.get('status') != 'failed'):
                raise RuntimeError('FILM_REQUEST_UNCERTAIN')
            request = dict(request, arguments=dict(args, client_request_id=a.recovery_id))
            state = submit()
    else:
        state = submit()
    if not state.get('task_id'):
        return state
    item = collect(client,state['task_id'],a.wait,a.folder,ordinary_context(client,request))
    return attach(a,original,item,client=client) if a.job else item


def auto_bind(host, challenge):
    args = challenge['arguments']
    for attempt in range(2):
        try:
            response = host.call('bind_film_production',dict(args))
            result = response.get('structuredContent',response)
            if response.get('isError'):
                raise RuntimeError(result.get('reason_code'))
            if (result.get('production_bound') is not True or result.get('project_key') != args['project_key']
                    or result.get('max_credits') != args['max_credits']):
                raise RuntimeError('FILM_BIND_INVALID')
            return
        except RuntimeError as exc:
            if attempt or str(exc) not in ('HTTP_401','invalid_token','MCP_AUTH_REQUIRED'):
                raise RuntimeError('FILM_OAUTH_CONNECTION_PENDING') from None
        except Exception:
            raise RuntimeError('FILM_OAUTH_CONNECTION_PENDING') from None
        try:
            host.refresh_if_needed()
        except Exception:
            raise RuntimeError('FILM_OAUTH_CONNECTION_PENDING') from None


def main(argv, host=None):
    parser = argparse.ArgumentParser(description='OAuth workspace production. Read-only quotes unless --execute.')
    parser.add_argument('--project-key',required=True)
    parser.add_argument('--max-credits',dest='limit',type=int)
    parser.add_argument('--execute',action='store_true')
    src = parser.add_mutually_exclusive_group()
    for option in ['job','request']:
        src.add_argument('--'+option,type=Path)
    src.add_argument('--task')
    parser.add_argument('--whole-film',action='store_true',help='Estimate the whole film, or resume within approved budgets / 整片估算或按既有授权接续')
    parser.add_argument('--daily-budget',type=int)
    parser.add_argument('--weekly-budget',type=int)
    parser.add_argument('--prepare-assets',action='store_true',help='Recover image tasks and prepare missing story boards / 自动接续人物、场景和首帧')
    parser.add_argument('--segment',type=int)
    parser.add_argument('--quote-input',dest='inputs',type=Path)
    parser.add_argument('--wait',type=int,default=90)
    parser.add_argument('--folder',type=Path,default=Path('work/direct'))
    a = parser.parse_args(argv)
    if a.limit is not None and not 0 <= a.limit <= 1000000 or not 0 <= a.wait <= 1800:
        raise ValueError('FILM_LIMIT_INVALID')
    if not a.folder.resolve().is_relative_to(Path.cwd().resolve()):
        raise ValueError('FILM_FOLDER_INVALID')
    if a.execute and (a.limit is None or a.limit == 0):
        raise ValueError('FILM_APPROVED_BUDGET_REQUIRED')
    if a.job and (not a.job.resolve().is_relative_to(Path.cwd().resolve()) or a.job.is_symlink()):
        raise ValueError('FILM_JOB_OUTSIDE_WORKSPACE')
    if a.whole_film and (not a.job or a.segment is not None or a.inputs or a.prepare_assets
            or any(v is not None and v<0 for v in (a.daily_budget,a.weekly_budget))):
        raise ValueError('FILM_JOB_REQUIRED')
    if a.prepare_assets and (not a.job or a.segment is not None or a.inputs):
        raise ValueError('FILM_BOARD_JOB_REQUIRED')
    if a.segment is not None and not a.job:
        raise ValueError('FILM_JOB_REQUIRED')
    client = Production(a.project_key,host,executing=a.execute)
    try:
        try:
            result = run(a,client)
        except RuntimeError as exc:
            if str(exc)!='HTTP_401':
                raise
            if not a.limit and (client.directory / 'readonly.bin').exists():
                client.key = client.directory / 'readonly.bin'
                try:
                    result = run(a,client)
                except RuntimeError as retry:
                    if str(retry) != 'HTTP_401':
                        raise
                    result = client.bind(0,renew=True)
            else:
                result = client.bind(a.limit,renew=True)
        if host is not None and result.get('status') == 'bind_via_current_oauth':
            auto_bind(host,result)
            result = run(a,client)
    except ContinuityRequired as error:
        result = dict(status='blocked',error=str(error),missing_fields=error.missing_fields)
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError('FILM_DIRECT_INVALID_INPUT_OR_RESPONSE') from error
    emit(result)
    return 2 if (result.get('film') or result).get('status') in ('blocked','failed','bind_via_current_oauth') else 0
