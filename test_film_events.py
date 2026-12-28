import json
from pathlib import Path
import tempfile
import unittest

from film_events import failure_detail
from film_recovery import diagnose, pending_events, record_external_event


class FailureEvents(unittest.TestCase):
    def test_unmapped_closed_vocabulary_and_fallback(self):
        code = 'FILM_QUALITY_REVIEW_REQUIRED'
        report = dict(missing_fields=['quality91_review.fact_evidence.12: SECRET',
                                     'quality91_review.fact_evidence.SECRET', 'segments[5].SECRET',
                                     'knowledge_cardsSECRET', 'SECRET', {'SECRET': 1}])
        detail = failure_detail(code, {}, dict(quality91=dict(report, error=code)))
        self.assertEqual(detail['issues'], failure_detail(code, {})['issues'])
        self.assertEqual(detail['unmapped_count'], 6)
        self.assertEqual(detail['unmapped_fields'], ['quality91_review.fact_evidence', 'segments'])
        self.assertNotIn('SECRET', json.dumps(detail))
        self.assertNotIn('unmapped_count', failure_detail(code, {}))
        self.assertEqual(failure_detail(code, {}, dict(writing_fixes=['SECRET']))['unmapped_fields'], [])
        entries = ['story95.x', 'knowledge_cards.1', 'shop_profile.x', 'privacy_requirements.x',
                   'writing_checks.standards.x', 'quality91_review.action_evidence.x'] * 10
        capped = failure_detail(code, {}, dict(missing_fields=entries, writing_fixes=entries))
        self.assertEqual(capped['unmapped_count'], 100)
        self.assertEqual(len(capped['unmapped_fields']), 5)

    def test_bound_draft_missing_references_and_existing_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / '旧稿 2.json'
            journal = root / '.旧稿 2.json.film-state.json'
            run = 'a' * 32
            job = dict(film_run_id=run, segments=[dict(dialogue=['SECRET'], first_frame_asset_id='asset_a'),
                       dict(reference_asset_ids=['asset_b'], reference_roles=['cast']), {},
                       dict(reference_asset_ids=['asset_c'], reference_roles=['first_frame'])])
            path.write_text(json.dumps(job), encoding='utf-8')
            self.assertIsNone(diagnose(path)['resume_args'])
            journal.write_text(json.dumps(dict(run_id=run, events=[])), encoding='utf-8')
            report = diagnose(path)
            self.assertTrue(report['draft_present'])
            self.assertEqual(report['reporting_status'], 'unknown')
            self.assertEqual(report['missing_reference_segments'], [2, 3])
            self.assertEqual(report['resume_args'], ['film-preflight', str(path.resolve()), '--script-only'])
            job['segments'][2]['generation_quote'] = dict(task_no='task_123456789abc')
            path.write_text(json.dumps(job), encoding='utf-8')
            report = diagnose(path)
            self.assertEqual(report['task_nos'], ['task_123456789abc'])
            self.assertEqual(report['task_lookup_requests'], [
                dict(tool='get_tasks_status', arguments=dict(task_nos=['task_123456789abc']))])
            self.assertIsNone(report['resume_args'])
            self.assertEqual(report['recoverable_stage'], 'generation')
            self.assertNotIn('SECRET', json.dumps(report))

    def test_diagnose_cli_original_files_and_all_tasks(self):
        import os
        import subprocess
        import sys
        kit = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / '原稿.json'
            tasks = ['task_%012x' % i for i in range(12)]
            path.write_text(json.dumps(dict(task_nos=tasks + tasks)), encoding='utf-8')
            (root / 'DRAFT.txt').write_text('SECRET', encoding='utf-8')
            (root / '.原稿.json.before-writing-0123456789abcdef.json').write_text('{}', encoding='utf-8')
            before = {p.name:p.read_bytes() for p in root.iterdir()}
            result = subprocess.run([sys.executable, '-X', 'utf8', '-B', str(kit / 'toolkit.py'),
                                     'film-diagnose', str(path)], cwd=root, capture_output=True, check=True,
                                    env=dict(os.environ, THINKNOVA_DISPATCHED_TOOLKIT=str(kit)))
            report = json.loads(result.stdout)
            self.assertEqual(report['original_script'], 'candidate')
            self.assertTrue(report['draft_backup_present'])
            self.assertEqual([r['arguments']['task_nos'] for r in report['task_lookup_requests']],
                             [tasks[:10], tasks[10:]])
            self.assertIsNone(report['resume_args'])
            self.assertNotIn(b'SECRET', result.stdout)
            self.assertEqual(before, {p.name:p.read_bytes() for p in root.iterdir()})

    def test_real_handoff_read_only_and_changed_script(self):
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / 'job.json'
            script = root / '定稿.txt'
            script.write_text('SECRET', encoding='utf-8')
            run = 'b' * 32
            path.write_text(json.dumps(dict(film_run_id=run, project_key='shop', rules_version=2)), encoding='utf-8')
            (root / '.job.json.film-state.json').write_text(json.dumps(dict(run_id=run, events=[])), encoding='utf-8')
            cli = [sys.executable, '-X', 'utf8', '-B', str(Path(__file__).with_name('film_handoff.py').resolve())]
            subprocess.run(cli + ['film-handoff', str(path), '--script', script.name, '--stage', 'generation',
                                  '--spent-credits', '60', '--task-no', 'task_123456789abc'],
                           check=True, capture_output=True)
            before = {p.name:p.read_bytes() for p in root.iterdir() if p.is_file()}
            report = diagnose(path)
            self.assertEqual(report['original_script'], 'bound')
            self.assertEqual(report['recoverable_stage'], 'generation')
            self.assertEqual(report['task_nos'], ['task_123456789abc'])
            self.assertNotIn('SECRET', json.dumps(report))
            self.assertEqual(before, {p.name:p.read_bytes() for p in root.iterdir() if p.is_file()})
            self.assertEqual(report['resume_args'][0], 'film-resume')
            subprocess.run(cli + report['resume_args'], check=True, capture_output=True)
            script.write_text('CHANGED', encoding='utf-8')
            self.assertIsNone(diagnose(path)['resume_args'])
            self.assertEqual(diagnose(path)['handoff_status'], 'script_unverified')

    def test_diagnose_without_handoff_or_new_run(self):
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
            self.assertEqual(report['pending_event_count'], 1)
            self.assertEqual(report['pending_args'], ['film-events', str(path.resolve())])
            self.assertFalse(report['allow_create'])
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
            self.assertEqual(detail['unmapped_count'], 2)
            self.assertEqual(detail['unmapped_fields'], ['quality91_review.checks'])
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
