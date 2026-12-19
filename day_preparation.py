"""Prepare run-scoped image slots with stable task IDs and the existing quote/budget chain."""
import hashlib
import json
import math
import re
import time
from pathlib import Path

import film_cost
from automation_client import Client
from local_state import state_lock


def submit_once(client, directory, tool, args, atomic):
    """A lost device response is not permission to repeat a paid call."""
    if not isinstance(client, Client):
        return client.tool(tool, args)
    key = hashlib.sha256(args['client_request_id'].encode('utf-8')).hexdigest()
    path = Path(directory) / ('.submission-' + key + '.json')
    fingerprint = hashlib.sha256(json.dumps([tool, args], sort_keys=True).encode('utf-8')).hexdigest()
    with state_lock(path):
        if path.exists():
            saved = json.loads(path.read_text(encoding='utf-8'))
            if not saved.get('task_id'):
                raise RuntimeError('TASK_SUBMISSION_UNCONFIRMED')
            if saved.pop('fingerprint', None) != fingerprint:
                raise RuntimeError('TASK_SUBMISSION_INPUT_CHANGED')
            return saved
        atomic(path, {'fingerprint': fingerprint})
    # Disable Client.tool's automatic network replay for this creation only.
    created = client.tool(tool, args, _retry=True)
    if not isinstance(created.get('task_id'), str) or not created['task_id']:
        raise RuntimeError('TASK_SUBMISSION_UNCONFIRMED')
    receipt = {k: created[k] for k in ('task_id', 'applied_reference_asset_ids') if k in created}
    atomic(path, dict(receipt, fingerprint=fingerprint))
    return created


class TaskWaiter:
    """Persist only scheduling hints. Success is never trusted across runs."""
    terminal = ('succeeded', 'failed', 'canceled', 'cancelled')

    def __init__(self, client, directory, atomic, *, recovery=False):
        self.client = client
        self.atomic = atomic
        self.metrics = Path(directory) / 'film-wait.jsonl'
        self.path = Path(directory) / ('.recovery-wait.json' if recovery else '.task-wait.json')
        self.schedule = json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {}
        # Older clients cached worker recovery timestamps without a reason.
        # Persist a bounded advisory deadline once, never a sliding wait.
        migrated = False
        for entry in self.schedule.values():
            if (set(entry) == {'next', 'errors'} and entry['errors'] == 0
                    and entry['next'] > time.time() + 90):
                entry.update(next=time.time() + 60, hard=False)
                migrated = True
        if migrated:
            self.atomic(self.path, self.schedule)
        self.done = {}
        self.details = {}
        self.batch = isinstance(client, Client) and bool(client.lease)

    def delay(self, number):
        return max(0, self.schedule.get(number, {}).get('next', 0) - time.time())

    def measured_query(self, command, args):
        started = time.monotonic()
        size, code = 0, 1
        try:
            reply = self.client.tool(command, args)
            size = len(json.dumps(reply, ensure_ascii=False).encode('utf-8'))
            code = 0
            return reply
        finally:
            elapsed = round((time.monotonic() - started) * 1000)
            film_cost.record(self.metrics, command, elapsed, size, code)

    def record(self, number, row):
        status = row.get('status')
        if status in self.terminal:
            self.done[number] = status
            self.schedule.pop(number, None)
            return
        queued = status in ('queued', 'pending', 'waiting', 'queueing')
        retry = row.get('retry_after_seconds')
        # Old get_tasks_status duplicated long worker backoff into both fields.
        legacy = (status == 'processing' and row.get('next_action') == 'poll'
                  and retry == row.get('poll_after_seconds') and not row.get('reason_code')
                  and not row.get('rate_limited') and not row.get('_server_limit'))
        hard = type(retry) in (int, float) and retry > 0 and math.isfinite(retry) and not legacy
        if hard:
            seconds, errors = retry, 0
        elif queued or status in ('processing', 'running', 'generating', 'rendering'):
            low, high, default = (30, 60, 45) if queued else (30, 90, 60)
            hint = row.get('poll_after_seconds')
            seconds = max(low, min(high, hint)) if type(hint) is int and not legacy else default
            errors = 0
        else:
            errors = min(3, self.schedule.get(number, {}).get('errors', 0) + 1)
            seconds = 30 * 2 ** (errors - 1)
        self.schedule[number] = {'next': time.time() + seconds, 'errors': errors, 'hard': hard}

    def check_now(self, number):
        """One owner-requested read, not a new polling loop or a paid submission."""
        if self.schedule.get(number, {}).get('hard') and self.delay(number):
            return {'status': 'rate_limited', 'retry_after_seconds': math.ceil(self.delay(number))}
        self.query([number])
        self.atomic(self.path, self.schedule)
        return {'status': self.done.get(number, 'pending_check'), 'poll_after_seconds': math.ceil(self.delay(number))}

    def query(self, numbers, detail=False):
        if self.batch and not detail:
            try:
                reply = self.measured_query('get_tasks_status', {'task_nos': numbers})
            except RuntimeError as exc:
                if str(exc) not in ('MCP_TOOL_NOT_FOUND', 'MCP_UNKNOWN_TOOL', 'UNKNOWN_TOOL',
                                    'TOOL_NOT_FOUND', 'METHOD_NOT_FOUND', 'MCP_TOOL_UNKNOWN', 'MCP_METHOD_NOT_FOUND',
                                    'MCP_REQUEST_FAILED', 'MCP_TOOL_FAILED', 'AUTOMATION_TOOL_NOT_ALLOWED'):
                    raise
                reply = None
            rows = reply.get('tasks') if isinstance(reply, dict) else None
            if rows is None and isinstance(reply, dict) and reply.get('retry_after_seconds'):
                rows = []
            if isinstance(rows, list):
                matched = {}
                for row in rows:
                    if isinstance(row, dict) and row.get('task_no') in numbers:
                        key = row['task_no']
                        matched[key] = row if key not in matched else {}
                for number in numbers:
                    row = matched.get(number, {})
                    if reply.get('retry_after_seconds'):
                        row = dict(row, retry_after_seconds=reply['retry_after_seconds'], _server_limit=True)
                    self.record(number, row)
                return
            self.batch = False
        number = numbers[0]
        row = self.measured_query('get_task', {'task_id': number})
        if not isinstance(row, dict) or row.get('task_no', number) != number or row.get('task_id', number) != number:
            row = {}
        if row.get('status') == 'succeeded':
            self.details[number] = row
        self.record(number, row)

    def wait(self, number, peers=(), timeout=900, *, detail=False):
        deadline = time.monotonic() + timeout
        while True:
            need_detail = detail and self.done.get(number) == 'succeeded' and number not in self.details
            if number in self.done and not need_detail:
                return self.done[number]
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            delay = self.delay(number)
            if delay:
                time.sleep(min(delay, remaining))
                continue
            due = [number]
            if self.batch and not need_detail:
                for peer in peers:
                    if peer and peer not in due and peer not in self.done and not self.delay(peer):
                        due.append(peer)
                        if len(due) == 10:
                            break
            if need_detail:
                self.done.pop(number)
            try:
                self.query(due, need_detail)
            except (OSError, RuntimeError, ValueError, KeyError) as exc:
                if isinstance(exc, RuntimeError) and not re.fullmatch(
                        r'DEVICE_HTTP_(408|429|5\d\d)|MCP_(REQUEST|TOOL)_FAILED|TIMEOUT|CONNECTION_CLOSED', str(exc)):
                    raise
                self.record(number, {})
            self.atomic(self.path, self.schedule)
            if self.schedule.get(number, {}).get('errors') == 3:
                return None


def prepare_assets(client, claim, plan, directory, budget, quote, atomic):
    from store_film import check_dialogue_capacity
    existing = claim.get('steps') or {}
    for index, segment in enumerate(plan.get('segments', [])):
        if not existing.get(f'task_{index}') and f'quote_credits_{index}' not in existing:
            check_dialogue_capacity(segment, index + 1, plan.get('speech_language'))
    state_file = Path(directory) / 'asset-preparation.json'
    graph = plan.get('asset_preparation') or []
    digest = hashlib.sha256(json.dumps(graph, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    state = json.loads(state_file.read_text(encoding='utf-8')) if state_file.exists() else {'graph': digest, 'steps': {}}
    if state['graph'] != digest:
        raise RuntimeError('DAY_PLAN_PREPARATION_CHANGED')
    steps = state['steps']
    bindings = dict(plan.get('asset_bindings') or {})
    remote_steps = dict(claim.get('steps') or {})
    waiter = TaskWaiter(client, directory, atomic)
    spent = 0

    def checkpoint():
        atomic(state_file, state)
        client.receipt(claim['run_no'], remote_steps)

    for position, item in enumerate(graph):
        slot = item['slot']
        if not re.fullmatch(r'slot_[a-z0-9_]{1,22}', slot):
            raise RuntimeError('DAY_PLAN_ASSET_SLOT_INVALID')
        current = steps.setdefault(slot, {})
        task_key, credit_key = 'asset_task_' + slot, 'asset_cost_' + slot
        if current.get('task') is None and remote_steps.get(task_key):
            current.update(task=remote_steps[task_key], credits=int(remote_steps[credit_key]))
        if slot not in bindings:
            args = current.get('arguments')
            if args is None and not current.get('task'):
                refs = [bindings.get(ref, ref) for ref in item['references']]
                if any(ref.startswith('slot_') for ref in refs):
                    raise RuntimeError('DAY_PLAN_ASSET_DEPENDENCY_MISSING')
                args = {'prompt': item['prompt'], 'ratio': item['ratio'], 'visual_subject': 'generic',
                        'client_request_id': claim['run_no'] + ':asset:' + slot,
                        'automation_run_id': claim['run_no'], 'project_key': plan['project_key']}
                if refs:
                    args['reference_asset_ids'] = refs
                tool = 'edit_image' if refs else 'generate_image'
                balance = client.tool('get_balance')
                if 'task' in current:
                    args['max_credits'] = int(current['credits'])
                else:
                    args = quote(client, tool, args, balance)
                    remaining_images = sum(int(step.get('estimated_credits', 0)) for step in graph[position + 1:])
                    forecast = args['max_credits'] + remaining_images + int(plan.get('minimum_video_credits', 0))
                    configuration, _ = client.post('/mcp/device/configuration', {})
                    remaining = (configuration.get('data') or {}).get('remaining_credits')
                    if type(remaining) is not int:
                        raise RuntimeError('DAY_PLAN_BUDGET_UNAVAILABLE')
                    if spent + forecast > budget or forecast > remaining:
                        raise RuntimeError('DAY_PLAN_OVER_BUDGET')
                    if forecast > int(balance.get('available_credits', 0)):
                        raise RuntimeError('DAY_PLAN_INSUFFICIENT_CREDITS')
                current.update(arguments=args, credits=args['max_credits'], tool=tool)
                checkpoint()
            if 'task' not in current:
                created = submit_once(client, directory, current['tool'], args, atomic)
                current['task'] = created['task_id']
                remote_steps[task_key] = current['task']
                remote_steps[credit_key] = str(current['credits'])
                checkpoint()
            peers = [steps.get(item['slot'], {}).get('task') or remote_steps.get('asset_task_' + item['slot'])
                     for item in graph[position + 1:] if item['slot'] not in bindings]
            status = waiter.wait(current['task'], peers)
            if status is None:
                client.receipt(claim['run_no'], remote_steps, 'pending', 'DAY_PLAN_ASSET_PENDING')
                raise RuntimeError('DAY_PLAN_ASSET_PENDING')
            if status != 'succeeded':
                raise RuntimeError('DAY_PLAN_ASSET_GENERATION_FAILED')
            response, _ = client.post('/mcp/device/day-plan/materialize', {
                'run_no': claim['run_no'], 'bindings': {slot: current['task']}})
            plan = response['data']['plan']
            bindings = dict(plan['asset_bindings'])
        spent += int(current.get('credits', remote_steps.get(credit_key, 0)))
    plan['preparation_credits'] = max(spent, int(plan.get('preparation_credits', 0)))
    claim['steps'] = remote_steps
    atomic(Path(directory) / 'prepared-day-plan.json', plan)
    return plan
