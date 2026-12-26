import copy
import unittest
from unittest.mock import patch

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
        prior.pop('story95_revision', None)
        prior['writing_review_revision'] = '94'
        # Reconstruct historical reports using their original writer, not the new admission gate.
        self.legacy_writer = patch('film_writing.ordinary', return_value=False)
        self.legacy_writer.start()
        self.addCleanup(self.legacy_writer.stop)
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
        self.legacy_writer.stop()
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
        from film_recovery import pending_events
        failed = [e for e in pending_events(self.path) if e['code'] == 'FILM_QUALITY_REVIEW_FAILED']
        self.assertEqual(len(failed), 1)
        self.assertIn('customer_speaks', [x['clause'] for x in failed[0]['failure_detail']['issues']])
        self.assertNotIn('无消费行为', str(failed))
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
        self.legacy_writer.stop()
        for job in [dict(writing_policy_revision='92'), dict(film_form='shop', shop_profile={'name':'a'}),
                    dict(film_form='event_promo'), dict(film_form='music_brand')]:
            initialize_policy(job)
            self.assertEqual(q.writing96(job), job.get('film_form') == 'shop')

    def test_saved95_review_and_missing_evidence(self):
        self.review_case('95')

    def test_new96_review_and_missing_evidence(self):
        self.review_case('96')

    def test_experimental_saved_context_and_capacity(self):
        from test_store_exp1 import fixture, reviewed
        job = fixture()
        job['writing_version'] = '0.2'
        job['segments'][0]['dialogue'][0]['text'] = '鞋' * 17
        reviewed(job)
        context = q.review_context(job)
        row = context['writing_rules'][4]
        self.assertNotIn('16字', row[2])
        row[2] = row[2].replace('按整段时长核算对白，两人以上。', '中文每句最多16字。两人以上。')
        job['quality91_review']['independent_context']['sha256'] = q.sha256(context)
        self.assertEqual(q.review_status(job)['status'], 'ready')
        job['segments'][0]['dialogue'][0]['text'] = '鞋' * 50
        with self.assertRaisesRegex(ValueError, 'DIALOGUE_CAPACITY'):
            q.check_structure(job)

    def test_96_capacity_and_receipt(self):
        from store_film import check_dialogue_capacity, dialogue_seconds92
        from store_storyboard import use_quoted_revision
        lines = [dict(text='甲' * 26)]
        self.assertAlmostEqual(dialogue_seconds92(lines, 'zh', review96=True), 26 / 4.5 + .25)
        clip = dict(duration_seconds=6, dialogue=lines, writing_policy_revision='92')
        check_dialogue_capacity(clip, 1, 'zh')
        clip['writing_review_revision'] = '96'
        with self.assertRaisesRegex(ValueError, 'OVER_CAPACITY'):
            check_dialogue_capacity(clip, 1, 'zh')
        clip.update(duration_seconds=10, storyboard=[
            dict(start_seconds=a, end_seconds=b, dialogue_indexes=ids)
            for a,b,ids in [(0,2,[1]), (2,4,[]), (4,7,[2]), (7,10,[])]])
        clip['dialogue'] = [dict(text='Ａ'*10), dict(text='乙'*10)]
        check_dialogue_capacity(clip, 1, 'zh')
        clip['dialogue'][1]['text'] += '乙'
        with self.assertRaisesRegex(ValueError, 'OVER_CAPACITY'):
            check_dialogue_capacity(clip, 1, 'zh')
        job = dict(self.job, writing_review_revision='96')
        quote = dict(writing_review_revision='96', writing_policy_revision='92', film_segment_count=3,
                     writing_policy_digest=job['writing_policy_digest'], duration_seconds=15)
        job['segments'][0]['generation_quote'] = quote
        use_quoted_revision(job)
        q.check_structure(job)
        for key in ('writing_review_revision', 'film_segment_count'):
            for value in ([None, 96, '95'] if key == 'writing_review_revision' else [None, 4, '3', 3.0]):
                bad = dict(quote)
                if value is None:
                    del bad[key]
                else:
                    bad[key] = value
                job['segments'][0]['generation_quote'] = bad
                for validate in (use_quoted_revision, q.check_structure):
                    with self.assertRaisesRegex(ValueError, 'QUOTE_REVISION'):
                        validate(job)

    def test_96_segments_and_timing(self):
        job = dict(self.job, writing_review_revision='96')
        clips = job['segments']
        clips.extend(copy.deepcopy(clips[0]) for _ in range(2))
        q.check_structure(job)
        clips.append(copy.deepcopy(clips[0]))
        with self.assertRaisesRegex(ValueError, 'DURATION'):
            q.check_structure(job)
        clips.extend(copy.deepcopy(clips[0]) for _ in range(6))
        for clip in clips:
            clip.update(duration_seconds=6, planned_seconds=6)
            for n, shot in enumerate(clip['storyboard']):
                shot.update(start_seconds=1.5*n, end_seconds=1.5*(n+1))
                clip['dialogue'][n]['text'] = '鞋' + str(n)
        q.check_structure(job)
        with self.assertRaisesRegex(ValueError, 'SEGMENTS'):
            q.check_structure(dict(job, writing_review_revision='95'))
        with self.assertRaisesRegex(ValueError, 'SEGMENTS'):
            q.check_structure(dict(job, segments=clips + clips[:1]))
        for i in range(4):
            clips[i]['location'] = str(i)
        with self.assertRaisesRegex(ValueError, 'LOCATIONS'):
            q.check_structure(job)
        for i in range(4):
            clips[i]['location'] = '店内柜台'
            clips[i]['dialogue'][0]['speaker'] = str(i)
        with self.assertRaisesRegex(ValueError, 'CAST'):
            q.check_structure(job)

    def review_case(self, revision):
        self.legacy_writer.stop()
        fresh = dict(self.initial)
        initialize_policy(fresh)
        self.assertTrue(q.writing96(fresh))
        job, proof = self.job, self.proof
        job.update(writing_review_revision=revision)
        clips = job['segments']
        if revision == '96':
            fresh['shop_profile']['city'] = '河西'
            fresh['continuity_asset_id'] = 'asset_cast'
            fresh['story95_references'] = dict(cast={'顾客':'asset_cast','师傅':'asset_staff'}, scene='asset_shop', limit=4)
            for i, clip in enumerate(clips):
                clip.update(reference_asset_ids=[f'asset_frame{i}', 'asset_cast', 'asset_staff', 'asset_shop'],
                            reference_roles=['first_frame', 'customer', 'staff', 'scene'])
            clips[1]['storyboard'][1]['action'] = '鞋底挪到乘客身后排队'
            job['writing_story'].update(film_type='生活短剧', style='反差喜剧', absurdity='light', body_service=False)
            for i, j, text, reason in (
                    (1, 0, '鞋底还要买车票？', '顾客质疑鞋底另收费'),
                    (1, 1, '它自己排队了。', '师傅指向单独排队的鞋底'),
                    (1, 2, '那我得买两张票？', '顾客担心多付车费'),
                    (1, 3, '粘好就只算一张。', '师傅解释修好后不再分开'),
                    (2, 1, '走两步试试吧。', '师傅请顾客试走'),
                    (2, 2, '这次没掉下来！', '顾客走动确认鞋底牢固')):
                clips[i]['dialogue'][j]['text'] = text
                proof['lines'][i][j].update(text=text, reason=reason)
            job['quality91_review']['checks'].update({
                'real_world_causality': dict(status='pass', evidence=['鞋底开胶，重新粘合才能正常行走']),
                'opening_three_lines': dict(status='pass', evidence=['顾客问鞋坏的原因，师傅劝留，顾客转而求修']),
                'visible_usage_result': dict(status='pass', evidence=['师傅按住鞋边后开胶处对齐'])})
            middle = clips[1]['storyboard']
            middle[-1]['end_seconds'] = 13
            middle.append(dict(middle[-1], start_seconds=13, end_seconds=15,
                               dialogue_indexes=[], action='顾客瞪着合拢的鞋边'))
        clips[0]['storyboard'][0]['framing'] = '特写'
        last = clips[-1]
        last['dialogue'][0]['text'] = '鞋底已经合上啦！'
        closing = '今天带旧鞋来河西榆木修鞋店修鞋。' if revision == '96' else '今天带旧鞋来榆木修鞋店修鞋。'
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
        if revision == '96':
            standards['blind_retelling']['source_quotes'] = [lines[0], shots[0]['action'], shots[-1]['action']]
            standards['creative_choice'].update(film_type='生活短剧', style='反差喜剧', absurdity='light',
                                                 body_service=False, reason='日常修鞋适合轻喜剧')
            standards['reaction'].update(shot=9, action=shots[8]['action'], reason='顾客对修好鞋子感到意外')
            standards['ending_visual'].update(mode='back_in_store', action=shots[-1]['action'], reason='柜台前顾客排队')
            standards['two_twists'].update(shots=[8,14], actions=[shots[7]['action'], shots[-1]['action']],
                                           reason='鞋能修好，排队的人也想修')
            standards['sharing'].update(recipient='旧鞋开胶的朋友', reason='朋友也不知道可以修鞋')
            budget = standards['budget']
            budget.update(video=180, reference_images=20, first_frames=40, retries=60,
                          authorized_credits=300, authorization_source='fixture', reason='三段视频并预留重出一次')
            for change in (dict(retries=61), dict(authorized_credits=299), dict(first_frames=None),
                           dict(authorization_source=''), dict(retries=True)):
                standards['budget'] = dict(budget, approved=True, **change)
                self.assertNotEqual(q.review_status(job)['status'], 'ready')
            standards['budget'] = budget
            for key in set(standards) - set(q.CHECKS95):
                value = standards.pop(key)
                self.assertNotEqual(q.review_status(job)['status'], 'ready', key)
                standards[key] = value
        result = q.review_status(job)
        self.assertEqual(result['status'], 'ready', result.get('missing_fields'))
        if revision == '96':
            self.check_compact96(job)
        if revision == '95':
            self.legacy_writer.start()
            fresh['writing_review_revision'] = '95'
        self.save(dict(fresh, material_analysis=analysis()))
        for step in (1, 2, 3):
            advance(self.path, step)
        self.save(dict(read(self.path), writing_story=job['writing_story']))
        advance(self.path, 4)
        self.save(dict(read(self.path), segments=clips, reversals=job['reversals']))
        fifth = advance(self.path, 5)
        self.assertEqual(fifth['writing_review_revision'], revision)
        actual = bind(read(self.path))
        current = actual['quality91_review']
        current['checks'] = report['checks']
        if revision == '96':
            import story95
            history = fifth['story95_history']['report_template']
            history.update(source='fixture inventory', coverage='complete_project', reviewer='fixture',
                           isolated=True, current=dict(cause='开胶', relationship='师徒', reversal='鞋底买票'))
            for row in history['examples'].values():
                for key, item in row.items():
                    item.update(same=False, reason='fixture comparison '+key)
            current['story95_history'] = history
            current['story95'] = dict(mechanisms=['物品拟人','身份揭示'], store_shot=1, change_shot=2,
                                      area='河西', area_source='fixture')
            current['checks'].update({k:dict(status='pass', evidence=['fixture evidence '+k]) for k in story95.SEMANTICS})
        current['writing_checks'] = dict(proof, draft_sha256=current['draft_sha256'])
        self.save(actual)
        advance(self.path, 6)
        fields = q.quote_fields(read(self.path), job['film_run_id'])
        if revision == '96':
            from writing_evidence import record_summary, segment_digest
            from film_recovery import pending_events
            from pathlib import Path
            record_summary(Path(__file__).parent, self.path, read(self.path),
                           fields[0]['writing_draft_sha256'], {}, reviewed=True)
            receipt = [e['writing_evidence'] for e in pending_events(self.path)
                       if 'writing_evidence' in e][-1]['review96']
            self.assertEqual(receipt['segments'], [segment_digest(f, bind_board=True) for f in fields])
            self.assertEqual(receipt['story95']['example_count'], 6)
            reviewed = read(self.path)
            with patch.dict(reviewed['quality91_review']['writing_checks']['standards']['closing_service_place_time'], place='', time=''):
                self.assertEqual(q.review_status(reviewed)['status'], 'ready')
            self.assertEqual(receipt['revision'], fields[0]['toolkit_revision'])
            self.assertEqual(fields[0]['toolkit_version'], '3.1.96')
            for changed in (dict(dialogue=[]), dict(reference_asset_ids=[]), dict(reference_roles=[]),
                            dict(continuity_asset_id='asset_changed')):
                self.assertNotEqual(receipt['segments'][0], segment_digest(dict(fields[0], **changed), bind_board=True))
        if revision == '96':
            self.check_continuation(read(self.path), fields)
            self.check_upgrade94(read(self.path), fields)
            self.check_legacy96(read(self.path))
        self.assertTrue(all(f['writing_policy_revision'] == '92' and f['film_segment_count'] == 3
                            and f.get('writing_review_revision') == ('96' if revision == '96' else None)
                            for f in fields))
        before = self.path.read_bytes()
        self.assertIsNone(prepare(self.path))
        self.assertEqual(self.path.read_bytes(), before)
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

    def check_continuation(self, job, fields):
        from film_writing import route
        from film_review_audit import check_first_segment, sha256
        first, second = job['segments'][:2]
        first.update(task_no='task_123456789abc', file='first.mp4', quote_id='original',
                     generation_quote=dict(fields[0], quote_fingerprint='a'*64))
        self.assertEqual(route(job), 'guided')
        self.assertEqual(completed(job), 6)
        self.assertEqual(q.draft_sha256(job), fields[0]['writing_draft_sha256'])
        with self.assertRaisesRegex(ValueError, 'FIRST_SEGMENT_REVIEW_REQUIRED'):
            check_first_segment(job, self.path.parent)
        source = self.path.parent / first['file']
        source.write_bytes(b'local receipt binding only')
        job['first_segment_review'] = dict(film_run_id=job['film_run_id'], draft_sha256=q.draft_sha256(job),
            segment=1, status='pass', task_no=first['task_no'], file=first['file'], observation='fixture',
            sha256=sha256(source))
        check_first_segment(job, self.path.parent)
        original = read(self.path)
        self.save(job)
        try:
            self.assertIsNone(prepare(self.path))
            self.assertEqual(read(self.path), job)
        finally:
            self.save(original)
        current = q.quote_fields(job, job['film_run_id'])
        self.assertTrue(current[0]['recovery_only'])
        self.assertEqual(current[1:], [dict(field, resume_from_task=first['task_no']) for field in fields[1:]])
        with self.assertRaisesRegex(ValueError, 'RECOVERY_ONLY'):
            q.generation_arguments(job, first, {})
        with self.assertRaisesRegex(ValueError, 'RECOVERY_ONLY'):
            q.video_request(job, current[0], {})
        self.assertEqual(q.generation_arguments(job, second, {})['film_segment_number'], 2)
        request = q.video_request(job, current[1], dict(prompt='Repair', reference_asset_ids=current[1]['reference_asset_ids'],
                                                        continuity_asset_id='asset_cast'))
        self.assertEqual(request['quote_request']['arguments']['film_segment_number'], 2)
        second['dialogue'][0]['text'] += '改动'
        self.assertEqual(route(job), 'resume')
        with self.assertRaisesRegex(ValueError, 'RECOVERY_ONLY'):
            q.quote_fields(job, job['film_run_id'])

    def check_upgrade94(self, job, fields):
        from film_writing import material, story_receipt, route
        from writing_evidence import record_summary
        from unittest.mock import patch
        report = job['quality91_review']
        proof = report['writing_checks']['standards']['blind_retelling']
        quotes = proof.pop('source_quotes')
        report['independent_context']['sha256'] = q.sha256(q.review_context(job, legacy_context=True))
        job['story_receipt'] = story_receipt(job)
        job['writing_steps'][5] = q.sha256(material(job, 6))
        pending = q.review_status(job)
        self.assertEqual(pending['next_action'], 'supplement_blind_retelling_source_quotes_then_step_6')
        self.assertEqual(len(pending['missing_fields']), 1)
        corrected = copy.deepcopy(job)
        corrected['quality91_review']['writing_checks']['standards']['blind_retelling']['source_quotes'] = quotes
        self.assertEqual(completed(corrected), 5)
        self.assertEqual(q.review_status(corrected)['status'], 'ready')
        first = job['segments'][0]
        first.update(task_no='task_123456789abc', file='first.mp4')
        self.assertEqual(route(job), 'guided')
        self.assertEqual(completed(job), 6)
        self.assertEqual(q.draft_sha256(job), fields[0]['writing_draft_sha256'])
        current = q.quote_fields(job, job['film_run_id'])
        self.assertTrue(current[0]['recovery_only'])
        self.assertEqual(current[1]['resume_from_task'], first['task_no'])
        with patch('writing_evidence.record_external_event') as emit:
            record_summary(None, self.path, job, q.draft_sha256(job), {}, reviewed=True)
            self.assertNotIn('review96', emit.call_args.kwargs['writing_evidence'])
        report['independent_context']['sha256'] = 'f'*64
        self.assertEqual(route(job), 'resume')

    def check_legacy96(self, saved):
        from film_writing import material, story_receipt
        import story95
        saved['task_no'] = 'task_123456789abc'
        report = saved['quality91_review']
        # Reconstruct a pre-3.1.95 receipt without the new reference board or story evidence.
        del saved['story95_revision'], saved['story95_references']
        del report['story95'], report['story95_history']
        for key in story95.SEMANTICS:
            del report['checks'][key]
        report['writing_checks']['draft_sha256'] = report['draft_sha256'] = q.draft_sha256(saved)
        saved['writing_steps'][4] = q.sha256(material(saved, 5))
        context = q.review_context(saved)
        context.pop('opening_three_lines')
        context.pop('semantic_checks')
        for key in q.refs96.SEMANTICS:
            context['checklist'].remove(key)
            del report['checks'][key]
        report['independent_context']['sha256'] = q.sha256(context)
        self.assertEqual(q.review_status(saved)['status'], 'blocked')
        saved['story_receipt'] = story_receipt(saved)
        saved['writing_steps'][5] = q.sha256(material(saved, 6))
        self.assertEqual(q.review_status(saved)['status'], 'ready')
        report['reviewer'] = 'changed'
        self.assertEqual(q.review_status(saved)['status'], 'blocked')

    def check_compact96(self, original):
        self.check_new_guards(original)
        job = copy.deepcopy(original)
        report = job['quality91_review']
        proof = report['writing_checks']
        standards = proof['standards']
        for key in ('customer_request', 'customer_speaker', 'customer_location', 'customer_interaction',
                    'usage_action', 'usage_result', 'closing_destination'):
            del proof[key]
        for row in proof['lines']:
            for item in row:
                del item['text']
        for item in standards.values():
            for key in ('cause', 'solution', 'line', 'lines', 'after_lines', 'results', 'actions', 'framing', 'action'):
                item.pop(key, None)
        del report['action_evidence']['closing_lines']
        before = copy.deepcopy(job)
        self.assertEqual(q.review_status(job)['status'], 'ready')
        self.assertEqual(job, before)
        for key in q.refs96.SEMANTICS:
            check = report['checks'][key]
            check['status'] = 'unknown'
            self.assertEqual(q.review_status(job)['status'], 'blocked')
            check['status'] = 'fail'
            self.assertEqual(q.review_status(job)['next_action'], 'revise_once')
            check['status'] = 'pass'
        proof['usage_action'] = '仅摆在角落'
        self.assertEqual(q.review_status(job)['status'], 'blocked')
        del proof['usage_action']
        last = job['segments'][-1]
        last['dialogue'][-1]['text'] = '我先私信淡滨尼松间头疗，约下班后来做头疗'
        standards['blind_retelling']['source_quotes'][-1] = last['dialogue'][-1]['text']
        last['storyboard'][-2]['start_seconds'] = last['storyboard'][-3]['end_seconds'] = 7
        job['shop_profile']['name'] = '松间头疗'
        proof['closing_action'] = '私信淡滨尼松间头疗'
        standards['closing_service_place_time'].update(service='头疗', place='淡滨尼', time='下班后')

        def bind_current():
            proof['draft_sha256'] = report['draft_sha256'] = q.draft_sha256(job)
            report['independent_context']['sha256'] = q.sha256(q.review_context(job))

        bind_current()
        self.assertEqual(q.review_status(job)['status'], 'ready')
        proof['closing_action'] = '松间头疗'
        self.assertEqual(q.review_status(job)['status'], 'blocked')
        proof['closing_action'] = '私信'
        last['dialogue'][1]['text'] = job['segments'][0]['dialogue'][1]['text'] + '！'
        bind_current()
        result = q.review_status(job)
        self.assertEqual(result['next_action'], 'revise_once')
        self.assertIn('重复对白', str(result['writing_fixes']))
        report['writing_checks'] = {}
        result = q.review_status(job)
        self.assertGreater(result['issue_group_count'], 5)
        self.assertEqual(result['remaining_issue_group_count'], result['issue_group_count'] - 5)
        self.assertEqual(len(result['repair_examples']), 5)
        self.assertTrue(all(result['repair_examples'].values()))
        self.assertLessEqual(len(result['missing_fields']) + len(result['writing_fixes']), 5)

    def check_new_guards(self, original):
        job = copy.deepcopy(original)
        report = job['quality91_review']
        proof = report['writing_checks']
        standards = proof['standards']
        self.assertTrue(q.review_status(job)['duration_target_warning'])  # 45 / 1.25
        for key, reason in [('real_world_causality', '现实因果不成立'), ('visible_usage_result', 'No visible result')]:
            check = report['checks'][key]
            check['reason'] = reason
            self.assertEqual(q.review_status(job)['next_action'], 'review_required')
            del check['reason']
        quotes = standards['blind_retelling']['source_quotes']
        quotes.reverse()
        self.assertNotEqual(q.review_status(job)['status'], 'ready')
        quotes.reverse()
        last = job['segments'][-1]['dialogue'][-1]
        name = job['shop_profile']['name']
        closing = last['text'].replace(name, '')
        last['text'] = proof['lines'][-1][-1]['text'] = closing
        proof['lines'][-1][-1]['reason'] = '顾客今天带鞋来修'
        report['action_evidence']['closing_lines'] = [closing]
        standards['closing_service_place_time']['line'] = closing
        standards['resolved_without_repeating_trouble']['after_lines'][-1] = closing
        job['film_form'] = 'shop'
        for overlay, expected in [([], 'blocked'), (['错误店名'], 'blocked'), ([name], 'ready')]:
            job['closing_overlay'] = overlay
            proof['draft_sha256'] = report['draft_sha256'] = q.draft_sha256(job)
            report['independent_context']['sha256'] = q.sha256(q.review_context(job))
            result = q.review_status(job)
            self.assertEqual(result['status'], expected, result.get('missing_fields'))
