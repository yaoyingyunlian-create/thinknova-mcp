import json
from pathlib import Path
import tempfile
import unittest

from film_events import failure_detail
from film_recovery import pending_events, record_external_event


class FailureEvents(unittest.TestCase):
    def test_diagnose_without_handoff_or_new_run(self):
        from film_recovery import diagnose
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / '旧稿 1.json'
            self.assertEqual(diagnose(path)['status'], 'unknown')
            self.assertFalse(list(root.iterdir()))
            path.write_text(json.dumps(dict(clips=[dict(file='1.mp4', task_no='task_123456789abc'),
                                                   dict(file='2.mp4')], prompt='SECRET')), encoding='utf-8')
            (root / '1.mp4').write_bytes(b'not proof of integrity')
            record_external_event(Path(__file__).parent, path, 'quality', 'failed', 'FILM_SOURCE_REVIEW_93_REQUIRED')
            before = {p.name:p.read_bytes() for p in root.iterdir()}
            report = diagnose(path)
            self.assertEqual(report['local_nonempty_segments'], [1])
            self.assertEqual(report['task_refs']['1'], 'task_123456789abc')
            self.assertEqual(report['last_pending_failure']['code'], 'FILM_SOURCE_REVIEW_93_REQUIRED')
            self.assertFalse(report['allow_delivery'])
            self.assertNotIn('SECRET', json.dumps(report))
            self.assertEqual(before, {p.name:p.read_bytes() for p in root.iterdir()})

    def test_checkpoint_without_generation(self):
        import os
        import subprocess
        import sys
        root = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'new job.json'
            env = dict(os.environ, THINKNOVA_DISPATCHED_TOOLKIT=str(root), PYTHONUTF8='1')
            cmd = [sys.executable, str(root / 'toolkit.py'), 'film-events', str(path),
                   '--project-key', 'shop', '--outcome', 'passed', '--checkpoint']
            for step in ('startup', 'startup', 'update', 'rules', 'quote'):
                subprocess.run(cmd + [step], cwd=folder, env=env, check=True, capture_output=True)
            rows = pending_events(path)
            self.assertEqual([r['code'] for r in rows],
                             ['FILM_STARTUP_PASSED','FILM_UPDATE_PASSED','FILM_RULES_PASSED','FILM_QUOTE_PASSED'])
            self.assertFalse(path.exists())
            self.assertTrue(all(r['project_key'] == 'shop' for r in rows))
            self.assertNotEqual(subprocess.run(cmd + ['delivery'], cwd=folder, env=env, capture_output=True).returncode, 0)

    def test_story95_redaction(self):
        detail = failure_detail('FILM_QUALITY_REVIEW_FAILED', {}, dict(
            writing_fixes=['story95.mechanisms: SECRET', 'story95.early_store_change: SECRET'],
            missing_fields=['STORY95_HISTORY_REQUIRED: SECRET', 'STORY95_REFERENCE_REQUIRED: SECRET']))
        self.assertEqual([issue['clause'] for issue in detail['issues']],
                         ['mechanisms', 'early_store_change', 'story95_history', 'story95_references'])
        self.assertNotIn('SECRET', json.dumps(detail))

    def test_replay_and_privacy(self):
        root = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(dir=root) as folder:
            job = Path(folder) / 'job.json'
            job.write_text(json.dumps(dict(project_key='shop', writing_review_revision='96',
                                           project_purpose='store_marketing', prompt='SECRET')), encoding='utf-8')
            report = dict(writing_fixes=['segments[0].dialogue[1]: SECRET', 'segments[1].dialogue[2]: SECRET',
                                         'quality91_review.checks.visible_usage_result: SECRET',
                                         'quality91_review.checks.SECRET: SECRET', '/home/SECRET'],
                          missing_fields=['writing_checks.standards.causal_chain: SECRET'])
            for _ in range(2):
                record_external_event(root, job, 'preflight', 'failed', 'FILM_QUALITY_REVIEW_FAILED',
                                      fingerprint='a' * 64, failure_report=report)
            event, = pending_events(job)
            self.assertNotIn('SECRET', json.dumps(event))
            self.assertEqual(event['project_key'], 'shop')
            self.assertEqual(event['toolkit_version'], json.loads((root / 'manifest.json').read_text(encoding='utf-8'))['version'])
            detail = event['failure_detail']
            self.assertEqual(detail['writing_review_revision'], '96')
            self.assertEqual(detail['project_purpose'], 'store_marketing')
            self.assertEqual([i['clause'] for i in detail['issues']], ['dialogue', 'visible_usage_result', 'causal_chain'])
            self.assertEqual(detail['issues'][0]['field_path'], 'segments[*].dialogue[*]')
            self.assertNotIn('failure_detail', pending_events(job, legacy=True)[0])
            self.assertEqual(pending_events(job, [event['event_id']]), [])

    def test_nested_preflight(self):
        code = 'FILM_QUALITY_REVIEW_FAILED'
        report = dict(quality91=dict(error=code, writing_fixes=[
            'segments[1].dialogue[2]: 重复对白，首次在 SECRET',
            'segments[2].dialogue[0]: 改成完整的一句话，不要断在半句'],
            missing_fields=['segments[3].dialogue[1]: 少于8个汉字，请填写 short_reason 说明短句必要性']))
        detail = failure_detail(code, {}, report)
        self.assertEqual([i['reason_code'] for i in detail['issues']],
                         ['DUPLICATE_LINE', 'INCOMPLETE_LINE', 'SHORT_REASON_MISSING'])
        self.assertNotIn('SECRET', json.dumps(detail))

    def test_unknown_and_bounds(self):
        self.assertEqual(failure_detail('UNKNOWN', {'project_purpose': 'SECRET', 'writing_review_revision': 'SECRET'}), {})
        self.assertEqual(failure_detail('FILM_DIALOGUE_CAPACITY', None)['issues'][0]['reason_code'], 'CAPACITY')
        fields = ['dialogue', 'storyboard', 'project_purpose', 'reference_asset_ids', 'knowledge_cards', 'closing_overlay']
        self.assertEqual(len(failure_detail('UNKNOWN', {}, {'missing_fields': fields})['issues']), 5)
