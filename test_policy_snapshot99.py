import unittest

import film_writing as writing
import references97
import test_film_boards as boards
import test_writing92 as fixtures
from automation import atomic
from draft_recovery97 import read


class HistoricalPolicy(unittest.TestCase):
    def setUp(self):
        case = fixtures.Writing92Tests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.path, self.file, self.run = case.path, case.sidecar, case.run_id
        self.job = dict(project_key='fixture', film_run_id=self.run, writing_policy_revision='92',
                        writing_policy_digest='b'*64, rules_version=7)
        self.rules = dict(project_key='fixture', source='get_content_rules', version=7,
                          writing_policy_revision='92', writing_policy_digest='b'*64)
        atomic(self.path, self.job)

    def test_layouts_preserved(self):
        for source in (dict(run_id=self.run, snapshot=self.rules),
                       dict(self.rules, film_run_id=self.run),
                       dict(film_run_id=self.run, snapshot=self.rules)):
            atomic(self.file, source)
            writing.bind_snapshot(self.path, self.job)
            self.assertEqual(read(self.file), source)
            self.assertEqual(read(self.path), self.job)

    def test_old_checklist_requires_matching_full_response(self):
        atomic(self.file, dict(run_id=self.run, snapshot=dict(project_key='fixture',
                               source='get_content_rules', version=7, items=[])))
        embedded = dict(self.rules, recovery=dict(run_id=self.run, project_key='fixture'),
                        effective_rules=dict(prohibitions=['no logo']))
        job = dict(self.job, content_rules=embedded)
        writing.bind_snapshot(self.path, job)
        self.assertEqual(job['content_rules']['effective_rules']['prohibitions'], ['no logo'])
        for bad in (self.job, dict(job, content_rules=dict(embedded, version=6)),
                    dict(job, content_rules=dict(embedded, film_run_id='0'*32))):
            with self.assertRaisesRegex(ValueError, 'WRITING_POLICY'):
                writing.bind_snapshot(self.path, bad)

    def test_conflicts_never_rebind(self):
        for change in (dict(project_key='other'), dict(film_run_id='0'*32),
                       dict(recovery=dict(run_id='0'*32)), dict(source='other'),
                       dict(rules_version=8), dict(version=True)):
            atomic(self.file, dict(run_id=self.run, snapshot=dict(self.rules, **change)))
            with self.assertRaisesRegex(ValueError, 'SNAPSHOT_MISMATCH'):
                writing.bind_snapshot(self.path, self.job, allow_rebind=True)
        self.assertEqual(read(self.path), self.job)

    def test_no_implicit_removal_of_store_rules(self):
        job = dict(self.job, content_rules=dict(self.rules, film_run_id=self.run,
                   effective_rules=dict(prohibitions=['no logo'])))
        atomic(self.path, job)
        atomic(self.file, dict(run_id=self.run, snapshot=dict(self.rules, version=8,
                                                            writing_policy_digest='c'*64)))
        with self.assertRaisesRegex(ValueError, 'WRITING_POLICY_CHANGED'):
            writing.bind_snapshot(self.path, job, allow_rebind=True)
        self.assertEqual(read(self.path), job)
        self.assertFalse(list(self.path.parent.glob('*.bak')))

    def test_boards_and_references(self):
        case = boards.TestBoards()
        case.setUp()
        self.addCleanup(case.doCleanups)
        job = case.job
        caps = case.client.rules['video_reference_capabilities']
        atomic(case.path.with_name('.job.json.rule-check.json'),
               dict(run_id=job['film_run_id'], snapshot=dict(self.rules, project_key='tea',
                    video_reference_capabilities=caps)))
        job.update(reference_boards=dict(cast={'甲':'asset_a','乙':'asset_b'}, scene='asset_shop'),
                   continuity_asset_id='asset_shop', story95_references=dict(cast={'甲':'asset_a',
                   '乙':'asset_b'}, scene='asset_shop'))
        for clip in job['segments']:
            clip['first_frame_asset_id'] = 'asset_frame'
        planned = references97.plan_for_writing(case.path, job)
        self.assertEqual(planned['story95_references']['video_reference_capabilities'], caps)
        case.client.rules['film_run_id'] = '0'*32
        with self.assertRaisesRegex(ValueError, 'SNAPSHOT_MISMATCH'):
            case.prepare()
        self.assertFalse(case.client.requests)

    def test_legacy_recovery_id_still_requires_live_digest(self):
        case = boards.TestBoards()
        case.setUp()
        self.addCleanup(case.doCleanups)
        current = case.client.rules
        recovery = current['recovery']
        recovery['film_run_id'] = recovery.pop('run_id')
        current['writing_policy_digest'] = 'c'*64
        with self.assertRaisesRegex(ValueError, 'SNAPSHOT_MISMATCH'):
            case.prepare()
        self.assertFalse(case.client.requests)
        current['writing_policy_digest'] = case.job['writing_policy_digest']
        self.assertEqual(case.prepare(None)['status'], 'quoted')
