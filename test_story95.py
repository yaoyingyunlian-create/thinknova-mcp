"""Synthetic, local-only contract fixtures; no real reviewer or customer data."""
import tempfile
from datetime import date, timedelta
import unittest
from pathlib import Path
from unittest.mock import patch

import creative_review as cr
import quality91 as q
import story95 as s
import writing_evidence as events


class Story95Tests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'job.json'
        local = patch.object(cr, '_story_file', return_value=self.path.with_name('history.json'))
        local.start()
        self.addCleanup(local.stop)
        clips = [dict(duration_seconds=9, dialogue=[dict(speaker='甲', text='周六去河西补鞋吧')],
                      reference_asset_ids=['asset_frame', 'asset_a', 'asset_b', 'asset_shop'],
                      reference_roles=['first_frame', 'customer', 'staff', 'scene'],
                      storyboard=[dict(start_seconds=t, dialogue_indexes=[1] if not t else [],
                                       action=f'角色推门{i}步{t}') for t in (0, 2, 5, 7)])
                 for i in range(3)]
        self.job = j = dict(writing_policy_revision='92', writing_checks_revision='93', writing_review_revision='96',
                            writing_policy_digest='a'*64, film_run_id='b'*32, project_key='fixture',
                            film_form='genre', segments=clips, shop_profile=dict(city='河西'),
                            reversals=[dict(shot=i, result=str(i)) for i in (1, 3, 6, 9)],
                            continuity_asset_id='asset_a', story95_references=dict(
                                cast={'甲':'asset_a','乙':'asset_b'}, scene='asset_shop', limit=4),
                            writing_choice=dict(audience='甲', pain='开胶', scene='车站'),
                            writing_story=dict(product_resolution='补鞋', final_twist='鞋底要单买票'))
        q.bind_policy(j)
        self.assertTrue(s.enabled(j))
        self.report = j['quality91_review'] = dict(
            draft_sha256=q.draft_sha256(j),
            checks={k:dict(status='pass', evidence=['fixture '+k]) for k in s.SEMANTICS},
            story95=dict(mechanisms=['物品拟人','身份揭示'], store_shot=1, change_shot=3,
                         area='河西', area_source='fixture'))
        self.compare()

    def compare(self):
        report = s.history_template(self.path, self.job)['report_template']
        report.update(source='fixture inventory', coverage='recent_five_days',
                      reviewer='fixture', isolated=True, current=dict(cause='开胶', relationship='师徒', reversal='鞋底买票'))
        for row in report['history'].values():
            row.update(source='fixture archive', original=dict(cause='迷路', relationship='邻居', reversal='方向相反'))
        for row in [*report['examples'].values(), *(v['comparisons'] for v in report['history'].values())]:
            for k, item in row.items():
                item.update(same=False, reason='fixture '+k)
        self.history = self.report['story95_history'] = report

    def issues(self):
        missing, failed = [], []
        s.validate(self.job, self.report, missing, failed)
        return missing + failed

    def test_boundaries(self):
        self.assertEqual(self.issues(), [])
        for change in (dict(change_shot=True), dict(store_shot=8, change_shot=7),
                       dict(mechanisms=['角色互换','角色互换！'])):
            with patch.dict(self.report['story95'], change):
                self.assertFalse(self.issues(), change)
        self.job['segments'][-1]['dialogue'][0]['text'] = '去补鞋吧'
        self.report['story95'].pop('area')
        self.report['story95'].pop('area_source')
        self.report['story95'].pop('store_shot')
        self.report['story95'].pop('change_shot')
        self.compare()
        self.assertFalse(self.issues())
        for first, change in [(6, 7), (6, 12), (12, 12)]:
            with patch.dict(self.report['story95'], store_shot=first, change_shot=change):
                self.assertFalse(self.issues())
        with patch.dict(self.job['writing_story'], product_resolution=''):
            self.compare()
        self.compare()
        self.job['segments'][0]['storyboard'][2]['action'] = self.job['segments'][0]['storyboard'][0]['action']
        self.compare()
        self.assertFalse(self.issues())

    def test_actual_counts_without_required_turns(self):
        del self.job['reversals']
        del self.report['story95']
        self.report['checks'] = {}
        for twists, changes, expected in [([], [], (0, 0)), (['转折', ''], ['后果', None, '变化'], (1, 2))]:
            self.job['writing_story']['escalations'] = changes
            if twists:
                self.report['story95'] = dict(mechanisms=twists)
            self.report['draft_sha256'] = q.draft_sha256(self.job)
            self.compare()
            self.assertFalse(self.issues())
            receipt = s.summary(self.job)
            self.assertEqual((receipt['reversals'], receipt['escalations']), expected)

    def test_references(self):
        for change in (dict(limit=3), dict(limit=True), dict(cast={'甲':'asset_a','乙':'asset_a'})):
            with patch.dict(self.job['story95_references'], change), self.assertRaises(ValueError):
                s.continuity(self.job)
        clip = self.job['segments'][1]
        for field, value in (('reference_asset_ids', 'asset_other'), ('reference_roles', 'staff')):
            original = clip[field][1]
            clip[field][1] = value
            with self.assertRaises(ValueError):
                s.continuity(self.job)
            clip[field][1] = original
        clip['reference_asset_ids'][-1] = 'asset_other'
        with self.assertRaises(ValueError):
            s.continuity(self.job)

    def test_segment_cast(self):
        self.job['story95_references']['cast']['丙'] = 'asset_c'
        clip = self.job['segments'][1]
        clip['reference_asset_ids'].pop(2)
        clip['reference_roles'].pop(2)
        clip['appearing_cast'] = ['甲']
        s.continuity(self.job)
        for names in (['乙'], ['甲','乙'], ['甲','丁']):
            with patch.dict(clip, appearing_cast=names), self.assertRaises(ValueError):
                s.continuity(self.job)
        self.job['segments'][2]['reference_roles'][2] = 'customer'
        with self.assertRaises(ValueError):
            s.continuity(self.job)

    def test_coverage(self):
        with patch.dict(self.history, coverage='unknown', source=''):
            self.assertFalse(self.issues())
        for change in (dict(coverage='invalid'), dict(source=''), dict(examples={}), dict(isolated=False)):
            with patch.dict(self.history, change):
                self.assertTrue(self.issues())
        row = self.history['examples']['soup']
        row['cause']['same'] = True
        self.assertFalse(self.issues())
        row['relationship']['same'] = True
        self.assertFalse(self.issues())
        row['reversal']['same'] = True
        self.assertEqual(s.summary(self.job)['minimum_differences'], 0)
        result = cr.story_gate(self.path, self.job, finalize=True)
        self.assertIn(dict(group='examples', work_id='soup', differences=0), result['warnings'])

    def test_recent(self):
        rows = [dict(project_key='fixture', work_id=str(n), source='fixture',
                     cells={k: 'old '+k for k in cr.STORY_FIELDS}) for n in range(8)]
        cr.import_story_history(self.path, 'fixture', rows, authorization='test')
        with self.assertRaisesRegex(ValueError, 'HISTORY_CHANGED'):
            s.verify_history(self.path, self.job)
        self.compare()
        self.assertEqual(list(self.history['history']), list('34567'))
        s.verify_history(self.path, self.job)
        blank = s.history_template(self.path, self.job)['report_template']['history']
        with patch.dict(self.history, coverage='unknown', history=blank, source=''):
            s.verify_history(self.path, self.job)
            self.assertEqual(s.summary(self.job)['history_count'], 0)
            blank['5']['comparisons']['cause']['same'] = True
            with self.assertRaisesRegex(ValueError, 'HISTORY_SOURCE_REQUIRED'):
                s.verify_history(self.path, self.job)
        row = self.history['history']['5']
        row['original'].update(cause='开胶', relationship='师徒')
        s.verify_history(self.path, self.job)
        self.assertEqual(s.summary(self.job)['minimum_differences'], 1)
        row['comparisons']['cause']['same'] = None
        self.assertTrue(self.issues())

    def test_calendar_and_frozen_repeat(self):
        today = date.today()
        rows = [dict(project_key='fixture', work_id=str(i), source='fixture',
                     date=(today - timedelta(days=days)).isoformat(),
                     cells={k: 'old '+k for k in cr.STORY_FIELDS})
                for i, days in enumerate([9, 8, 7, 6, 5, 4, 3, 2, 1, 0, 0, 0, 0, -1])]
        self.assertEqual(cr._recent(rows[:7]), rows[2:7])
        cr.import_story_history(self.path, 'fixture', rows, authorization='test')
        self.compare()
        self.assertEqual(list(self.history['history']), [str(i) for i in range(5, 13)])
        summary = s.summary(self.job)
        self.assertEqual((len(summary), summary['revision'], summary['history_count']), (9, '96', 8))
        review = self.job['story_review'] = cr.story_gate(self.path, self.job)['report_template']
        review.update(reviewer='fixture', isolated=True)
        for row in review['comparisons'].values():
            for item in row.values():
                item.update(same=True, reason='same fixture')
        result = cr.story_gate(self.path, self.job, finalize=True)
        self.assertEqual(len(result['warnings']), 8)
        from film_writing import story_receipt
        self.job['story_receipt'] = story_receipt(self.job)
        s.verify_history(self.path, self.job)
        review['comparisons']['5']['role']['same'] = False
        with self.assertRaisesRegex(ValueError, 'STORY_REPORT_CHANGED'):
            s.verify_history(self.path, self.job)

    def test_missing_local_delivery(self):
        from automation import atomic
        atomic(self.path.with_name('history.json'), dict(history=[dict(work_id='not-imported')]))
        s.verify_history(self.path, self.job)
        result = cr.story_gate(self.path, self.job, finalize=True)
        self.assertEqual(result['history_status'], 'unverified')
        self.assertEqual(s.summary(self.job)['history_count'], 0)

    def test_unknown_and_unbound(self):
        key = next(iter(s.SEMANTICS))
        self.report['checks'][key]['status'] = 'unknown'
        self.assertIn('unknown', q.statuses(self.report['checks'], s.SEMANTICS, [], 'checks'))
        self.job['story95_references']['scene'] = 'asset_new'
        self.assertNotEqual(self.report['draft_sha256'], q.draft_sha256(self.job))
        with self.assertRaisesRegex(ValueError, 'HISTORY_UNVERIFIED'):
            s.verify_history(self.path, self.job)

    def test_scope_and_privacy(self):
        for change in (dict(event_promo=True), dict(story_narrative=True), dict(writing_review_revision='94')):
            self.assertFalse(s.enabled(dict(self.job, **change)))
        old = dict(self.job, writing_steps=['saved'])
        del old['story95_revision']
        q.bind_policy(old)
        self.assertFalse(s.enabled(old))
        self.assertNotIn('story95_history', q.review_context(self.job))
        self.assertTrue(set(s.SEMANTICS).issubset(q.checks(self.job)))
        self.assertIn('story95', q.review_template(self.job))

    def test_frozen_export(self):
        j = self.job
        cr.story_gate(self.path, j, finalize=True)
        from film_writing import story_receipt
        j['story_receipt'] = story_receipt(j)
        digest = q.draft_sha256(j)
        fields = [dict(c, toolkit_revision='a'*64, writing_draft_sha256=digest) for c in j['segments']]
        with patch.object(q, 'quote_fields', return_value=fields), patch.object(events, 'record_external_event') as emit:
            events.record_summary(self.path.parent, self.path, j, digest, {}, reviewed=True)
            proof = emit.call_args.kwargs['writing_evidence']['review96']['story95']
            self.assertEqual((proof['history_count'], proof['example_count']), (0, 6))
            self.assertNotIn('fixture', str(proof))
            self.assertRegex(proof['evidence_sha256'], '^[a-f0-9]{64}$')
            self.history['source'] = 'changed'
            with self.assertRaises(ValueError):
                events.record_summary(self.path.parent, self.path, j, digest, {}, reviewed=True)
            emit.assert_called_once()
