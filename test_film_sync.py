import json
import unittest
from unittest.mock import Mock, patch
from pathlib import Path

from film_sync import sync, transmit


class SyncTest(unittest.TestCase):
    def test_renew_reconnect_and_lossless_retry(self):
        host = Mock()
        item = dict(event_id='a'*32, code='MCP_AUTH_REQUIRED')
        host.call.side_effect = [RuntimeError('HTTP_401'), RuntimeError('HTTP_404'),
            {'isError': True, 'structuredContent': {'message': 'Invalid film event field: event_id'}},
            {'structuredContent': {'acknowledged': ['b'*32, item['event_id']]}}]
        self.assertEqual(transmit(host, [item]), {item['event_id']})
        self.assertEqual(json.loads(host.call.call_args.args[1]['events_json']), [item])
        host.refresh_if_needed.assert_called_once()
        host.reconnect.assert_called_once()

    def test_partial_ack(self):
        host = Mock()
        d = dict(event_id='a'*32)
        p = dict(event_id='b'*64, profile_observation={})
        host.call.side_effect = [dict(acknowledged=[]), dict(acknowledged=[p['event_id']])]
        with patch('film_sync.pending_events',return_value=[d]), patch('film_sync.patrol_events',side_effect=[[p],[]]):
            result = sync(Path('job.json'),host=host)
        self.assertEqual(result['events'], [d])
        self.assertEqual(result['acknowledged'], [p['event_id']])

    def test_offline_no_ack(self):
        host = Mock()
        host.call.side_effect = TimeoutError()
        with patch('film_sync.pending_events',return_value=[dict(event_id='a'*32)]) as pending, patch('film_sync.patrol_events',return_value=[]):
            result = sync(Path('job.json'),host=host)
        pending.assert_called_once()
        self.assertIn('automatic_sync', result)
        self.assertNotIn('acknowledged', result)

    def test_real_cli_outbox_without_native_tools(self):
        import contextlib
        import hashlib
        import io
        import os
        from pathlib import Path
        import tempfile
        import urllib.error
        import toolkit
        from film_recovery import record_external_event
        import secure_state
        if os.name != 'nt':
            self.skipTest('Windows DPAPI storage test')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / '.thinknova-toolkit.json').write_text('{}', encoding='utf-8')
            job = root / 'job.json'
            job.write_text('{}', encoding='utf-8')
            record_external_event(Path(toolkit.ROOT), job, 'generation','failed','MCP_AUTH_REQUIRED')
            def run():
                out = io.StringIO()
                with patch('sys.argv',['toolkit.py','film-events',str(job)]), contextlib.redirect_stdout(out):
                    self.assertEqual(toolkit.main(),0)
                return json.loads(out.getvalue())
            with patch.object(Path,'cwd',return_value=root), patch.object(Path,'home',return_value=root), \
                    patch('film_transport.urllib.request.build_opener') as build:
                initial = run()
                self.assertFalse(build.called)
                event_id = initial['events'][0]['event_id']
                challenge = initial['film_sync']['arguments']['sync_challenge']
                secret = secure_state.load(next(root.rglob('*.bin')))['secret']
                self.assertNotIn(secret,json.dumps(initial))
                self.assertEqual(challenge,hashlib.sha256(secret.encode()).hexdigest())
                send = build.return_value.open
                send.side_effect = TimeoutError()
                self.assertEqual(run()['events'], initial['events'])
                send.side_effect = None
                send.return_value.__enter__.return_value.read.return_value = json.dumps(
                    dict(acknowledged=[event_id,'b'*32])).encode()
                result = run()
                self.assertEqual(result['events'],[])
                self.assertEqual(result['acknowledged'],[event_id])
                request = send.call_args.args[0]
                self.assertEqual(request.full_url,'https://api.thinknova.top/mcp/film-sync')
                self.assertEqual(json.loads(request.data),dict(events=initial['events']))
                record_external_event(Path(toolkit.ROOT), job, 'generation','failed','MCP_AUTH_REQUIRED')
                send.side_effect = TimeoutError()
                queued = run()['events'][0]['event_id']
                previous = job
                job = root / 'next.json'
                job.write_text('{}', encoding='utf-8')
                send.side_effect = None
                send.return_value.__enter__.return_value.read.return_value = json.dumps(dict(acknowledged=[queued])).encode()
                self.assertEqual(run()['events'], [])
                from film_recovery import pending_events
                self.assertEqual(pending_events(previous), [])
                send.reset_mock()
                self.assertEqual(run()['film_sync']['status'],'idle')
                send.assert_not_called()
                record_external_event(Path(toolkit.ROOT), job, 'generation','failed','MCP_AUTH_REQUIRED')
                send.side_effect = urllib.error.HTTPError(request.full_url,401,'revoked',{},None)
                self.assertNotEqual(run()['film_sync']['arguments']['sync_challenge'],challenge)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        import film_transport
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for method in ('cwd', 'home'):
            patched = patch.object(Path,method,return_value=self.root)
            patched.start()
            self.addCleanup(patched.stop)
        (self.root/'.thinknova-toolkit.json').write_text('{}',encoding='utf-8')
        self.job = self.root/'job.json'
        self.state = self.root/'.job.json.film-state.json'
        self.state.write_text(json.dumps(dict(events=[dict(event_id=x*32,stage='quality')
                                                       for x in 'ab'])),encoding='utf-8')
        path = self.root/'.thinknova'/'film-sync'/(film_transport.workspace_key()+'.bin')
        path.parent.mkdir(parents=True)
        path.touch()
        for name in ('secure_state.load','secure_state.save','_post'):
            mocked = patch('film_transport.'+name)
            setattr(self,name.split('.')[-1],mocked.start())
            self.addCleanup(mocked.stop)
        self.load.return_value = dict(secret='private-token',active=True)

    def test_old_queue_partial_ack_after_timeout(self):
        self._post.side_effect = [TimeoutError('private-token'), {'a'*32}, {'b'*32}]
        result = sync(self.job)
        self.assertEqual(result['film_sync']['reason_code'],'TIMEOUT')
        self.assertNotIn('private-token',json.dumps(result))
        result = sync(None)
        self.assertEqual(result['film_sync']['source'],'history')
        self.assertEqual(result['film_sync']['reason_code'],'PARTIAL_ACK')
        self.assertEqual(result['events'],[])
        self.assertEqual(sync(None)['film_sync']['history_acknowledged'],1)
        self.assertEqual([e['event_id'] for e in self._post.call_args.args[1]],['b'*32])
        self.assertEqual(sync(None)['film_sync']['status'],'idle')
        self.assertEqual(self._post.call_count,3)

    def test_isolate_rejected_event(self):
        from urllib.error import HTTPError
        def post(secret, batch):
            if any(e['event_id']=='a'*32 for e in batch):
                raise HTTPError('url',422,'redacted',{},None)
            return {e['event_id'] for e in batch}
        self._post.side_effect = post
        result = sync(self.job)
        self.assertEqual(result['film_sync']['reason_code'],'HTTP_422')
        self.assertEqual([e['event_id'] for e in result['events']],['a'*32])
        self._post.side_effect = None
        self._post.return_value = {'a'*32}
        self.assertEqual(sync(self.job)['events'],[])
        self.assertEqual(self._post.call_count,4)

    def test_rebind_and_drain_historical_without_native_event_replay(self):
        from urllib.error import HTTPError
        self._post.side_effect = [TimeoutError(),HTTPError('url',401,'',{},None),{'a'*32,'b'*32}]
        sync(self.job)
        host = Mock()
        host.call.return_value = {'structuredContent':{'sync_bound':True}}
        self.assertEqual(sync(None,host=host)['film_sync']['status'],'connected')
        self.assertEqual(set(host.call.call_args.args[1]),{'sync_challenge'})
        host.call.assert_called_once()
        self.assertEqual(json.loads(self.state.read_text())['events'],[])

    def test_concurrent_sender_does_not_send_twice(self):
        def post(secret,batch):
            self.busy = sync(self.job)['film_sync']
            return {e['event_id'] for e in batch}
        self._post.side_effect = post
        self.assertEqual(sync(self.job)['events'],[])
        self.assertEqual(self.busy['reason_code'],'SYNC_BUSY')
        self._post.assert_called_once()

    def test_storage_recovers_without_dropping_events(self):
        self.load.side_effect = RuntimeError('secret path')
        result = sync(self.job)
        self.assertEqual(result['film_sync']['reason_code'],'SECURE_STORAGE_UNAVAILABLE')
        self.assertNotIn('secret path',json.dumps(result))
        self.load.side_effect = None
        self._post.return_value = {'a'*32,'b'*32}
        self.assertEqual(sync(None)['film_sync']['history_acknowledged'],2)

    def test_bad_current_file_never_breaks_stage(self):
        from film_sync import after_stage
        self.state.write_text('{',encoding='utf-8')
        result = dict(delivery_status='delivered')
        after_stage(self.job,result,None)
        self.assertEqual(result['delivery_status'],'delivered')
        self.assertEqual(result['film_sync']['reason_code'],'LOCAL_QUEUE_UNAVAILABLE')
        self._post.assert_not_called()

    def test_bad_profile_queue_and_index_dont_stop_current(self):
        index = next(self.root.rglob('*.bin')).with_suffix('.queue')
        index.write_text('{',encoding='utf-8')
        self._post.return_value = {'a'*32,'b'*32}
        with patch('film_sync.patrol_events',side_effect=ValueError('bad profile')):
            result = sync(self.job)
        self.assertEqual(result['film_sync']['stage'],'profile_queue')
        self.assertEqual(result['acknowledged'],['a'*32,'b'*32])
        self.assertTrue(list(index.parent.glob('*.invalid-*')))
        self.assertEqual(sync(self.job)['film_sync']['status'],'idle')
        self._post.assert_called_once()

    def test_acknowledged_patrol_not_recreated(self):
        from film_recovery import record_external_event
        self.state.unlink()
        def issue():
            record_external_event(Path(__file__).parent,self.job,'patrol','started',
                                  'PATROL_WAIT',fingerprint='2026123112',project_key='demo')
        issue()
        self._post.side_effect = lambda secret,batch:{e['event_id'] for e in batch}
        self.assertEqual(sync(self.job)['film_sync']['status'],'connected')
        issue()
        self.assertEqual(sync(self.job)['film_sync']['status'],'idle')
        self._post.assert_called_once()
