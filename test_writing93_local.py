import copy
import unittest

import creative_review as cr
import quality91 as q
import test_writing92 as fixtures
from film_writing import advance, read, prepare, initialize_policy, completed
from test_film_materials93 import analysis
from test_quality91 import bind


class Writing93Tests(unittest.TestCase):
    def setUp(self):
        case = fixtures.Writing92Tests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.path, self.save = case.path, case.save
        case.snapshot()
        self.initial = read(self.path)
        self.initial.pop('reversals')
        self.save(dict(self.initial, material_analysis=analysis()))
        for i in (1, 2, 3):
            advance(self.path, i)
        self.save(dict(read(self.path), writing_story=case.story))
        advance(self.path, 4)
        case.clips[0]['storyboard'][0]['action'] = '师傅按住鞋边'
        self.save(dict(read(self.path), segments=case.clips, reversals=[
            dict(shot=i, result=str(i)) for i in (2, 4, 6, 8)]))
        self.state = advance(self.path, 5)
        self.job = job = bind(read(self.path))
        report = job['quality91_review']
        report['checks'] = {k:dict(status='pass', evidence=['synthetic']) for k in q.checks(job)}
        self.proof = proof = report['writing_checks']
        proof.update(customer_speaker='顾客', usage_segment=1, usage_shot=1,
                     usage_action='师傅按住鞋边', closing_action='带旧鞋来')
        for row in proof['lines']:
            for line in row:
                line.update(complete=True, short_reason='即时问答')
        self.save(job)

    def test_material_binding(self):
        changed = dict(self.job, material_analysis=analysis('service'))
        self.assertEqual(completed(changed), 0)
        self.assertNotEqual(q.draft_sha256(changed), q.draft_sha256(self.job))
        self.save(self.initial)
        with self.assertRaisesRegex(ValueError, 'material_analysis'):
            advance(self.path, 1)

    def test_existing_92(self):
        self.save(dict(self.initial, writing_policy_revision='92'))
        for i in (1, 2, 3):
            advance(self.path, i)
        self.save(dict(read(self.path), writing_story=self.job['writing_story']))
        advance(self.path, 4)
        self.save(dict(read(self.path), segments=self.job['segments'], reversals=self.job['reversals']))
        advance(self.path, 5)
        job = bind(read(self.path))
        job['quality91_review']['checks'] = {k:dict(status='pass', evidence=['fixture']) for k in q.checks(job)}
        self.save(job)
        advance(self.path, 6)
        self.assertEqual(len(q.quote_fields(read(self.path), job['film_run_id'])), 3)

    def test_finalize_and_retry(self):
        self.assertEqual(self.state['story_history']['history_status'], 'unverified')
        self.assertEqual(advance(self.path, 6)['completed'], 6)
        self.assertIsNone(prepare(self.path))
        job = read(self.path)
        self.assertEqual(len(q.quote_fields(job, job['film_run_id'])), 3)
        self.assertEqual(len(read(cr._story_file(self.path, 'fixture'))['stories']), 1)
        job['quality91_review']['reviewer'] = 'changed'
        self.save(job)
        with self.assertRaisesRegex(ValueError, 'REPORT_CHANGED'):
            advance(self.path, 6)

    def test_status_events(self):
        from film_recovery import record_external_event
        from pathlib import Path
        advance(self.path, 6)
        job = read(self.path)
        path = cr._story_file(self.path, 'fixture')

        def record(stage, outcome, code, expected, **kwargs):
            record_external_event(Path(__file__).parent, self.path, stage, outcome, code, **kwargs)
            self.assertEqual(cr._story_state(path, 'fixture')['stories'][0]['status'], expected)

        task = 'task_123456789abc'
        record('generation', 'started', '', 'finalized')
        record('generation', 'started', '', 'finalized', task_no=task, project_key='foreign')
        self.save(dict(job, story_receipt='a'*64))
        record('generation', 'started', '', 'finalized', task_no=task)
        self.save(job)
        record('generation', 'started', '', 'generating', task_no=task)
        record('assembly', 'failed', 'LOCAL_RENDER_FAILED', 'assembly_failed')
        record('publication', 'passed', 'FILM_PUBLISHED', 'assembly_failed')
        record('delivery', 'passed', 'FILM_DELIVERED', 'delivered', fingerprint='b'*64)
        record('assembly', 'failed', 'LOCAL_RENDER_FAILED', 'delivered')
        record('publication', 'passed', 'SCHEDULED', 'delivered')
        record('publication', 'passed', 'FILM_PUBLISHED', 'published')
        record('generation', 'started', '', 'published', task_no=task)
        record('delivery', 'passed', 'FILM_DELIVERED', 'published', fingerprint='c'*64)
        self.assertEqual(len(read(path)['stories'][0]['status_events']), 4)
        self.assertEqual(advance(self.path, None)['story_history']['status'], 'published')

    def test_import_cli(self):
        from contextlib import redirect_stdout
        import io
        import json
        from automation import atomic
        from film_writing import run
        source = self.path.with_name('import.json')
        row = dict(project_key='fixture', work_id='old', source='private record',
                   cells={key:key for key in cr.STORY_FIELDS})
        payload = dict(project_key='fixture', authorization='owner consent', rows=[row])

        def invoke(data):
            atomic(source, data)
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(run([str(self.path), '--import-history', str(source)]), 0)
            return json.loads(output.getvalue())['added']

        for invalid in (dict(project_key='other'), dict(authorization=''),
                        dict(rows=[dict(row, work_id=self.job['film_run_id'])])):
            with self.assertRaises(ValueError):
                invoke(dict(payload, **invalid))
        self.assertEqual(invoke(payload), 1)
        self.assertEqual(invoke(payload), 0)
        self.assertEqual(read(self.path), self.job)

    def test_four_checks(self):
        for patch, hint in [(dict(customer_speaker='师傅'), '顾客'), (dict(usage_shot=2), '实际使用'),
                            (dict(closing_action='预约'), '行动'), (dict(lines=[]), '完整性')]:
            job = copy.deepcopy(self.job)
            job['quality91_review']['writing_checks'].update(patch)
            self.assertIn(hint, str(q.review_status(job)['missing_fields']))
        self.proof['lines'][0][1].update(complete=False, short_reason='')
        errors = str(q.review_status(self.job)['missing_fields'])
        self.assertIn('segments[0].dialogue[1]', errors)
        self.assertIn('short_reason', errors)

    def history(self):
        rows = [dict(project_key='fixture', work_id=str(i), source='archive', cells={
            k:k + str(i) for k in cr.STORY_FIELDS}) for i in range(8)]
        with self.assertRaisesRegex(ValueError, 'PROJECT'):
            cr.import_story_history(self.path, 'wrong', rows, authorization='approval')
        for count in (8, 0):
            self.assertEqual(cr.import_story_history(self.path, 'fixture', rows, authorization='approval'), count)
        state = advance(self.path, None)['story_history']
        report = state['report_template']
        self.assertEqual(list(report['comparisons']), list('1234567'))
        report.update(reviewer='synthetic', isolated=True)
        for row in report['comparisons'].values():
            for item in row.values():
                item.update(same=False, reason='不同场景与事件')
        self.job['story_review'] = report
        return report

    def test_three_synonyms_rewrite(self):
        report = self.history()
        for key in cr.STORY_FIELDS[:3]:
            report['comparisons']['7'][key].update(same=True, reason='同义改述')
        self.save(self.job)
        with self.assertRaisesRegex(ValueError, 'REWRITE'):
            advance(self.path, 6)
        report['comparisons']['7']['role']['same'] = False
        self.save(self.job)
        with self.assertRaisesRegex(ValueError, 'REWRITE'):
            advance(self.path, 6)

    def test_binding(self):
        report = self.history()
        self.job['story_review'] = dict(report, context_sha256='a'*64)
        self.save(self.job)
        with self.assertRaisesRegex(ValueError, 'INDEPENDENT'):
            advance(self.path, 6)
        self.job['story_review'] = report
        self.save(self.job)
        advance(self.path, 6)
        self.assertIsNone(prepare(self.path))

    def test_legacy(self):
        for job in [dict(writing_policy_revision='92'), dict(film_form='shop', shop_profile={'name':'a'}),
                    dict(film_form='event_promo'), dict(film_form='music_brand')]:
            initialize_policy(job)
            self.assertFalse(q.writing93(job))
