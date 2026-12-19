import copy
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import toolkit
import film_review_audit as audit
import test_writing93_local as fixture


class AuditTests(unittest.TestCase):
    def test_review_required_is_actionable(self):
        with tempfile.TemporaryDirectory() as d:
            job = Path(d) / 'job.json'
            job.write_text('{}', encoding='utf-8')
            for flags in ([], ['--recheck']):
                output = io.StringIO()
                error = ValueError('FILM_SOURCE_REVIEW_93_REQUIRED: segment=2 check=audio_video_sync')
                with patch('sys.argv', ['toolkit.py', 'film', str(job), *flags]), patch.object(
                        toolkit, 'film_review', side_effect=error), contextlib.redirect_stdout(output):
                    self.assertNotEqual(toolkit.main(), 0)
                result = json.loads(output.getvalue())
                self.assertEqual(result['delivery_status'], 'review_required')
                self.assertIn('segment=2', result['review_reason'])
                self.assertEqual(result['command'][2], 'film-source-review')
                self.assertEqual(result['after_review'][-1], '--recheck')
                self.assertFalse(result['allow_delivery'] or result['creates_task'])

    def test_missing_directory(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / '今日脚本'
            output = io.StringIO()
            with patch('sys.argv', ['toolkit.py', 'film-events', str(folder / 'job.json')]), contextlib.redirect_stdout(output):
                self.assertEqual(toolkit.main(), 2)
            self.assertEqual(json.loads(output.getvalue())['missing_path'], str(folder))
            self.assertFalse(folder.exists())

    def test_read_only_and_first_segment(self):
        case = fixture.Writing93Tests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        old = copy.deepcopy(case.job)
        report = audit.audit(case.job)
        self.assertEqual(case.job, old)
        self.assertEqual(report['status'], 'review_required')
        self.assertIn('status', report['original_check'])
        self.assertFalse(report['allow_quote'])
        base = case.path.parent
        audit.check_first_segment(old, base)
        job = dict(old, writing_review_revision='95')
        with self.assertRaises(ValueError):
            audit.check_first_segment(job, base)
        path = base / 'segment-one.mp4'
        path.write_bytes(b'local fixture')
        job['first_segment_review'] = dict(film_run_id=job['film_run_id'], draft_sha256=report['draft_sha256'],
            segment=1, file=path.name, task_no='task_fixture', status='pass', observation='Observed product',
            sha256=audit.sha256(path))
        audit.check_first_segment(job, base)
        path.write_bytes(b'different fixture')
        with self.assertRaises(ValueError):
            audit.check_first_segment(job, base)
