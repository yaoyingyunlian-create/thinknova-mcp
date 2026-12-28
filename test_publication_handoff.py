from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from automation import atomic
from browser_receipt import record
from file_integrity import sha256
from publication_handoff import reserve, schedule_requests
from toolkit import film_review


class PublicationHandoffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.video = self.root / 'film.mp4'
        self.video.write_bytes(b'synthetic')
        self.proof = Path(str(self.video) + '.film.json')
        self.digest = sha256(self.video)
        atomic(self.proof, {'machine_check': 'pass', 'sha256': self.digest, 'speech_status': 'checked'})
        self.package = self.root / 'review.json'
        atomic(self.package, {'video': str(self.video), 'sha256': self.digest, 'project_key': 'shop',
                              'platforms': {'youtube': {'title': 'One', 'target_account': '@right'}}})
        self.now = datetime(2026, 11, 22, 18, tzinfo=timezone.utc)
        self.plan = {'project_key': 'shop', 'local_date': '2026-11-22', 'targets': {
            'youtube': {'target_account': '@right', 'confirmed': True, 'due_at': '2026-11-22T17:20:00Z',
                        'window_ends_at': '2026-11-22T19:00:00Z',
                        'approval': {'scope': 'standing', 'first_film_reviewed': True,
                                     'requires_per_version_review': False, 'content_review_pending': False}}}}

    def test_run_binding_survives_receipt_replay(self):
        from browser_receipt import report, initialize, read
        run = 'c' * 32
        atomic(self.package, {**read(self.package), 'run_id': run})
        with patch('browser_receipt.check_media'):
            result = reserve(self.root, self.package, self.plan, 'youtube', '@right', now=self.now)
            receipt = Path(result['receipt'])
            self.assertEqual(result['upload_report']['data']['run_id'], run)
            current = record(receipt, 'youtube', {'status': 'published', 'post_url': 'https://youtu.be/ex',
                                                 'published_at': '2026-11-22T18:00:00Z'})
            payload = report(receipt, current)['upload_report']['data']
            self.assertEqual((payload['run_id'], payload['film_sha256']), (run, self.digest))
            with self.assertRaisesRegex(ValueError, 'RECEIPT_CONFLICT'):
                initialize(receipt, self.video, {**self.plan, 'targets': {'youtube': '@right'}, 'run_id': 'a' * 32})

    def test_cli_reports_missing_plan_and_missing_account_without_reserving(self):
        import json
        from contextlib import redirect_stdout
        from io import StringIO
        from toolkit import main

        path = self.root / 'publication-plan.json'
        args = ['toolkit.py', 'publication-handoff', str(self.root), str(path)]
        output = StringIO()
        with patch('sys.argv', args), redirect_stdout(output):
            self.assertEqual(main(), 2)
        self.assertEqual(json.loads(output.getvalue())['error'], 'PUBLICATION_PLAN_MISSING')
        del self.plan['targets']['youtube']['target_account']
        atomic(path, self.plan)
        output = StringIO()
        with patch('sys.argv', args), redirect_stdout(output):
            self.assertEqual(main(), 2)
        self.assertEqual(json.loads(output.getvalue())['field'], 'targets.youtube.target_account')
        self.assertFalse((self.root / '.thinknova-publication').exists())

    def test_first_review_replacement_and_time_window(self):
        self.assertEqual(schedule_requests(self.plan)[0]['data']['target_account'], '@right')
        approval = self.plan['targets']['youtube'].pop('approval')
        self.assertEqual(reserve(self.root, self.package, self.plan, 'youtube', '@right', now=self.now)['status'],
                         'awaiting_review')
        self.plan['targets']['youtube']['approval'] = approval
        self.assertEqual(reserve(self.root, self.package, self.plan, 'youtube', '@other', now=self.now)['status'],
                         'login_required')
        closing = datetime(2026, 11, 22, 19, tzinfo=timezone.utc)
        self.assertEqual(reserve(self.root, self.package, self.plan, 'youtube', '@right', now=closing)['status'],
                         'outside_window')
        self.video.write_bytes(b'replaced')
        self.assertEqual(reserve(self.root, self.package, self.plan, 'youtube', '@right', now=self.now)['status'],
                         'quality_blocked')

    def test_existing_deliverable_without_platform_copy_or_render(self):
        job = self.root / 'job.json'
        atomic(job, {'out': self.video.name, 'project_key': 'shop', 'platforms': {'youtube': {}}})
        atomic(self.root / '.job.json.film-state.json', {'run_id': 'a' * 32, 'events': []})
        with patch('film_recovery.render_film') as render, patch('toolkit.shutil.which', return_value=None):
            result = film_review(job, existing=True)
            self.assertEqual(result['delivery_status'], 'delivered')
            self.assertEqual(result['next_action'], 'deliver_film_and_add_publication_copy')
            self.assertEqual(result['sha256'], self.digest)
            self.assertEqual(result['run_id'], 'a' * 32)
            self.assertEqual(result['review_requirements']['copy_required_for'], ['youtube'])
            self.assertEqual(reserve(self.root, Path(result['review_package']), self.plan, 'youtube', '@right')['status'],
                             'copy_required')
            self.video.write_bytes(b'replaced')
            with self.assertRaisesRegex(ValueError, 'FILM_REVIEW'):
                film_review(job, existing=True)
            render.assert_not_called()

    def test_advisory_preserves_independent_review_and_authorization(self):
        from browser_receipt import read
        from quality_policy import unavailable_shot_advice
        review = dict(status='needs_review', code='FILM_REVIEW_ENGINE_NOT_CONFIGURED')
        clip = dict(shot_review=review, task_id='task_original')
        self.assertIsNone(unavailable_shot_advice(dict(clip, segment_review=review)))
        self.assertIsNone(unavailable_shot_advice(dict(shot_review=dict(review, status='fail'))))
        self.assertIsNone(unavailable_shot_advice(dict(shot_review=dict(review, code='FILM_REVIEW_INCONCLUSIVE'))))
        job = self.root / 'job.json'
        atomic(job, dict(out=self.video.name, project_key='shop', project_purpose='fiction', clips=[clip]))
        atomic(self.root / '.job.json.film-state.json', {'run_id': 'a' * 32, 'events': []})
        with patch('toolkit.shutil.which', return_value=None):
            result = film_review(job, existing=True)
        self.assertEqual(result['delivery_status'], 'delivered')
        self.assertEqual(result['review_requirements']['visual_review'], 'pending')
        self.assertFalse(result['shot_review_advice'][0]['blocks_publication'])
        atomic(self.package, dict(read(self.package), shot_review_advice=result['shot_review_advice']))
        approval = self.plan['targets']['youtube']['approval']
        approval['content_review_pending'] = True
        self.assertEqual(reserve(self.root, self.package, self.plan, 'youtube', '@right', now=self.now)['status'],
                         'awaiting_review')
        approval['content_review_pending'] = False
        with patch('browser_receipt.check_media'):
            self.assertEqual(reserve(self.root, self.package, self.plan, 'youtube', '@right', now=self.now)['status'],
                             'ready_to_publish')

    def test_uncertain_dialogue_warns_under_standing_authorization(self):
        atomic(self.proof, {'machine_check': 'pass', 'sha256': self.digest, 'speech_status': 'checked',
                            'warnings': [{'code': 'FILM_DIALOGUE_REVIEW_REQUIRED'}]})
        approval = self.plan['targets']['youtube']['approval']
        approval['requires_per_version_review'] = True
        result = reserve(self.root, self.package, self.plan, 'youtube', '@right', now=self.now)
        self.assertEqual(result['reason_code'], 'PUBLICATION_REVIEW_REQUIRED')

        approval['requires_per_version_review'] = False
        with patch('browser_receipt.check_media'):
            result = reserve(self.root, self.package, self.plan, 'youtube', '@right', now=self.now)
        self.assertEqual(result['status'], 'ready_to_publish')
        self.assertIn('SPEECH_VERIFICATION_PENDING', result['warnings'])

    def test_speech_warning_cannot_clear_a_failed_machine_check(self):
        atomic(self.proof, {'machine_check': 'fail', 'sha256': self.digest, 'speech_status': 'unknown'})
        result = reserve(self.root, self.package, self.plan, 'youtube', '@right', now=self.now)
        self.assertEqual(result['status'], 'quality_blocked')

    def test_unknown_is_reconciled_and_cannot_upload_twice(self):
        with patch('browser_receipt.check_media'):
            first = reserve(self.root, self.package, self.plan, 'youtube', '@right', now=self.now)
            self.assertEqual(first['status'], 'ready_to_publish')
            self.assertEqual(reserve(self.root, self.package, self.plan, 'youtube', '@right', now=self.now)['status'],
                             'submitted_unverified')
            retry = reserve(self.root, self.package, self.plan, 'youtube', '@right', verified_absent=True, now=self.now)
            self.assertTrue(retry['retried'])
            repeated = reserve(self.root, self.package, self.plan, 'youtube', '@right', verified_absent=True, now=self.now)
            self.assertEqual(repeated['status'], 'submitted_unverified')
            record(Path(retry['receipt']), 'youtube', {'status': 'published', 'post_url': 'https://youtu.be/abcdefghijk',
                   'published_at': '2026-11-22T18:00:00Z', 'portrait': True, 'sound': True, 'subject_visible': True})
            self.assertEqual(reserve(self.root, self.package, self.plan, 'youtube', '@right', now=self.now)['status'],
                             'published')
