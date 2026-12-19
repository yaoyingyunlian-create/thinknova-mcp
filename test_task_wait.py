"""Offline device polling with virtual time, no account or network."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from automation import atomic
from automation_client import Client
from day_preparation import TaskWaiter, prepare_assets, submit_once


class WaitTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.client = Mock(spec=Client)
        self.client.lease = 'fixture'
        self.now = 0
        clock = self.enterContext(patch('day_preparation.time'))
        clock.time.side_effect = clock.monotonic.side_effect = lambda: self.now
        clock.sleep.side_effect = self.advance

    def advance(self, seconds):
        self.now += seconds

    def waiter(self):
        return TaskWaiter(self.client, self.root, atomic)

    def metrics(self):
        path = self.root / 'film-wait.jsonl'
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]

    def test_server_remaining_survives_timeout_restart_and_peer_queries(self):
        self.client.tool.side_effect = [
            {'tasks': [{'task_no': 'a', 'status': 'processing', 'poll_after_seconds': 60,
                        'retry_after_seconds': 1320}]},
            {'tasks': [{'task_no': 'b', 'status': 'succeeded'}]},
            {'tasks': [{'task_no': 'a', 'status': 'succeeded'}]}]
        self.assertIsNone(self.waiter().wait('a'))
        self.assertEqual(self.now, 900)
        self.assertEqual(self.waiter().delay('a'), 420)
        self.assertEqual(self.waiter().wait('b', ['a']), 'succeeded')
        self.assertEqual(self.client.tool.call_args.args[1], {'task_nos': ['b']})
        self.assertIsNone(self.waiter().wait('a', timeout=419))
        self.assertEqual(len(self.metrics()), 2)
        self.assertEqual(self.waiter().wait('a'), 'succeeded')
        self.assertEqual(self.now, 1320)
        self.assertEqual(len(self.metrics()), 3)

    def test_fallback_records_both_calls_and_actual_utf8_size(self):
        pending = {'status': 'queued', 'retry_after_seconds': 321, 'message': '排队中'}
        success = {'status': 'succeeded'}
        def tool(name, args):
            self.advance(0.25)
            if name == 'get_tasks_status':
                raise RuntimeError('AUTOMATION_TOOL_NOT_ALLOWED')
            return pending if self.now < 321 else success
        self.client.tool.side_effect = tool
        self.assertEqual(self.waiter().wait('a'), 'succeeded')
        self.assertEqual(self.now, 321.75)
        events = self.metrics()
        self.assertEqual([e['command'] for e in events], ['get-tasks-status', 'get-task', 'get-task'])
        self.assertEqual([e['elapsed_ms'] for e in events], [250] * 3)
        self.assertEqual([e['exit_code'] for e in events], [1, 0, 0])
        self.assertEqual([e['output_bytes'] for e in events],
                         [0] + [len(json.dumps(r, ensure_ascii=False).encode('utf-8')) for r in (pending, success)])
        self.assertNotIn('排队中', str(events))

    def test_batch_measurement_and_single_error(self):
        reply = {'tasks': [{'task_no': 'a', 'status': 'succeeded', 'message': '已完成'}]}
        self.client.tool.side_effect = [reply, RuntimeError('DEVICE_HTTP_403')]
        with self.assertRaisesRegex(RuntimeError, 'DEVICE_HTTP_403'):
            self.waiter().wait('a', detail=True)
        batch, single = self.metrics()
        self.assertEqual(batch['output_bytes'], len(json.dumps(reply, ensure_ascii=False).encode('utf-8')))
        self.assertEqual((batch['exit_code'], single['exit_code'], single['output_bytes']), (0, 1, 0))

    def test_same_timeline_halves_queries(self):
        def query(name, args):
            if name == 'get_task':
                return {'status': 'succeeded', 'shot_review': {'task_no': args['task_id']}}
            self.assertEqual(name, 'get_tasks_status')
            status = 'queued' if self.now < 90 else 'processing' if self.now < 270 else 'succeeded'
            return {'tasks': [{'task_no': n, 'status': status,
                               'poll_after_seconds': 45 if status == 'queued' else 60}
                              for n in reversed(args['task_nos'])]}
        self.client.tool.side_effect = query
        waiter = self.waiter()
        for number in ('a', 'b', 'c'):
            self.assertEqual(waiter.wait(number, ['b', 'c', 'b'], detail=True), 'succeeded')
            self.assertEqual(waiter.details[number]['shot_review']['task_no'], number)
        self.assertEqual(self.now, 270)
        self.assertEqual(self.client.tool.call_count, 9)
        self.assertEqual(self.client.tool.call_args_list[0].args[1]['task_nos'], ['a', 'b', 'c'])
        self.assertLessEqual(self.client.tool.call_count * 2, 3 * 15)
        for interval in (20, 10, 5):
            self.now = 0
            self.client.tool.reset_mock()
            self.assertEqual(self.waiter().wait('a', detail=interval == 20), 'succeeded')
            old = 1 + (270 + interval - 1) // interval
            self.assertEqual(self.client.tool.call_count, 7 if interval == 20 else 6)
            self.assertLessEqual(self.client.tool.call_count * 2, old)

    def test_recovery_not_rate_limit(self):
        w = self.waiter()
        w.record('img', dict(status='processing', poll_after_seconds=30))
        self.assertEqual(w.delay('img'), 30)
        w.record('img', dict(status='processing', next_action='poll',
                             poll_after_seconds=3587, retry_after_seconds=3587))
        self.assertEqual(w.delay('img'), 60)
        self.client.tool.return_value = {'tasks': [{'task_no':'img', 'status':'succeeded'}]}
        self.assertEqual(w.check_now('img')['status'], 'succeeded')
        self.assertEqual(self.client.tool.call_count, 1)
        self.client.tool.return_value = {'retry_after_seconds': 3587}
        w.query(['limit'])
        atomic(w.path, w.schedule)
        self.assertEqual(self.waiter().check_now('limit')['retry_after_seconds'], 3587)
        self.assertEqual(self.client.tool.call_count, 2)
        atomic(w.path, {'old': {'next': 3587, 'errors': 0}})
        self.assertEqual(self.waiter().delay('old'), 60)
        self.advance(50)
        self.assertEqual(self.waiter().delay('old'), 10)

    def test_restart_only_queries_due_tasks(self):
        self.client.tool.side_effect = [
            {'tasks': [{'task_no': 'b', 'status': 'processing', 'poll_after_seconds': 500},
                       {'task_no': 'a', 'status': 'queued', 'poll_after_seconds': 1}]},
            {'tasks': [{'task_no': 'a', 'status': 'succeeded'}]},
            {'tasks': [{'task_no': 'b', 'status': 'failed'}]}]
        self.assertIsNone(self.waiter().wait('a', ['b'], timeout=10))
        waiter = self.waiter()
        self.assertEqual(waiter.wait('a', ['b']), 'succeeded')
        self.assertEqual(self.now, 30)
        self.assertEqual(self.client.tool.call_args.args[1]['task_nos'], ['a'])
        self.assertEqual(waiter.wait('b'), 'failed')
        self.assertEqual(self.now, 90)

    def test_unknown_and_errors_do_not_create(self):
        self.client.tool.side_effect = [TimeoutError(), {'tasks': [{'task_no': 'other', 'status': 'succeeded'}]},
                                        {'tasks': [{'task_no': 'a', 'status': 'unknown'}]}]
        self.assertIsNone(self.waiter().wait('a'))
        self.assertEqual(self.now, 90)
        self.assertEqual(self.waiter().delay('a'), 120)
        self.assertEqual([c.args[0] for c in self.client.tool.call_args_list], ['get_tasks_status'] * 3)

    def test_old_service_and_auth_failure(self):
        self.client.tool.side_effect = [RuntimeError('MCP_TOOL_NOT_FOUND'), {'status': 'processing'},
                                        {'status': 'cancelled'}, RuntimeError('DEVICE_HTTP_403')]
        self.assertEqual(self.waiter().wait('a'), 'cancelled')
        self.assertEqual(self.now, 60)
        with self.assertRaisesRegex(RuntimeError, 'DEVICE_HTTP_403'):
            self.waiter().wait('b')
        self.assertEqual([c.args[0] for c in self.client.tool.call_args_list],
                         ['get_tasks_status', 'get_task', 'get_task', 'get_tasks_status'])

    def test_no_lease_no_batch(self):
        self.client.lease = ''
        self.client.tool.return_value = {'status': 'succeeded'}
        self.assertEqual(self.waiter().wait('a'), 'succeeded')
        self.client.tool.assert_called_once_with('get_task', {'task_id': 'a'})

    def test_pending_then_replay_same_input_only(self):
        args = {'client_request_id': 'unique', 'duration': 15}
        def submit(**changes):
            return submit_once(self.client, self.root, 'animate_image', dict(args, **changes), atomic)
        def remote(*a, **kw):
            with self.assertRaisesRegex(RuntimeError, 'TASK_SUBMISSION_UNCONFIRMED'):
                submit()
            return {'task_id': 'original'}
        self.client.tool.side_effect = remote
        self.assertEqual(submit(), submit())
        with self.assertRaisesRegex(RuntimeError, 'TASK_SUBMISSION_INPUT_CHANGED'):
            submit(duration=10)
        self.client.tool.assert_called_once()

    def test_lost_creation_response_blocks_replay(self):
        self.client.tool.side_effect = TimeoutError()
        args = {'client_request_id': 'one'}
        with self.assertRaises(TimeoutError):
            submit_once(self.client, self.root, 'animate_image', args, atomic)
        with self.assertRaisesRegex(RuntimeError, 'TASK_SUBMISSION_UNCONFIRMED'):
            submit_once(self.client, self.root, 'animate_image', args, atomic)
        self.client.tool.assert_called_once_with('animate_image', args, _retry=True)

    def test_preparation_resumes_two_remote_tasks_without_quote(self):
        plan = {'asset_preparation': [{'slot': 'slot_a'}, {'slot': 'slot_b'}]}
        steps = {'asset_task_slot_a': 'a', 'asset_task_slot_b': 'b',
                 'asset_cost_slot_a': '3', 'asset_cost_slot_b': '4'}
        self.client.tool.return_value = {'tasks': [{'task_no': n, 'status': 'succeeded'} for n in 'ba']}
        self.client.post.side_effect = [({'data': {'plan': {'asset_bindings': bindings}}}, {})
                                        for bindings in ({'slot_a': 'x'}, {'slot_a': 'x', 'slot_b': 'y'})]
        result = prepare_assets(self.client, {'run_no': 'sample', 'steps': steps}, plan,
                                self.root, 10, None, atomic)
        self.assertEqual(result['preparation_credits'], 7)
        self.client.tool.assert_called_once_with('get_tasks_status', {'task_nos': ['a', 'b']})


if __name__ == '__main__':
    unittest.main()
