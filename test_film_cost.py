import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import film_cost as cost


class FilmCostTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'cost.jsonl'

    def cli(self, *args):
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(cost.main(['--log', str(self.path), *args]), 0)
        return json.loads(output.getvalue())

    def test_stages(self):
        names = ['init', 'prepare-reference', 'film-writing', 'film-review-context',
                 'create_task', 'get_task', 'film', 'publication-preflight']
        for name in names:
            self.assertTrue(cost.record(self.path, name, 15, 120, 2 if name == 'film' else 0))
        result = self.cli()
        self.assertEqual(list(result['stages']), '安装 资料 编剧 审稿 生成 等待 拼片 质检'.split())
        for row in result['stages'].values():
            self.assertEqual(row['calls'], 1)
        total = result['total']
        self.assertEqual([total[k] for k in ('polls', 'elapsed_ms', 'output_bytes', 'failures')],
                         [1, 120, 960, 1])
        for field in ('actual_credits', 'codex_tokens', 'codex_requests', 'retries'):
            self.assertEqual(total[field], '未知')

    def test_increment_and_quota(self):
        cost.record(self.path, 'generate', 10, 28, 0)
        self.cli('--stage', '生成', '--actual-credits', '60', '--retries', '0',
                 '--quota-5h-before', '75.5', '--quota-week-before', '80')
        result = self.cli('--stage', '编剧', '--codex-requests', '2', '--codex-tokens', '901',
                          '--quota-5h-after', '65', '--quota-week-after', '0')
        self.assertEqual(result, self.cli())
        self.assertEqual(result['total']['calls'], 1)
        self.assertEqual(result['total']['actual_credits'], 60)
        self.assertEqual(result['total']['retries'], 0)
        self.assertEqual(result['stages']['编剧']['codex_tokens'], 901)
        self.assertEqual(result['total']['codex_requests'], 2)
        self.assertEqual(list(result['quota_remaining_pct'].values()), [75.5, 65, 80, 0])

    def test_missing_and_bad_inputs(self):
        self.assertEqual(self.cli()['total']['calls'], '未知')
        for args in [('--stage', '等待', '--calls', '-1'), ('--quota-week-after', '101'),
                     ('--quota-5h-before', 'nan'), ('--actual-credits', '10')]:
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                self.cli(*args)
        self.assertFalse(self.path.exists())

    def test_log_boundary(self):
        self.path.write_bytes(b'{}\ninvalid\n\xff\n')
        self.assertFalse(cost.record(self.path, 'film-cost-report', 3, 9, 0))
        self.assertTrue(cost.record(self.path, 'film --private secret', 3, 9, 0))
        self.assertNotIn('secret', self.path.read_text(encoding='utf-8', errors='replace'))
        self.assertEqual(self.cli()['invalid_lines'], 3)
        self.assertFalse(cost.record(self.path / 'invalid', 'film', 1, 0, 1))


if __name__ == '__main__':
    unittest.main()
