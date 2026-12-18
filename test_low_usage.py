"""Run the actual CLI after the workspace launcher boundary, offline."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from film_output import private_copy

ROOT = Path(__file__).resolve().parent


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)
        self.env = dict(os.environ, THINKNOVA_DISPATCHED_TOOLKIT=str(ROOT),
                        USERPROFILE=folder.name, HOME=folder.name)

    def invoke(self, *args, code=0):
        result = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT/'toolkit.py'), *args],
                                cwd=self.work, env=self.env, capture_output=True, encoding='utf-8', timeout=20)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def test_events_missing_directory_then_new_job(self):
        job = Path('今日脚本') / 'job.json'
        for flags in ([], ['--compact']):
            result = self.invoke('film-events', job, *flags, code=2)
            self.assertEqual(result['error'], 'FILM_JOB_DIRECTORY_MISSING')
            self.assertEqual(result['missing_path'], str(job.parent))
        folder = self.work / job.parent
        self.assertFalse(folder.exists())
        folder.mkdir()
        initial = self.invoke('film-events', job)
        self.assertEqual(initial['warning'], 'FILM_JOB_MISSING')
        self.assertEqual(initial['missing_path'], str(job))
        (self.work / job).write_text('{}', encoding='utf-8')
        current = self.invoke('film-events', job)
        self.assertNotIn('warning', current)
        self.assertEqual(current['run_id'], initial['run_id'])

    def test_stopped_draft_is_not_a_paid_recovery(self):
        from film_writing import prepare
        path = self.work / 'job.json'
        job = dict(project_key='tea', film_profile='store_v2', writing_rejected_drafts=['1'*64, '2'*64])
        path.write_text(json.dumps(job), encoding='utf-8')
        original = path.read_bytes()
        for result in (prepare(path), self.invoke('film-writing', path, code=2)):
            self.assertEqual(result['next_action'], 'stop_this_draft')
            self.assertIn('可以另写', result['warning'])
            self.assertNotIn('resume', result)
            self.assertFalse(result['creates_task'] or result['reserves_credits'])
        self.assertEqual(path.read_bytes(), original)
        job['task_no'] = 'task_123456789abc'
        path.write_text(json.dumps(job), encoding='utf-8')
        self.assertEqual(self.invoke('film-writing', path)['status'], 'resume_original')

    def test_private_summary(self):
        folder = self.work/'资料'
        folder.mkdir()
        (folder/'商品.md').write_text('产品：红茶' * 500 + '\n授权：仅门店使用', encoding='utf-8')
        args = ['film-index', folder, '--query', '红茶']
        full = self.invoke(*args)
        brief = self.invoke(*args, '--compact', '--metrics-file', 'daily.jsonl')
        self.assertTrue(brief['needs_review'])
        self.assertEqual(brief['missing_required_count'], 1)
        self.assertNotIn('红茶', str(brief))
        self.assertLess(len(json.dumps(brief)), len(json.dumps(full)) * .3)
        self.assertEqual(json.loads(Path(brief['details']).read_text(encoding='utf-8'))['required'],
                         full['required'])
        report = self.invoke('film-cost-report', '--log', 'daily.jsonl', '--quota-5h-before', '68',
                             '--quota-5h-after', '59', '--quota-week-before', '10', '--quota-week-after', '99')
        self.assertEqual(report['stages']['资料']['calls'], 1)
        self.assertEqual(report['used_percentage_points'], {'5h': 9, 'week': '未知'})
        self.assertNotIn('secret', str(private_copy({'token': 'secret', 'url': 'https://example.org/secret'})))

    def test_resume_only(self):
        job = self.work/'job.json'
        job.write_text('{"project_key":"tea","rules_version":4}', encoding='utf-8')
        (self.work/'draft.txt').write_text('确认稿', encoding='utf-8')
        run = self.invoke('film-events', job, '--compact')['run_id']
        saved = self.invoke('film-handoff', job, '--stage', 'generation', '--spent-credits', '120',
                            '--task-no', 'task_123456789abc', '--task-no', 'task_abcdef123456',
                            '--script', 'draft.txt')
        self.assertEqual(saved['run_id'], run)
        resumed = self.invoke('film-resume', job, '--rules-version', '4')
        self.assertEqual(resumed['next_action'], 'get_tasks_status')
        self.assertFalse(resumed['allow_create'])
        self.assertFalse(self.invoke('film-resume', job, '--rules-version', '5', code=2)['allow_create'])
