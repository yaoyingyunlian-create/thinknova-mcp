import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import film_index


class FilmIndexTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / '客户'
        self.root.mkdir()

    def put(self, name, text):
        path = self.root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def cli(self, *args, code=0):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(film_index.main([str(self.root), *args]), code)
        return json.loads(out.getvalue())

    def test_selection(self):
        self.put('档案.md', '# 商品\n红茶\n# 卖点\n红茶清香\n# 案例\n小陈\n# 人物\n店主\n'
                         '# 禁令\n不谈价格\n第二条\n# 授权\n仅限内部')
        self.put('素材/图.jpg', 'binary')
        self.assertEqual(self.cli()['items'], [])
        result = self.cli('--category', '商品', '--category', '卖点', '--query', '清香', '--limit', '1')
        self.assertFalse(result['needs_review'])
        self.assertEqual(len(result['items']), 1)
        self.assertIn('清香', result['items'][0]['summary'])
        self.assertNotIn('小陈', str(result))
        self.assertEqual([r['content'] for r in result['required']], ['# 禁令\n不谈价格\n第二条', '# 授权\n仅限内部'])
        for tag in ('商品', '卖点', '案例', '人物', '素材'):
            self.assertEqual(len(self.cli('--category', tag)['items']), 1)
        self.assertEqual(len(self.cli('--query', '无匹配', '--limit', '0')['required']), 2)

    def test_incremental(self):
        path = self.put('商品/茶.txt', '旧茶')
        row = self.cli('--query', '旧茶')['items'][0]
        self.assertEqual(row['source'], '商品/茶.txt')
        self.assertEqual(row['mtime_ns'], path.stat().st_mtime_ns)
        with patch.object(Path, 'read_text', side_effect=AssertionError('unexpected reread')):
            self.assertEqual(self.cli()['stats']['updated'], 0)
        self.put('商品/茶.txt', '新款绿茶')
        changed = self.cli('--query', '旧茶')
        self.assertEqual(changed['stats']['updated'], 1)
        self.assertEqual(changed['items'], [])
        self.assertEqual(self.cli('--query', '绿茶')['items'][0]['content'], '新款绿茶')
        path.unlink()
        self.assertEqual(self.cli()['stats'], {'files': 0, 'updated': 0, 'removed': 1})

    def test_unverified(self):
        self.put('notes.txt', 'Do not use names')
        (self.root / '授权.txt').write_bytes(b'\xff')
        result = self.cli()
        self.assertTrue(result['needs_review'])
        self.assertEqual(result['missing_required'], ['授权'])
        self.assertEqual(result['unreadable'], ['授权.txt'])
        self.assertEqual(len(result['required']), 2)

    def test_nested_policy_and_paragraph_selection(self):
        self.put('资料.md', '# 禁令\n## 画面\n避开招牌\n# 商品\n苹果\n\n香蕉')
        result = self.cli('--query', '香蕉')
        self.assertEqual(result['items'][0]['content'], '香蕉')
        self.assertIn('避开招牌', str(result['required']))
        self.assertNotIn('苹果', str(result))

    def test_missing_root(self):
        self.root.rmdir()
        self.assertTrue(self.cli(code=2)['needs_review'])


if __name__ == '__main__':
    unittest.main()
