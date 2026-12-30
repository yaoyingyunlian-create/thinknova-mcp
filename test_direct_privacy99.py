import hashlib
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import film_direct as direct
import privacy91


class DirectPrivacy99(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / 'draft.json'
        self.edit = self.root / 'draft.direct.json'
        self.client = Mock(directory=self.root, project='shop')
        self.task = 'task_123'
        self.asset = 'asset_123'
        self.rules = dict(version=1, rules=[dict(role='guest', appearance='coat', restriction='no_front_face',
                                                original='no front face', source_reference='owner')])
        self.job = dict(project_key='shop', film_run_id='a'*32, quality_policy_revision='91',
                        privacy_requirements=self.rules, segments=[{}])
        self.clip = dict(file='video.mp4', task_id=self.task, asset_id=self.asset)
        self.source = self.root / self.clip['file']
        self.source.write_bytes(b'fixture')
        self.report = dict(status='pass', stage='video', task_id=self.task, asset_id=self.asset,
                           project_key='shop', film_run_id='a'*32, requirements_sha256=privacy91.digest(self.rules),
                           receipt_id='b'*48, expires_at=time.time()+600, review_source='managed_engine',
                           sampled_review=True, every_frame_verified=False,
                           source_sha256=hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.result = dict(status='succeeded', task_id=self.task, privacy_review=self.report,
                           assets=[dict(type='video', asset_id=self.asset, download_url='private')])
        self.client.call.return_value = self.result
        self.args = SimpleNamespace(job=self.path, segment=1, execute=True, limit=None, task=None, inputs=None,
                                    folder=self.root, wait=0, replace_task=None)

    def save(self):
        raw = json.dumps(self.job).encode()
        self.path.write_bytes(raw)
        return raw

    def test_collect_attach_and_reuse(self):
        raw = self.save()
        self.result['privacy_review'] = dict(self.report, assets=[self.report], blocks_delivery=False)
        with patch('film_direct.download', side_effect=lambda url,p,**kw: p.write_bytes(b'fixture')), \
                patch('film_direct.local') as render:
            item = direct.collect(self.client, self.task, 0, self.root)
            direct.attach(self.args, raw, item)
            render.assert_called_once_with('film', self.edit)
            self.assertEqual(direct.run(self.args, self.client)['status'], 'reuse_local')
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(json.loads(self.edit.read_bytes())['clips'][0]['privacy_review'], self.report)
        self.assertEqual([c.args[0] for c in self.client.call.call_args_list], ['get_task', 'get_result'])

    def test_missing_then_recheck_existing_edit(self):
        raw = self.save()
        with patch('film_direct.local') as render:
            result = direct.attach(self.args, raw, dict(self.clip, type='video', file=str(self.source)))
            self.assertEqual(result['error'], 'FILM_PRIVACY_REVIEW_REQUIRED')
            render.assert_not_called()
        self.assertIsNone(direct.refresh_privacy(self.client, self.edit))
        self.assertIsNone(direct.refresh_privacy(self.client, self.edit))
        self.client.call.assert_called_once_with('get_result', dict(task_id=self.task))
        self.assertEqual(self.path.read_bytes(), raw)

    def test_original_only_creates_sidecar_and_ignores_unordered(self):
        self.job['segments'] = [dict(file='video.mp4', task_no=self.task), {}]
        raw = self.save()
        self.assertIsNone(direct.refresh_privacy(self.client, self.path))
        self.assertEqual(self.path.read_bytes(), raw)
        saved = json.loads(self.edit.read_bytes())
        self.assertEqual(saved['clips'][0]['asset_id'], self.asset)
        self.assertEqual(privacy91.validate(saved, True, self.root)['error'], 'FILM_PRIVACY_TASK_UNBOUND')

    def test_mismatch_does_not_write_or_order(self):
        self.job['clips'] = [self.clip]
        raw = self.save()
        for change in (dict(task_id='task_other'), dict(assets=[]), dict(privacy_review=None),
                       dict(privacy_review=dict(self.report, blocks_delivery=True)),
                       dict(privacy_review=dict(self.report, status='fail')),
                       dict(privacy_review=dict(self.report, asset_id='asset_other')),
                       dict(privacy_review=dict(self.report, source_sha256='c'*64)),
                       dict(privacy_review=dict(self.report, film_run_id='d'*32)),
                       dict(privacy_review=dict(self.report, requirements_sha256='e'*64)),
                       dict(privacy_review=dict(self.report, project_key='different')),
                       dict(privacy_review=dict(self.report, expires_at=1))):
            self.client.call.return_value = dict(self.result, **change)
            self.assertTrue(direct.refresh_privacy(self.client, self.path))
            self.assertFalse(self.edit.exists())
            self.assertEqual(self.path.read_bytes(), raw)
        self.assertTrue(all(c.args[0] == 'get_result' for c in self.client.call.call_args_list))

    def test_refresh_conflict_preserves_newer_edit(self):
        self.job['clips'] = [self.clip]
        raw = self.save()
        _, saved = direct.edit_job(self.path, self.job)
        self.edit.write_text(json.dumps(saved), encoding='utf-8')
        newer = dict(saved, changed=True)
        def concurrent_read(*args):
            self.edit.write_text(json.dumps(newer), encoding='utf-8')
            return self.result
        self.client.call.side_effect = concurrent_read
        self.assertEqual(direct.refresh_privacy(self.client, self.edit), 'FILM_EDIT_CONFLICT')
        self.assertEqual(json.loads(self.edit.read_bytes()), newer)
        self.assertEqual(self.path.read_bytes(), raw)

    def test_expired_receipt_and_modified_file(self):
        self.job['clips'] = [dict(self.clip, privacy_review=dict(self.report, expires_at=1))]
        raw = self.save()
        self.assertIsNone(direct.refresh_privacy(self.client, self.path))
        self.source.write_bytes(b'changed')
        self.assertEqual(direct.refresh_privacy(self.client, self.edit), 'FILM_PRIVACY_SOURCE_CHANGED')
        self.assertEqual(self.path.read_bytes(), raw)

    def test_verified_replacement_uses_recovery_id(self):
        self.save()
        self.args.run_id = self.job['film_run_id']
        self.args.recovery_id = 'fr97-task_123-1'
        self.args.replace_task = self.task
        args = dict(client_request_id='original', film_segment_number=1, film_run_id=self.args.run_id)
        request = dict(tool='generate_video', arguments=args)
        self.client.call.return_value = dict(task_id=self.task, status='failed', credit_status='refunded')
        with patch('film_direct.local', return_value=dict(status='ready', get_balance=dict(quote_request=request))), \
                patch('film_direct.generate', return_value=dict(status='quoted')) as generate:
            direct.run(self.args, self.client)
            self.assertEqual(generate.call_args.args[1]['arguments']['client_request_id'], self.args.recovery_id)
        self.client.call.assert_called_once_with('get_task', dict(client_request_id='original'))

    def test_recovery_unknown_original_or_same_rid_never_orders(self):
        self.save()
        self.args.run_id = self.job['film_run_id']
        self.args.recovery_id = 'fr97-new-1'
        args = dict(client_request_id='original', film_segment_number=1, film_run_id=self.args.run_id,
                    project_key='shop')
        request = dict(tool='generate_video', arguments=args)
        self.client.call.return_value = dict(status='not_found')
        with patch('film_direct.local', return_value=dict(status='ready', get_balance=dict(quote_request=request))):
            for rid in (self.args.recovery_id, 'original'):
                signature = direct.digest(json.dumps(['generate_video', dict(args,client_request_id=rid)],
                                                      sort_keys=True,separators=(',',':')).encode())
                state = self.root / (direct.digest(rid.encode()) + '.json')
                state.write_text(json.dumps(dict(signature=signature,client_request_id=rid,estimated_credits=1)),
                                 encoding='utf-8')
                with self.assertRaisesRegex(RuntimeError, 'FILM_REQUEST_UNCERTAIN'):
                    direct.run(self.args, self.client)
        self.assertEqual([(c.args[0], c.args[1]['client_request_id']) for c in self.client.call.call_args_list],
                         [('get_task','original'), ('get_task',self.args.recovery_id), ('get_task','original')])


if __name__ == '__main__':
    unittest.main()
