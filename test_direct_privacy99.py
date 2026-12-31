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

    def test_denied_download_refreshes_only_same_asset_once(self):
        fresh = 'https://api.thinknova.top/api/v1/assets/asset_123/media?new=1'
        self.result['assets'][0]['download_url'] = fresh
        with patch('film_direct.download', side_effect=[RuntimeError('DELIVERY_HTTP_403'), None]) as fetch:
            direct.download_original(self.client, self.task, self.asset, 'old', self.root / 'x.mp4')
            self.assertEqual([c.args[0] for c in fetch.call_args_list], ['old', fresh])
        self.client.call.assert_called_once_with('get_result', dict(task_id=self.task))
        for asset, error in [(self.asset, 'DELIVERY_HTTP_403'), ('asset_other', 'FILM_RESULT_MISMATCH')]:
            self.result['assets'][0]['asset_id'] = asset
            with patch('film_direct.download', side_effect=RuntimeError('DELIVERY_HTTP_403')) as fetch:
                with self.assertRaisesRegex(RuntimeError, error):
                    direct.download_original(self.client, self.task, self.asset, fresh, self.root / 'x.mp4')
                self.assertEqual(fetch.call_count, 1)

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
        for change in (dict(task_id='task_other'), dict(assets=[]), dict(status='processing'),
                       dict(project_key='other'), dict(film_run_id='c'*32),
                       dict(privacy_review=dict(self.report, blocks_delivery=True)),
                       dict(privacy_review=dict(self.report, status='fail')),
                       dict(privacy_review=dict(self.report, asset_id='asset_other')),
                       dict(privacy_review=dict(self.report, source_sha256='c'*64)),
                       dict(privacy_review=dict(self.report, film_run_id='d'*32)),
                       dict(privacy_review=dict(self.report, requirements_sha256='e'*64)),
                       dict(privacy_review=dict(self.report, project_key='different'))):
            self.client.call.return_value = dict(self.result, **change)
            self.assertTrue(direct.refresh_privacy(self.client, self.path))
            self.assertFalse(self.edit.exists())
            self.assertEqual(self.path.read_bytes(), raw)
        self.assertTrue(all(c.args[0] == 'get_result' for c in self.client.call.call_args_list))

    def test_missing_auto_review_and_reuse_original(self):
        self.job['clips'] = [self.clip, self.clip]
        self.job['segments'] = [{}, {}]
        raw = self.save()
        self.client.call.side_effect = [dict(self.result, privacy_review=None), {}, self.result]
        self.assertIsNone(direct.refresh_privacy(self.client, self.path))
        self.assertIsNone(direct.refresh_privacy(self.client, self.path))
        self.assertEqual([c.args[0] for c in self.client.call.call_args_list],
                         ['get_result', 'review_film_privacy', 'get_result'])
        self.assertEqual(self.client.call.call_args_list[1].args[1], dict(
            asset_id=self.asset, stage='video', project_key='shop', source_sha256=self.report['source_sha256'],
            film_run_id='a'*32, privacy_requirements=self.rules))
        self.assertEqual(self.path.read_bytes(), raw)
        for clip in json.loads(self.edit.read_bytes())['clips']:
            self.assertEqual(clip['privacy_review'], self.report)

    def test_disabled_engine_no_loop_then_same_edit_recovers(self):
        raw = self.save()
        missing = dict(self.result, privacy_review=dict(status='needs_review', blocks_delivery=True))
        self.client.call.side_effect = [missing, self.report, missing]
        with patch('film_direct.local') as render:
            item = dict(self.clip, type='video', file=str(self.source))
            blocked = direct.attach(self.args, raw, item, client=self.client)
            self.assertEqual(blocked['error'], 'FILM_PRIVACY_REVIEW_REQUIRED')
            render.assert_not_called()
        self.assertEqual(self.client.call.call_count, 3)
        saved = self.edit.read_bytes()
        self.assertNotIn(b'receipt_id', saved)
        code = 'MCP_PRIVACY_ENGINE_NOT_CONFIGURED'
        self.client.call.side_effect = [missing, RuntimeError(code)]
        self.assertEqual(direct.refresh_privacy(self.client, self.edit), code)
        self.client.call.side_effect = [missing, dict(reason_code=code)]
        self.assertEqual(direct.refresh_privacy(self.client, self.edit), code)
        self.assertEqual(self.edit.read_bytes(), saved)
        expired = dict(self.result, privacy_review=dict(self.report, expires_at=1))
        self.client.call.side_effect = [expired, {}, self.result]
        self.assertEqual(direct.run(self.args, self.client)['status'], 'reuse_local')
        self.assertEqual(self.path.read_bytes(), raw)

    def test_busy_defers_without_polling_or_reissuing(self):
        self.job['clips'] = [self.clip]
        self.save()
        missing = dict(self.result, privacy_review=None)
        busy = 'MCP_PRIVACY_REVIEW_BUSY'
        for reply in (RuntimeError(busy), dict(reason_code=busy), dict(privacy_review=dict(code=busy))):
            self.client.call.reset_mock()
            self.client.call.side_effect = [missing, reply]
            self.assertEqual(direct.refresh_privacy(self.client, self.path), busy)
            self.assertEqual([c.args[0] for c in self.client.call.call_args_list],
                             ['get_result', 'review_film_privacy'])
            self.assertFalse(self.edit.exists())
        self.client.call.side_effect = [self.result]
        self.assertIsNone(direct.refresh_privacy(self.client, self.path))

    def test_wrong_original_hash_stops_before_review(self):
        self.job['clips'] = [self.clip]
        self.save()
        self.client.call.return_value = dict(self.result, privacy_review=None,
            assets=[dict(self.result['assets'][0], source_sha256='c'*64)])
        self.assertEqual(direct.refresh_privacy(self.client, self.path), 'FILM_PRIVACY_SOURCE_CHANGED')
        self.client.call.assert_called_once_with('get_result', dict(task_id=self.task))
        self.assertFalse(self.edit.exists())

    def test_review_rejects_swapped_result_and_denied_original(self):
        self.job['clips'] = [self.clip]
        self.save()
        missing = dict(self.result, privacy_review=None)
        for change in (dict(assets=[]), dict(project_key='other'), dict(task_id='task_other'),
                       dict(privacy_review=dict(self.report, source_sha256='d'*64))):
            self.client.call.side_effect = [missing, self.report, dict(self.result, **change)]
            self.assertTrue(direct.refresh_privacy(self.client, self.path))
            self.assertFalse(self.edit.exists())
        self.client.call.reset_mock()
        self.client.call.side_effect = RuntimeError('HTTP_403')
        self.assertTrue(direct.refresh_privacy(self.client, self.path))
        self.client.call.assert_called_once_with('get_result', dict(task_id=self.task))

    def test_zero_renewal_preserves_production_and_receipt(self):
        from contextlib import chdir
        (self.root/'.thinknova-toolkit.json').write_bytes(b'{}')
        with chdir(self.root), patch.object(Path, 'home', return_value=self.root), \
                patch('film_direct.secure_state.save', side_effect=lambda p,d: p.write_bytes(json.dumps(d).encode())), \
                patch('film_direct.secure_state.load', side_effect=lambda p: json.loads(p.read_bytes())):
            production = direct.Production('shop')
            production.bind(120)
            original = production.key.read_bytes()
            browser = direct.Production('shop')
            browser.key = browser.directory/'receipt.bin'
            browser.bind(0, renew=True)
            receipt = browser.key.read_bytes()
            host = Mock()
            host.call.return_value = dict(production_bound=True, project_key='shop', max_credits=0)
            with patch('film_direct.run', side_effect=[RuntimeError('HTTP_401'), dict(status='ready')]) as run, \
                    patch('film_direct.emit'):
                self.assertEqual(direct.main(['--project-key', 'shop'], host), 0)
                self.assertEqual(run.call_args.args[1].key, production.directory/'readonly.bin')
            host.call.assert_called_once()
            self.assertEqual(host.call.call_args.args[1]['max_credits'], 0)
            self.assertEqual(production.key.read_bytes(), original)
            self.assertEqual(browser.key.read_bytes(), receipt)
            self.assertEqual(browser.key.name, 'receipt.bin')
            with patch('film_direct.run', side_effect=[RuntimeError('HTTP_401'), dict(status='ready')]), \
                    patch('film_direct.emit'):
                self.assertEqual(direct.main(['--project-key', 'shop']), 0)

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
