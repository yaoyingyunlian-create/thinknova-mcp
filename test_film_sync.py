import json
import unittest
from unittest.mock import Mock, patch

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
            result = sync(None,host=host)
        self.assertEqual(result['events'], [d])
        self.assertEqual(result['acknowledged'], [p['event_id']])

    def test_offline_no_ack(self):
        host = Mock()
        host.call.side_effect = TimeoutError()
        with patch('film_sync.pending_events',return_value=[dict(event_id='a'*32)]) as pending, patch('film_sync.patrol_events',return_value=[]):
            result = sync(None,host=host)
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
                send.side_effect = urllib.error.HTTPError(request.full_url,401,'revoked',{},None)
                self.assertNotEqual(run()['film_sync']['arguments']['sync_challenge'],challenge)
