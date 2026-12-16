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
