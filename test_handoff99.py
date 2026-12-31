"""Local JOB, journal and checkpoint fixtures only."""
import unittest
from unittest.mock import patch

import film_writing as writer
import quality91
import test_film_handoff as fixture
from film_handoff import digest, read


class Recovery99(unittest.TestCase):
    def setUp(self):
        case = fixture.HandoffTest()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.case = case
        self.job = case.data
        self.job.update(writing_version='0.2', writing_policy_revision='92', film_form='genre',
                        quality_policy_revision='91', script_rules_revision='81',
                        writing_story={'dialogue': ['original']}, writing_rejected_drafts=['1' * 64])
        writer.initialize_policy(self.job)
        self.job['writing_steps'] = [quality91.sha256(writer.material(self.job, n)) for n in range(1, 6)]
        fixture.write(case.job, self.job)

    def test_paid_evidence_not_body(self):
        c = self.case
        c.save('generation', 60, '--task-no', fixture.TASK)
        saved = c.checkpoint.read_bytes()
        self.job['quality91_review'] = dict(draft_sha256=quality91.draft_sha256(self.job))
        fixture.write(c.job, self.job)
        result = c.resume()
        self.assertEqual((result['recovery'], result['next_action']), ('review_evidence', 'get_task'))
        self.job['quality91_review']['draft_sha256'] = '0' * 64
        fixture.write(c.job, self.job)
        c.resume(error='JOB_CHANGED')
        self.job['writing_story']['dialogue'] = ['edited']
        self.job['quality91_review']['draft_sha256'] = quality91.draft_sha256(self.job)
        fixture.write(c.job, self.job)
        result = c.resume(error='JOB_CHANGED')
        self.assertEqual((result['task_nos'], result['spent_credits']), ([fixture.TASK], 60))
        self.assertEqual(c.checkpoint.read_bytes(), saved)
        self.assertEqual(read(c.job), self.job)
        self.assertFalse(list(c.job.parent.glob('*.bak')))

    def test_unpaid_edit(self):
        c = self.case
        c.save()
        old = c.checkpoint.read_bytes()
        self.job['writing_story']['dialogue'] = ['edited']
        fixture.write(c.job, self.job)
        raw = c.job.read_bytes()
        result = c.resume()
        self.assertEqual((result['recovery'], result['step']), ('unpaid_draft', 4))
        self.assertEqual((c.job.parent / result['job_backup']).read_bytes(), raw)
        self.assertIn(old, [p.read_bytes() for p in c.job.parent.glob('*.bak')])
        self.assertEqual(c.resume()['step'], 4)
        self.assertEqual(c.job.read_bytes(), raw)
        self.assertEqual(len(list(c.job.parent.glob('*.bak'))), 2)

    def test_old_checkpoint_requires_exact_original(self):
        c = self.case
        c.save()
        old = read(c.checkpoint)
        del old['checksum'], old['draft_binding']
        fixture.write(c.checkpoint, dict(old, checksum=digest(old)))
        original = c.job.with_suffix('.original')
        original.write_bytes(c.job.read_bytes())
        self.job['writing_story']['dialogue'] = ['edited']
        fixture.write(c.job, self.job)
        c.resume(error='JOB_CHANGED')
        c.resume('--original-job', str(c.job), error='LEGACY_JOB_UNVERIFIED')
        self.assertEqual(c.resume('--original-job', str(original))['recovery'], 'unpaid_draft')

    def test_journal_and_script_guard(self):
        c = self.case
        c.save()
        saved = c.checkpoint.read_bytes()
        self.job['writing_story']['dialogue'] = ['edited']
        fixture.write(c.job, self.job)
        fixture.write(c.journal, dict(run_id=c.run_id, events=[dict(stage='submission')]))
        c.resume(error='JOB_CHANGED')
        fixture.write(c.journal, dict(run_id=c.run_id, events=[]))
        c.script.write_bytes(b'other')
        c.resume(error='SCRIPT_CHANGED')
        self.assertEqual(c.checkpoint.read_bytes(), saved)

    def test_automatic_exact_backup_and_no_erased_rejection(self):
        from draft_recovery97 import backup
        c = self.case
        c.save()
        old = read(c.checkpoint)
        del old['checksum'], old['draft_binding']
        fixture.write(c.checkpoint, dict(old, checksum=digest(old)))
        backup(c.job, self.job)
        self.job['writing_story']['dialogue'] = ['edited']
        fixture.write(c.job, dict(self.job, writing_rejected_drafts=[]))
        c.resume(error='JOB_CHANGED')
        fixture.write(c.job, self.job)
        self.assertEqual(c.resume()['recovery'], 'unpaid_draft')

    def test_hidden_commitment_and_real_stop(self):
        c = self.case
        fixture.write(c.job, dict(self.job, segments=[dict(quote_id='q')]))
        c.save()
        fixture.write(c.job, self.job)
        c.resume(error='JOB_CHANGED')
        self.job.update(writing_rejected_drafts=['1' * 64, '2' * 64],
                        writing_recheck97=dict(status='failed'))
        fixture.write(c.job, self.job)
        self.assertEqual(writer.step_context(c.job)['next_action'], 'stop_this_draft')

    def test_missing_review_never_rejects(self):
        c = self.case
        c.save()
        self.assertEqual(c.resume()['review']['rejected_count'], 1)
        report = dict(error='FILM_QUALITY_REVIEW_REQUIRED', status='blocked',
                      draft_sha256=quality91.draft_sha256(self.job), missing_fields=['quality91_review'])
        with patch.object(writer, 'bind_snapshot'), patch.object(writer, 'preflight', return_value=report), \
                patch('film_recovery.record_external_event'), patch.object(writer, 'emit') as emit:
            for _ in range(2):
                self.assertEqual(writer.run([str(c.job), '--complete', '6']), 2)
                result = emit.call_args.args[0]
                self.assertEqual((result['step'], result['rejected_count']), (6, 1))
                self.assertEqual(result['review_args'][0], ['film-audience-context', str(c.job)])
                self.assertEqual(result['missing_fields'], ['quality91_review'])
                self.assertFalse(result['allow_create'])
                self.assertEqual(read(c.job), self.job)


if __name__ == '__main__':
    unittest.main()
