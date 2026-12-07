import copy
import hashlib
import tempfile
import time
import unittest
from pathlib import Path

from privacy91 import digest, normalize, validate


class PrivacyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.file = self.root / 'source.mp4'
        self.file.write_bytes(b'isolated binding fixture, not a decoded video')
        self.requirements = dict(version=1, rules=[dict(role='顾客', appearance='灰色上衣背影',
            restriction='no_identifiable_face', original='不拍顾客的脸', source_reference='owner:original-1')])
        self.report = dict(status='pass', stage='video', review_source='managed_engine', task_id='task_fixture',
            film_run_id='a' * 32, project_key='fixture', asset_id='asset_fixture',
            requirements_sha256=digest(self.requirements), receipt_id='b' * 48, expires_at=time.time()+60,
            sampled_review=True, every_frame_verified=False,
            source_sha256=hashlib.sha256(self.file.read_bytes()).hexdigest())
        self.job = dict(quality_policy_revision='91', film_run_id='a' * 32, project_key='fixture',
            privacy_requirements=self.requirements,
            clips=[dict(file='source.mp4', task_id='task_fixture', asset_id='asset_fixture', privacy_review=self.report)])

    def tearDown(self):
        self.temp.cleanup()

    def test_legacy_and_no_restriction(self):
        self.assertIsNone(validate(dict(quality_policy_revision='90')))
        self.assertIsNone(validate(dict(quality_policy_revision='91')))

    def test_mapping_is_required_not_guessed(self):
        self.assertEqual(validate(dict(quality_policy_revision='91', prohibitions='不拍顾客正脸'))['status'], 'blocked')
        self.assertEqual(validate(dict(quality_policy_revision='91', privacy_review_required=True))['status'], 'blocked')

    def test_original_restrictions_cannot_skip_typed_mapping_in_eight_languages(self):
        originals = ('不拍顾客正脸', 'No customer face', 'Jangan tunjuk muka', '顔は禁止',
                     '얼굴 금지', 'không lộ mặt', 'ไม่เห็นหน้า', 'no mostrar rostro')
        for original in originals:
            job = dict(quality_policy_revision='91', restrictions=[dict(original=original, speaker='owner',
                       date='2026-12-07', source='owner-original')])
            self.assertEqual(validate(job)['error'], 'FILM_PRIVACY_REQUIREMENTS_UNMAPPED')

    def test_draft_does_not_fabricate_media_pass(self):
        result = validate(self.job)
        self.assertTrue(result['first_frame_review_required'])
        self.assertNotIn('source_binding_checked', result)

    def test_bound_download_and_changed_bytes(self):
        result = validate(self.job, media=True, base=self.root)
        self.assertEqual(result['status'], 'ready')
        self.assertFalse(result['every_frame_verified'])
        self.assertIn('authenticated_get_result', result['receipt_authenticity'])
        self.file.write_bytes(b'changed')
        self.assertEqual(validate(self.job, media=True, base=self.root)['error'], 'FILM_PRIVACY_SOURCE_CHANGED')

    def test_every_report_field_is_bound(self):
        for key, value in dict(status='needs_review', stage='first_frame', review_source='assistant', task_id='task_other',
            project_key='other', film_run_id='c'*32, asset_id='asset_other', requirements_sha256='0'*64,
            receipt_id=True, expires_at=True, sampled_review=False, every_frame_verified=True).items():
            with self.subTest(field=key):
                bad = copy.deepcopy(self.job)
                bad['clips'][0]['privacy_review'][key] = value
                self.assertEqual(validate(bad, media=True, base=self.root)['status'], 'blocked')

    def test_all_segments_need_reports(self):
        self.job['clips'].append(dict(file='source.mp4', task_id='task_second'))
        self.assertEqual(validate(self.job, media=True, base=self.root)['segment'], 2)

    def test_changed_constraint_and_expired_report(self):
        self.requirements['rules'][0]['appearance'] = 'blue shirt'
        self.assertEqual(validate(self.job, media=True, base=self.root)['status'], 'blocked')
        self.report['requirements_sha256'] = digest(self.requirements)
        self.report['expires_at'] = time.time()-1
        self.assertEqual(validate(self.job, media=True, base=self.root)['status'], 'blocked')

    def test_missing_file_and_malformed_constraints(self):
        self.file.unlink()
        self.assertEqual(validate(self.job, media=True, base=self.root)['error'], 'FILM_PRIVACY_SOURCE_UNAVAILABLE')
        for raw in (None, [], dict(version=True, rules=[]), dict(version=1, rules=[])):
            with self.assertRaises(ValueError): normalize(raw)

    def test_unicode_and_object_order(self):
        reordered = {'rules': [dict(reversed(list(self.requirements['rules'][0].items())))], 'version': 1}
        self.assertEqual(digest(reordered), digest(self.requirements))
        for language in ('zh', 'en', 'ms', 'ja', 'ko', 'vi', 'th', 'es'):
            item = copy.deepcopy(self.requirements)
            item['rules'][0]['original'] = language + ' 原文😀'
            self.assertEqual(len(digest(item)), 64)
        item['rules'][0]['role'] = 'hidden\u200b'
        with self.assertRaises(ValueError): normalize(item)


if __name__ == '__main__':
    unittest.main()
