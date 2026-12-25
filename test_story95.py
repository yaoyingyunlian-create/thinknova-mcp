"""Synthetic, local-only contract fixtures; no real reviewer or customer data."""
import tempfile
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
        report.update(source='fixture inventory', coverage='latest_seven' if len(report['recent']) == 7 else 'complete_project',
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
        for change in (dict(store_shot=6, change_shot=7), dict(change_shot=4), dict(change_shot=True),
                       dict(mechanisms=['角色互换','角色互换！']), dict(area='河东')):
            with patch.dict(self.report['story95'], change):
                self.assertTrue(self.issues(), change)
        self.job['segments'][0]['storyboard'][2]['action'] = self.job['segments'][0]['storyboard'][0]['action']
        self.assertTrue(self.issues())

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

    def test_coverage(self):
        for change in (dict(coverage='unknown'), dict(source=''), dict(examples={}), dict(isolated=False)):
            with patch.dict(self.history, change):
                self.assertTrue(self.issues())
        row = self.history['examples']['soup']
        row['cause']['same'] = True
        self.assertFalse(self.issues())
        row['relationship']['same'] = True
        self.assertTrue(self.issues())

    def test_recent(self):
        rows = [dict(project_key='fixture', work_id=str(n), source='fixture',
                     cells={k: 'old '+k for k in cr.STORY_FIELDS}) for n in range(8)]
        cr.import_story_history(self.path, 'fixture', rows, authorization='test')
        with self.assertRaisesRegex(ValueError, 'HISTORY_CHANGED'):
            s.verify_history(self.path, self.job)
        self.compare()
        self.assertEqual(list(self.history['history']), list('1234567'))
        s.verify_history(self.path, self.job)
        row = self.history['history']['5']
        row['original'].update(cause='开胶', relationship='师徒')
        with self.assertRaisesRegex(ValueError, 'REWRITE'):
            s.verify_history(self.path, self.job)
        row['comparisons']['cause']['same'] = None
        self.assertTrue(self.issues())

    def test_missing_local_delivery(self):
        from automation import atomic
        atomic(self.path.with_name('history.json'), dict(history=[dict(work_id='not-imported')]))
        with self.assertRaisesRegex(ValueError, 'HISTORY_CHANGED'):
            s.verify_history(self.path, self.job)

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
