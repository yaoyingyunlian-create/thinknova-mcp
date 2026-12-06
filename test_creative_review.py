import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from creative_review import review


class ProductionReview(unittest.TestCase):
    def test_structure_weakening_hint_unknown_and_conflict_do_not_rewrite(self):
        rules = self.root / 'AGENTS.local.md'
        original = '三個劇情節點，由畫面推進。'
        rules.write_text(original, encoding='utf-8')
        result = review(self.path, self.job, '90')
        self.assertTrue(any(row['category'] == 'story' and row['provenance'] == 'unverified'
                            for row in result['local_candidates']))
        finding = dict(field='story', original=original, proposed='按官方故事结构待确认',
                       source='unknown', decision='pause_quote', evidence=['AGENTS.local.md:1'])
        result = review(self.path, self.job, '90', dict(fingerprint=result['fingerprint'], findings=[finding]))
        self.assertEqual(result['conflicts'], [finding])
        self.assertEqual(rules.read_text(encoding='utf-8'), original)
        self.assertEqual(review(self.path, self.job, '91')['conflicts'], [])

    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.root = Path(self.workspace.name)
        (self.root / '.thinknova-toolkit.json').write_text('{}')
        self.path = self.root / 'job.json'
        self.job = dict(project_key='shop', rules_version=3)

    def item(self, n):
        return dict(date='2026-12-04', work_id=str(n), locations=['A'+str(n),'Shop','B'],
                    customer_type='Guest'+str(n), opening_line='Hello'+str(n))

    def test_fingerprint_and_review_isolation(self):
        rules = self.root / 'AGENTS.local.md'
        rules.write_text('只能在洗头台拍', encoding='utf-8')
        a = review(self.path, self.job, '68')
        self.assertEqual(a['local_candidates'][0]['provenance'], 'unverified')
        r = dict(fingerprint=a['fingerprint'],findings=[])
        self.assertEqual(review(self.path,self.job,'68',r)['status'],'checked')
        self.assertEqual(review(self.path,dict(self.job,project_key='other'),'68')['status'],'review_due')
        self.assertEqual(review(self.path,self.job,'69')['status'],'review_due')
        self.assertEqual(review(self.path,dict(self.job,rules_version=4),'68')['status'],'review_due')
        rules.write_text('新规则', encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'STALE'):
            review(self.path,self.job,'68',r)

    def test_same_fingerprint_preserves_first_report(self):
        from unittest.mock import patch
        fingerprint = review(self.path, self.job, '68')['fingerprint']
        original = dict(fingerprint=fingerprint, findings=[], note='first')
        review(self.path, self.job, '68', original)
        files = list((self.root / '.thinknova').rglob('*.json'))
        self.assertEqual(len(files), 2)
        before = [file.read_bytes() for file in files]
        with patch('creative_review.atomic', side_effect=AssertionError('unexpected write')):
            repeat = dict(reversed(list(original.items())))
            self.assertEqual(review(self.path, self.job, '68', repeat)['status'], 'checked')
            with self.assertRaisesRegex(ValueError, 'FILM_CREATIVE_REPORT_CONFLICT'):
                review(self.path, self.job, '68', dict(original, note='second'))
        self.assertEqual(before, [file.read_bytes() for file in files])

    def test_unknown_or_single_reference_cannot_qualify_for_adjustment(self):
        signature = review(self.path,self.job,'68')['fingerprint']
        finding = dict(field='scene',original='fixed',proposed='vary',source='unknown',
                       decision='auto_adjust',evidence=['audit','source'])
        for change in ({}, dict(source='ai_summary',evidence=['same','same']),
                       dict(field='privacy',source='legacy_default')):
            with self.assertRaisesRegex(ValueError,'EVIDENCE_REQUIRED'):
                review(self.path,self.job,'68',dict(fingerprint=signature,findings=[dict(finding,**change)]))
        self.assertEqual(review(self.path,self.job,'68')['status'],'review_due')

    def test_deliveries_and_preflight(self):
        j = dict(self.job, creative_record=self.item(1))
        self.assertEqual(review(self.path,j,'68')['recent_deliveries'],[])
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _: review(self.path,j,'68',delivered=True), range(2)))
        self.assertEqual(len(review(self.path,j,'68')['recent_deliveries']),1)
        for n in range(2,10):
            review(self.path,dict(self.job,creative_record=self.item(n)),'68',delivered=True)
        review(self.path,j,'68',delivered=True)
        x = dict(self.item(10), opening_line='Ｈｅｌｌｏ ９！')
        out = review(self.path,dict(self.job,creative_record=x),'68')
        self.assertEqual([r['work_id'] for r in out['recent_deliveries']],list('3456789'))
        self.assertEqual(out['repeated'],[dict(field='opening_line',work_id='9')])
