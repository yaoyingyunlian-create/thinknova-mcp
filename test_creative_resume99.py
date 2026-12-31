import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

import creative_review as cr
from film_recovery import film_run_id
from film_writing import continuation, material, story_receipt
from quality91 import draft_sha256, sha256


class CreativeResumeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / '.thinknova-toolkit.json').write_text('{}', encoding='utf-8')
        self.path = root / 'job.json'
        run = self.run_id = film_run_id(self.path)
        record = dict(work_id=run, date=date.today().isoformat(), locations=['a', 'b', 'c'],
                      customer_type='visitor', opening_line='Can you fix it?')
        job = self.job = dict(project_key='shop', film_run_id=run, creative_record=record,
            writing_version='0.2', writing_policy_revision='92', writing_checks_revision='93',
            writing_review_revision='96', film_form='genre', quality_policy_revision='91',
            writing_choice=dict(audience='visitor', pain='broken', scene='a'),
            writing_story=dict(product_resolution='fix', final_twist='return'),
            selected_card_id='one', opening_type='question', story_structure='repair',
            segments=[dict(location=x) for x in record['locations']],
            quality91_review=dict(writing_checks=dict(standards=dict(blind_retelling=dict(source_quotes=['line'])))))
        job['quality91_review']['draft_sha256'] = draft_sha256(job)
        cr.story_gate(self.path, job, finalize=True)
        job['story_receipt'] = story_receipt(job)
        job['writing_steps'] = [sha256(material(job, step)) for step in range(1, 7)]
        cr.review(self.path, job, '99', delivered=True)
        self.index = cr._story_file(self.path, 'shop')
        job['segments'][0].update(task_no='task_123456789abc', file='first.mp4')
        self.assertTrue(continuation(job))

    def check(self, **kwargs):
        return cr.review(self.path, self.job, '99', **kwargs)

    def test_resume_only_removes_own_entry(self):
        before = self.index.read_bytes()
        result = self.check(run_id=self.run_id)
        self.assertEqual(result['repeated'], [])
        self.assertEqual(result['recent_deliveries'], [])
        self.assertEqual(self.index.read_bytes(), before)
        other = dict(self.job['creative_record'], work_id='another')
        cr.review(self.path, dict(self.job, creative_record=other), '99', delivered=True)
        finding = dict(field='cast', original='old', proposed='new', source='customer',
                       decision='pause_quote', evidence=[])
        result = self.check(report=dict(fingerprint=result['fingerprint'], findings=[finding]))
        self.assertEqual(result['conflicts'], [finding])
        self.assertEqual(result['repeated'], [dict(work_id='another', field=key)
                         for key in ('locations', 'customer_type', 'opening_line')])
        self.assertEqual(len(json.loads(self.index.read_text(encoding='utf-8'))['history']), 2)

    def test_wrong_run_and_changed_draft(self):
        self.assertTrue(self.check(run_id='other')['repeated'])
        self.job['segments'][1]['location'] = 'different'
        self.assertTrue(self.check()['repeated'])

    def test_first_segment_binding_and_local_run(self):
        from file_integrity import sha256 as file_hash
        first = self.job['segments'][0]
        source = self.path.parent / first['file']
        source.write_bytes(b'local test receipt')
        self.job['first_segment_review'] = dict(film_run_id=self.run_id, segment=1, status='pass',
            draft_sha256=draft_sha256(self.job), observation='reviewed', task_no=first['task_no'],
            file=first['file'], sha256=file_hash(source))
        self.assertFalse(self.check()['repeated'])
        self.job['first_segment_review']['task_no'] = 'different'
        self.assertTrue(self.check()['repeated'])
        del self.job['first_segment_review']
        first['generation_quote'] = dict(writing_draft_sha256='0'*64)
        self.assertTrue(self.check()['repeated'])
        del first['generation_quote']
        self.path.with_name('.job.json.film-state.json').write_text(
            json.dumps(dict(run_id='a'*32)), encoding='utf-8')
        self.assertTrue(self.check(run_id=self.run_id)['repeated'])

    def test_self_does_not_displace_seventh_other_work(self):
        state = json.loads(self.index.read_text(encoding='utf-8'))
        own = state['history'][0]
        state['history'] = [dict(own, work_id=str(i)) for i in range(7)] + [own]
        self.index.write_text(json.dumps(state), encoding='utf-8')
        result = self.check()
        self.assertEqual([r['work_id'] for r in result['recent_deliveries']], list('0123456'))
        self.assertEqual(len(result['repeated']), 21)

    def test_history_identity_must_be_unique_and_bound(self):
        original = self.index.read_text(encoding='utf-8')
        for key in ('project_key', 'film_run_id', 'draft_sha256', 'work_id', 'opening_line',
                    'duplicate', 'bad_record', 'missing_story', 'wrong_project', 'wrong_digest'):
            with self.subTest(key=key):
                state = json.loads(original)
                row = state['history'][0]
                if key == 'duplicate':
                    state['history'].append(row)
                elif key == 'bad_record':
                    state['stories'][0]['record_sha256'] = 'bad'
                elif key == 'missing_story':
                    state['stories'] = []
                elif key == 'wrong_project':
                    state['story_project'] = 'other'
                elif key == 'wrong_digest':
                    story = state['stories'][0]
                    del story['record_sha256']
                    story['draft_sha256'] = '0' * 64
                    story['record_sha256'] = sha256(story)
                else:
                    row[key] = 'other'
                self.index.write_text(json.dumps(state), encoding='utf-8')
                self.assertTrue(self.check()['repeated'])
