import unittest
from unittest.mock import patch

import film_writing as writer
import quality91 as quality
import test_film_handoff as handoff
import test_writing92 as fixtures
from test_film_materials93 import analysis


class Recovery(unittest.TestCase):
    def setUp(self):
        case = fixtures.Writing92Tests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.case, self.path = case, case.path
        case.snapshot(version=7)
        case.save(dict(writer.read(case.path), material_analysis=analysis(), rules_version=7))
        writer.advance(self.path, 1)
        self.job = writer.read(case.path)

    def test_rebind(self):
        self.case.snapshot(version=8, writing_policy_digest='c'*64)
        self.job.update(story_receipt='old', quality91_review={'old': True}, story_review={'old': True},
                        content_rules=dict(film_run_id=self.case.run_id, project_key='fixture',
                                           writing_policy_revision='92', writing_policy_digest='b'*64))
        self.case.save(self.job)
        raw = self.path.read_bytes()
        self.assertEqual(writer.advance(self.path, None)['completed'], 0)
        job = writer.read(self.path)
        self.assertEqual((job['film_run_id'], job['rules_version'], job['writing_policy_digest']),
                         (self.case.run_id, 8, 'c'*64))
        self.assertEqual((self.path.parent / job['writing_rebind97']['backup']).read_bytes(), raw)
        self.assertFalse({'quality91_review', 'story_review', 'story_receipt', 'content_rules'} & job.keys())
        self.assertEqual(writer.advance(self.path, 1)['completed'], 1)
        self.assertEqual(writer.advance(self.path, None)['completed'], 1)

    def test_old_rules_and_missing_run(self):
        self.case.snapshot(version=6, writing_policy_digest='d'*64)
        with self.assertRaisesRegex(ValueError, 'SNAPSHOT_MISMATCH'):
            writer.advance(self.path, None)
        self.assertEqual(writer.read(self.path), self.job)
        missing = self.path.parent / 'orphan.json'
        handoff.write(missing, self.job)
        with self.assertRaisesRegex(ValueError, 'RUN_CHANGED'):
            writer.advance(missing, None)
        self.assertFalse(missing.with_name('.orphan.json.film-state.json').exists())

    def test_bound(self):
        self.case.snapshot(version=8, writing_policy_digest='c'*64)
        for change in [dict(quote_id='q'), dict(segments=[dict(task_no='task_123456789abc')]),
                       dict(clips=[dict(generation_quote=dict(quote_id='q'))])]:
            self.case.save(dict(self.job, **change))
            raw = self.path.read_bytes()
            self.assertEqual(writer.advance(self.path, None)['status'], 'resume_original')
            self.assertEqual(self.path.read_bytes(), raw)
        self.case.save(self.job)
        journal = self.path.with_name('.job.json.film-state.json')
        handoff.write(journal, dict(run_id=self.case.run_id, events=[dict(task_no='task_123456789abc')]))
        with self.assertRaisesRegex(ValueError, 'WRITING_POLICY_CHANGED'):
            writer.advance(self.path, None)
        self.assertEqual(writer.read(self.path), self.job)

    def prepare_retry(self):
        self.job.update(quality91_review={'reviewer': 'fixture', 'checks': {}}, writing_summary={},
                        writing_choice={}, opening_type='custom', story_structure='custom')
        digest = quality.draft_sha256(self.job)
        self.job['writing_rejected_drafts'] = ['1'*64, digest]
        self.job['writing_steps'] = [quality.sha256(writer.material(self.job, i)) for i in range(1, 6)]
        self.case.save(self.job)
        return digest

    def test_retry_missing_failed(self):
        digest = self.prepare_retry()
        self.assertEqual(writer.step_context(self.path)['step'], 6)
        report = dict(status='blocked', draft_sha256=digest, error='FILM_QUALITY_REVIEW_REQUIRED',
                      next_action='review_required')
        with patch.object(writer, 'preflight', return_value=report) as check:
            with self.assertRaisesRegex(ValueError, 'review_required'):
                writer.advance(self.path, 6)
            self.assertNotIn('writing_recheck97', writer.read(self.path))
            report.update(error='FILM_QUALITY_REVIEW_FAILED')
            for _ in range(2):
                with self.assertRaises(writer.DraftStopped):
                    writer.advance(self.path, 6)
            self.assertEqual(check.call_count, 2)
        self.assertEqual(writer.read(self.path)['writing_recheck97']['status'], 'failed')
        self.assertEqual(writer.prepare(self.path)['next_action'], 'stop_this_draft')

    def test_new_second_failure_stays_stopped(self):
        digest = self.prepare_retry()
        self.job['writing_rejected_drafts'].pop()
        self.case.save(self.job)
        report = dict(status='blocked', draft_sha256=digest, error='FILM_QUALITY_REVIEW_FAILED')
        with patch.object(writer, 'preflight', return_value=report) as check:
            for _ in range(2):
                with self.assertRaises(writer.DraftStopped):
                    writer.advance(self.path, 6)
            check.assert_called_once()
        self.assertEqual(writer.step_context(self.path)['next_action'], 'stop_this_draft')

    def test_retry_pass(self):
        digest = self.prepare_retry()
        with patch.object(writer, 'preflight', return_value=dict(status='ready', draft_sha256=digest)), \
                patch.object(writer.story95, 'verify_history'), patch.object(writer, 'story_gate', return_value={}):
            self.assertEqual(writer.advance(self.path, 6)['completed'], 6)
        job = writer.read(self.path)
        self.assertEqual(job['writing_rejected_drafts'], self.job['writing_rejected_drafts'])
        with patch.object(writer, 'story_gate', return_value={}):
            self.assertEqual(writer.advance(self.path, None)['completed'], 6)
        job['quality91_review']['reviewer'] = 'different'
        self.case.save(job)
        with self.assertRaises(writer.DraftStopped):
            writer.advance(self.path, 6)

    def test_guidance(self):
        guide = writer.writing_rules(self.job)[4][2]
        for token in ('first_frame_asset_id', 'first_frame_coverage', '勿填 limit', 'do not enter limit'):
            self.assertIn(token, guide)


class DraftCheckpoint(unittest.TestCase):
    def test_same_body(self):
        case = handoff.HandoffTest()
        case.setUp()
        self.addCleanup(case.doCleanups)
        clip = dict(dialogue='fixed')
        case.data.update(writing_version='0.2', writing_steps=['old'], segments=[clip])
        handoff.write(case.job, case.data)
        case.save()
        clip.update(first_frame_asset_id='asset_frame', reference_asset_ids=['asset_frame'])
        case.data.update(story95_references={'scene': 'asset_scene'}, rules_version=8)
        handoff.write(case.job, case.data)
        self.assertEqual(case.resume()['next_action'], 'film-writing')
        case.save()
        for field in (dict(dialogue='replacement'), dict(quote_id='q'), dict(task_no=handoff.TASK)):
            handoff.write(case.job, dict(case.data, segments=[dict(clip, **field)]))
            case.save(error='JOB_CHANGED')
        handoff.write(case.job, dict(case.data, story_receipt='final'))
        case.save(error='JOB_CHANGED')
