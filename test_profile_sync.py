import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import film_sync
import film_transport
import toolkit


class Profiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for method in ('cwd', 'home'):
            m = patch.object(Path, method, return_value=self.root)
            m.start()
            self.addCleanup(m.stop)
        (self.root/'.thinknova-toolkit.json').write_text('{}', encoding='utf-8')
        self.key = self.root/'.thinknova'/'film-sync'/(film_transport.workspace_key()+'.bin')
        self.key.parent.mkdir(parents=True)
        self.key.touch()
        for method in ('secure_state.load', 'secure_state.save', '_post'):
            m = patch('film_transport.'+method)
            setattr(self, method.split('.')[-1], m.start())
            self.addCleanup(m.stop)
        self.load.return_value = dict(active=True, secret='private')
        self._post.side_effect = TimeoutError('sensitive')

    def cli(self, *args, host=None, code=0):
        out = io.StringIO()
        with patch.object(sys, 'argv', ['toolkit.py','social-profile',*args]), contextlib.redirect_stdout(out):
            self.assertEqual(toolkit.main(oauth_host=host), code, out.getvalue())
        self.assertNotIn('sensitive',out.getvalue())
        return json.loads(out.getvalue())

    def record(self, name='merchant', host=None):
        return self.cli('record','shop','tiktok',name,'https://tiktok.com/@'+name,host=host)

    def receipt(self, name, payload):
        self.assertEqual(name, 'report_film_publication')
        self.assertEqual(payload['action'], 'receipt')
        self.assertEqual(list(payload['data']), ['profile_observation'])
        row = payload['data']['profile_observation']
        return dict(structuredContent=dict(accepted=True, observed_at=row['observed_at'],
                    profile_key=hashlib.sha256(row['profile_url'].encode()).hexdigest()))

    def test_legacy_receipt_auto_ack(self):
        host = Mock()
        host.call.side_effect = self.receipt
        result = self.record(host=host)
        self.assertEqual((result['sync'],result['native_count'],result['remaining']), ('synced',1,0))
        self.cli('sync',host=host)
        host.call.assert_called_once()
        self._post.assert_not_called()

    def test_four_preserved_legacy_rows_partial_native_direct_only_remainder(self):
        for n in range(4):
            self.record('shop'+str(n))
        rows = self.cli('pending')['pending']
        first, *rest = [r['observation_id'] for r in rows]
        host = Mock()
        def native(name, payload):
            if host.call.call_count == 1:
                return self.receipt(name,payload)
            payload['data']['profile_observation']['observed_at'] = 'changed'
            return dict(isError=True, structuredContent=dict(reason_code='INVALID_MODEL_INPUT'))
        host.call.side_effect = native
        self._post.reset_mock()
        self._post.side_effect = [set(rest)]
        result = self.cli('sync',host=host)
        self.assertEqual(result['acknowledged'], sorted([first]+rest))
        self.assertEqual((result['native_count'],result['direct_count'],result['remaining']),(1,3,0))
        self.assertEqual(self._post.call_args.args[1], [
            dict(event_id=r['observation_id'],profile_observation=r['upload_report']['data']) for r in rows[1:]])
        film_sync.sync(None,host=host)
        self._post.assert_called_once()

    def test_no_ack_from_error_or_mismatched_receipt(self):
        host = Mock()
        host.call.return_value = dict(accepted=True,observed_at='wrong',profile_key='x')
        result = self.record(host=host)
        self.assertEqual(result['sync'],'queued')
        self.assertEqual(self.record()['observation_id'],result['observation_id'])
        self.assertEqual(self.cli('ack',result['observation_id'], code=2)['message'],'PUBLIC_PROFILE_ACK_UNCONFIRMED')
        self._post.side_effect = [set()]
        self.assertEqual(self.cli('sync',host=host)['remaining'],1)
        self.assertEqual(self.cli('pending')['pending'][0]['upload_report']['data']['observed_at'],result['observed_at'])

    def test_concurrent_patrol_partial_ack_and_retry(self):
        ids = [self.record(n)['observation_id'] for n in ('one','two')]
        def post(secret, batch):
            self.busy = film_sync.sync(None)
            return {ids[0]}
        self._post.side_effect = post
        self.assertEqual(self.cli('sync')['remaining'],1)
        self.assertEqual(self.busy['film_sync']['reason_code'],'SYNC_BUSY')
        self._post.side_effect = [{ids[1]}]
        self.assertEqual(self.cli('sync')['remaining'],0)
        self.assertEqual([r['event_id'] for r in self._post.call_args.args[1]], ids[1:])

    def test_confirmed_before_interrupted_cleanup_is_not_sent_again(self):
        row = self.record()
        queue = self.root/'.thinknova-publication'/'profile-outbox'
        file = queue/(row['observation_id']+'.json')
        original = file.read_bytes()
        self._post.side_effect = [{row['observation_id']}]
        self.assertEqual(self.cli('sync')['remaining'],0)
        file.write_bytes(original)
        self._post.reset_mock()
        self.assertEqual(self.cli('sync')['remaining'],0)
        self._post.assert_not_called()

    def test_unbound_cli_returns_automatic_oauth_instructions_and_preserves_row(self):
        self.key.unlink()
        result = self.record()
        self.assertEqual(result['remaining'],1)
        self.assertEqual(result['film_sync']['tool'],'report_film_events')
        self.assertEqual(result['film_sync']['then'],'repeat social-profile sync')
        self.assertEqual(list(result['film_sync']['arguments']),['sync_challenge'])
        self.assertEqual(self.cli('pending')['pending'][0]['observation_id'],result['observation_id'])

    def test_first_binding_without_paid_capability(self):
        self.key.unlink()
        self.save.side_effect = lambda path,state: path.touch()
        host = Mock()
        host.call.side_effect = [RuntimeError('connector failure'),dict(sync_bound=True)]
        self._post.side_effect = lambda secret,rows: {r['event_id'] for r in rows}
        result = self.record(host=host)
        self.assertEqual(result['sync'],'synced')
        tool,args = host.call.call_args.args
        self.assertEqual(tool,'report_film_events')
        self.assertEqual(list(args),['sync_challenge'])
        self._post.assert_called_once()
