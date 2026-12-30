import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import browser_receipt as br


class ReceiptSyncTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root/'.thinknova-toolkit.json').write_text('{}')
        self.path = self.root/'.thinknova-publication'/('a'*64)/('b'*64+'.json')
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps(dict(project_key='shop', local_date='2026-12-29',
            film_sha256='b'*64, revision=3, local_file='private.mp4',
            platforms=dict(youtube=dict(target_account='@shop', status='submitted')))))
        cwd = patch.object(Path, 'cwd', return_value=self.root)
        cwd.start()
        self.addCleanup(cwd.stop)
        factory = patch('film_direct.Production')
        self.client = factory.start().return_value
        self.addCleanup(factory.stop)
        self.client.key.exists.return_value = True
        self.host = Mock()
        self.ack = dict(accepted=True, revision=3, receipt_id='c'*64)
        self.client.call.return_value = self.ack

    def test_native_once(self):
        self.host.call.return_value = dict(structuredContent=self.ack)
        event = self.root/'event.json'
        event.write_text('{"status":"submitted"}')
        for _ in range(2):
            with redirect_stdout(io.StringIO()) as out:
                br.main(['record',str(self.path),'youtube',str(event)], host=self.host)
            self.assertNotIn('upload_report',json.loads(out.getvalue()))
        self.host.call.assert_called_once()
        self.client.call.assert_not_called()

    def test_adapter_mutation_replays_original(self):
        def native(name, args):
            args['data']['revision'] = '3'
            return dict(isError=True, structuredContent=dict(reason_code='BROWSER_PUBLICATION_INVALID'))
        self.host.call.side_effect = native
        self.assertEqual(br.sync_receipt(self.path,self.host),'direct')
        name, args = self.client.call.call_args.args
        self.assertEqual((name,args['action'],args['data']['revision']),('report_film_publication','receipt',3))
        self.assertNotIn('private.mp4',json.dumps(args))
        br.drain(self.root,self.host)
        self.client.call.assert_called_once()
        self.assertEqual(br.pending(self.root),[])

    def test_missing_ack_patrol_project_and_stale_reply(self):
        self.host.call.side_effect = TimeoutError()
        self.client.call.side_effect = [TimeoutError(),dict(self.ack,revision=2),dict(self.ack,revision='3'),self.ack]
        br.drain(self.root,self.host,'other')
        self.host.call.assert_not_called()
        for host in [self.host,None,None]:
            br.drain(self.root,host,'shop')
            self.assertEqual(len(br.pending(self.root)),1)
        br.drain(self.root)
        self.assertEqual(br.pending(self.root),[])
        self.assertEqual(self.client.call.call_count,4)

    def test_concurrent_new_revision_not_cleared(self):
        def native(*args):
            br.record(self.path,'youtube',dict(status='published',post_url='https://youtu.be/abcdef12345',
                                               published_at='2026-12-29T09:00:00Z'))
            return dict(self.ack,revision=5)
        self.host.call.side_effect = native
        br.drain(self.root,self.host)
        self.assertEqual(br.acknowledged_revision(self.path),3)
        self.assertEqual(br.pending(self.root)[0]['upload_report']['data']['revision'],4)
        self.client.call.return_value = dict(self.ack,revision=5)
        br.drain(self.root)
        self.assertEqual(br.acknowledged_revision(self.path),4)

    def test_expired_production_uses_separate_zero_binding(self):
        self.client.directory = self.root
        self.client.call.side_effect = [RuntimeError('HTTP_401'), self.ack]
        self.host.call.side_effect = [TimeoutError(),dict(production_bound=True,project_key='shop',max_credits=0)]
        self.client.bind.return_value = dict(arguments=dict(project_key='shop',max_credits=0))
        br.drain(self.root,self.host)
        self.assertEqual(self.client.key,self.root/'receipt.bin')
        self.client.bind.assert_called_once_with(0,renew=True)
        self.assertEqual(br.pending(self.root),[])

    def test_missing_native_and_binding_returns_only_challenge(self):
        self.client.directory = self.root
        self.client.key.exists.return_value = False
        self.client.project = 'shop'
        self.client.bind.return_value = dict(tool='bind_film_production',arguments=dict(max_credits=0))
        self.assertEqual(br.drain(self.root),[self.client.bind.return_value])
        self.assertEqual(len(br.pending(self.root)),1)
        self.client.call.assert_not_called()
