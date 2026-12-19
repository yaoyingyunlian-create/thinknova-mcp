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
        # This suite exercises the saved 94 contract, not new draft defaults.
        prior = dict(self.initial, material_analysis=analysis())
        initialize_policy(prior)
        prior['writing_review_revision'] = '94'
        self.save(prior)
        for i in (1, 2, 3):
            advance(self.path, i)
        self.save(dict(read(self.path), writing_story=case.story))
        advance(self.path, 4)
        case.clips[0]['location'] = '店内柜台'
        case.clips[0]['storyboard'][0]['action'] = '师傅按住鞋边，开胶处对齐'
        case.clips[0]['dialogue'][2]['text'] = '师傅，能帮我修鞋吗？'
        case.clips[0]['storyboard'][2]['action'] = '顾客将旧鞋递给柜台后的师傅'
        self.save(dict(read(self.path), segments=case.clips, reversals=[
            dict(shot=i, result=str(i)) for i in (2, 4, 6, 8)]))
        self.state = advance(self.path, 5)
        self.job = job = bind(read(self.path))
        report = job['quality91_review']
        report['checks'] = {k:dict(status='pass', evidence=['synthetic']) for k in q.checks(job)}
        self.proof = proof = report['writing_checks']
        proof.update(customer_speaker='顾客', usage_segment=1, usage_shot=1,
                     usage_action='师傅按住鞋边，开胶处对齐', closing_action='带旧鞋来',
                     customer_segment=1, customer_line=3, customer_request='师傅，能帮我修鞋吗？',
                     customer_is_buyer=True, customer_location='店内柜台',
                     customer_interaction='顾客将旧鞋递给柜台后的师傅',
                     customer_reason='在店内柜台当面请师傅修鞋', usage_object='鞋边', usage_result='开胶处对齐',
                     usage_reason='按压鞋边使开胶位置合拢', closing_destination='榆木修鞋店',
                     closing_reason='观众带旧鞋到这家修鞋店检查')
        reasons = ['鞋主追问鞋子反复损坏的原因', '师傅劝鞋主暂时别丢鞋',
                   '鞋主询问能否在店里修鞋', '师傅提出检查鞋边']
        for i, row in enumerate(proof['lines']):
            for j, line in enumerate(row):
                line.update(complete=True, short_reason='即时问答',
                            reason='店名和带鞋行动明确' if (i,j) == (2,3) else
                            '当面请求师傅修鞋' if (i,j) == (0,2) else reasons[j])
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
        errors = str(q.review_status(self.job))
        self.assertIn('segments[0].dialogue[1]', errors)
        self.assertIn('short_reason', errors)

    def test_review94_binding_and_legacy(self):
        job = copy.deepcopy(self.job)
        self.assertTrue(q.writing94(job))
        self.assertEqual(q.review_status(job)['status'], 'ready')
        digest = q.draft_sha256(job)
        self.assertEqual(q.review_context(job)['draft_sha256'], digest)
        job['quality91_review']['writing_checks']['draft_sha256'] = 'a'*64
        self.assertEqual(q.review_status(job)['error'], 'FILM_QUALITY_REVIEW_REQUIRED')
        job.pop('writing_review_revision')
        self.assertNotEqual(digest, q.draft_sha256(job))
        report = bind(job)['quality91_review']
        report['checks'] = self.job['quality91_review']['checks']
        old = report['writing_checks']
        self.assertNotIn('draft_sha256', old)
        old.update({k:self.proof[k] for k in old if k != 'lines'})
        for row in old['lines']:
            for item in row:
                item.update(complete=True, short_reason='即时问答')
        self.assertEqual(q.review_status(job)['status'], 'ready')

    def rebind(self):
        report = self.job['quality91_review']
        self.proof['draft_sha256'] = report['draft_sha256'] = q.draft_sha256(self.job)
        report['independent_context']['sha256'] = q.sha256(q.review_context(self.job))

    def test_review94_all_findings(self):
        clip = self.job['segments'][0]
        clip['location'] = '家里玄关'
        clip['dialogue'][0]['text'] = self.proof['lines'][0][0]['text'] = '它一进门，地上又全是。'
        clip['dialogue'][2]['text'] = self.proof['customer_request'] = '我在家给狗擦脚。'
        self.proof.update(usage_object='狗爪', usage_result='干净', closing_destination='别家店')
        self.proof['lines'][1][1]['reason'] = ''
        self.rebind()
        result = q.preflight(self.job, completing_review=True)
        self.assertEqual(result['error'], 'FILM_QUALITY_REVIEW_FAILED')
        for hint in ('segments[0].dialogue[0]', 'segments[0].location', 'segments[1].dialogue[1]',
                     'usage_object', 'usage_result', 'closing_destination'):
            self.assertIn(hint, str(result['writing_fixes']))

    def test_review94_dangling_despite_complete(self):
        item = self.proof['lines'][0][0]
        item.update(text='它一进门，地上又全是。', complete=True, reason='主人描述进门后的地面状况')
        self.job['segments'][0]['dialogue'][0]['text'] = item['text']
        self.rebind()
        result = q.review_status(self.job)
        self.assertEqual(result['error'], 'FILM_QUALITY_REVIEW_FAILED')
        self.assertEqual(result['missing_fields'], [])
        self.assertIn('segments[0].dialogue[0]', str(result['writing_fixes']))

    def test_review94_home_is_not_a_visit(self):
        clip = self.job['segments'][0]
        clip['location'] = self.proof['customer_location'] = '家里'
        clip['dialogue'][2]['text'] = self.proof['customer_request'] = '我在家给狗擦脚。'
        clip['storyboard'][2]['action'] = self.proof['customer_interaction'] = '顾客拿毛巾给狗擦脚'
        self.proof['lines'][0][2].update(text=self.proof['customer_request'], reason='主人解释自己在擦狗爪')
        self.rebind()
        result = q.review_status(self.job)
        self.assertEqual(result['error'], 'FILM_QUALITY_REVIEW_FAILED')
        self.assertIn('segments[0].location', str(result['writing_fixes']))

    def test_review94_buyer_status_and_missing_shot(self):
        self.proof['customer_is_buyer'] = None
        self.assertEqual(q.review_status(self.job)['error'], 'FILM_QUALITY_REVIEW_REQUIRED')
        self.proof.update(customer_is_buyer=False, customer_reason='说话人其实是来送货的供应商')
        self.assertEqual(q.review_status(self.job)['error'], 'FILM_QUALITY_REVIEW_FAILED')
        self.job['segments'][0]['storyboard'].pop(2)
        missing = []
        q.check_writing_evidence(self.job, self.job['quality91_review'], missing)
        self.assertIn('customer_interaction', str(missing))

    def test_review94_english_and_named_speaker(self):
        self.job['speech_language'] = 'en'
        clip = self.job['segments'][0]
        clip['location'] = self.proof['customer_location'] = 'Service counter'
        clip['dialogue'][2].update(speaker='Jo', text='Can you fix my shoes?')
        clip['storyboard'][2]['action'] = 'Jo hands her shoes to the cobbler.'
        self.proof.update(customer_speaker='Jo', customer_request='Can you fix my shoes?',
                          customer_interaction=clip['storyboard'][2]['action'],
                          customer_reason='Jo asks the cobbler for a repair at the counter.')
        item = self.proof['lines'][0][2]
        item.update(text='Can you fix my shoes?', reason='Jo requests shoe repair.', short_reason='')
        self.rebind()
        self.assertEqual(q.review_status(self.job)['status'], 'ready')
        item.update(complete=False, reason='The intended request is unclear in this context.')
        self.assertEqual(q.review_status(self.job)['error'], 'FILM_QUALITY_REVIEW_FAILED')

    def test_review94_missing_vs_rejected(self):
        self.proof['lines'][0][0]['reason'] = ''
        self.assertEqual(q.review_status(self.job)['error'], 'FILM_QUALITY_REVIEW_REQUIRED')
        report = self.job['quality91_review']
        report['checks']['customer_speaks'] = dict(status='fail', evidence=['segments[0].dialogue[2]: 无消费行为'])
        self.save(self.job)
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, 'WRITING_REVIEW_FAILED: revise once'):
                advance(self.path, 6)
        self.assertEqual(read(self.path)['writing_rejected_drafts'], [q.draft_sha256(self.job)])
        report['attempt'] = 1
        self.assertEqual(q.review_status(self.job)['next_action'], 'stop_quote')
        self.job['segments'][0]['location'] += '旁'
        self.assertEqual(q.review_status(self.job)['error'], 'FILM_QUALITY_REVIEW_REQUIRED')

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

    def test_new95_review_and_missing_evidence(self):
        fresh = dict(self.initial)
        initialize_policy(fresh)
        self.assertTrue(q.writing95(fresh))
        job, proof = self.job, self.proof
        job.update(writing_review_revision='95')
        clips = job['segments']
        clips[0]['storyboard'][0]['framing'] = '特写'
        last = clips[-1]
        last['dialogue'][0]['text'] = '鞋底已经合上啦！'
        closing = '今天带旧鞋来榆木修鞋店修鞋。'
        last['dialogue'][-1]['text'] = closing
        for i, shot in enumerate(last['storyboard']):
            shot.update(start_seconds=i*3, end_seconds=(i+1)*3)
        last['storyboard'].append(dict(shot, start_seconds=12, end_seconds=15,
                                       action='排队的人纷纷抬起脚', dialogue_indexes=[]))
        for item, line in zip(proof['lines'][-1], last['dialogue']):
            item['text'] = line['text']
        proof['lines'][-1][0]['reason'] = '鞋主确认修复结果'
        report = job['quality91_review']
        report['action_evidence']['closing_lines'] = [closing]
        report['checks'].update({key:dict(status='pass', evidence=['review']) for key in q.CHECKS95})
        self.rebind()
        lines = [l['text'] for c in clips for l in c['dialogue']]
        shots = [s for c in clips for s in c['storyboard']]
        standards = proof['standards'] = q.review_template(job)['writing_checks']['standards']
        standards['causal_chain'].update(cause=lines[0], solution='8', reason='开胶引发了修补需求')
        standards['opening_two_lines'].update(lines=lines[:2], reason='顾客求助师傅接话')
        standards['three_new_consequences'].update(results=['2','4','6'],
            actions=[shots[i]['action'] for i in (1,3,5)], reason='每次动作都改变处境')
        standards['reveal_closeup'].update(shot=1, framing='特写', action=shots[0]['action'],
                                           clue=lines[0], reason='镜头对准鞋边开胶处')
        standards['service_steps'].update(shots=[1], actions=[shots[0]['action']], reason='只演示一次按压')
        standards['local_language'].update(locale='普通话', expression='师傅', reason='使用当地日常称呼')
        standards['resolved_without_repeating_trouble'].update(after_lines=lines[8:], reason='此后改谈修好后的状态')
        standards['closing_service_place_time'].update(line=closing, service='修鞋', place='榆木修鞋店',
                                                       time='今天', reason='明确当天到店修鞋')
        standards['silent_epilogue'].update(action=shots[-1]['action'], reason='抬脚动作回应修鞋')
        standards['blind_retelling'].update(trouble='旧鞋突然开胶', discovery='按住鞋边可以合拢',
                                             ending='大家也想修鞋', reason='不懂修鞋也能看懂')
        result = q.review_status(job)
        self.assertEqual(result['status'], 'ready', result.get('missing_fields'))
        self.save(dict(self.initial, material_analysis=analysis()))
        for step in (1, 2, 3):
            advance(self.path, step)
        self.save(dict(read(self.path), writing_story=job['writing_story']))
        advance(self.path, 4)
        self.save(dict(read(self.path), segments=clips, reversals=job['reversals']))
        self.assertEqual(advance(self.path, 5)['writing_review_revision'], '95')
        actual = bind(read(self.path))
        current = actual['quality91_review']
        current['checks'] = report['checks']
        current['writing_checks'] = dict(proof, draft_sha256=current['draft_sha256'])
        self.save(actual)
        advance(self.path, 6)
        fields = q.quote_fields(read(self.path), job['film_run_id'])
        self.assertTrue(all(f['writing_policy_revision'] == '92' and 'writing_review_revision' not in f
                            for f in fields))
        self.assertEqual(len(q.CHECKS95), 10)
        for key in q.CHECKS95:
            value = standards.pop(key)
            self.assertNotEqual(q.review_status(job)['status'], 'ready', key)
            standards[key] = value
        standards['service_steps'].update(shots=[1,3], actions=[shots[i]['action'] for i in (0,2)])
        self.assertEqual(q.review_status(job)['error'], 'FILM_QUALITY_REVIEW_FAILED')
        standards['service_steps'].update(shots=[1], actions=[shots[0]['action']])
        shots[-2]['end_seconds'] = shots[-1]['start_seconds'] = 13
        self.rebind()
        self.assertEqual(q.review_status(job)['error'], 'FILM_QUALITY_REVIEW_FAILED')
