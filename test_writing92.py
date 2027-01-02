import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import quality91 as q
from automation import quoted_generation_args
from film_recovery import film_run_id
from film_writing import advance, initialize_policy, story_summary, read
from test_quality91 import draft, bind


class Writing92Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'job.json'
        self.run_id = film_run_id(self.path)
        self.sidecar = self.path.with_name('.job.json.rule-check.json')
        job = draft('genre')
        job.pop('quality91_review')
        self.clips = job.pop('segments')
        job.update(project_key='fixture', writing_sources=['menu.txt'],
                   topic_hook_check=dict(used=False, source='local', reason='no hook'),
                   writing_candidates=[dict(grid=i, audience='顾客', scene='车站', pain='开胶',
                                            opening_image='鞋底掉了', reason='具体') for i in (1,2,3)])
        for card in job['knowledge_cards']:
            card['pain'] = '开胶'
        self.save(job)
        self.story = dict(synopsis='修鞋', absurd_element='鞋底要另买车票', escalations=['排队','买票','查票'],
                          product_resolution='粘好鞋底', final_twist='下一位的鞋带也要票')

    def save(self, job):
        self.path.write_text(json.dumps(job), encoding='utf-8')

    def snapshot(self, **override):
        snap = dict(source='get_content_rules', project_key='fixture', writing_policy_revision='92',
                    writing_policy_digest='b'*64)
        snap.update(override)
        self.sidecar.write_text(json.dumps(dict(run_id=self.run_id, project_key='fixture', snapshot=snap)), encoding='utf-8')

    def test_old_or_other_project_snapshot_blocked(self):
        for data in (None, dict(writing_policy_revision=None), dict(project_key='wrong'), dict(writing_policy_digest='?')):
            if data is not None:
                self.snapshot(**data)
            with self.assertRaisesRegex(ValueError, 'WRITING_POLICY'):
                advance(self.path, 1)
        self.snapshot()
        self.save(dict(read(self.path), writing_policy_revision='92', writing_policy_digest='a'*64))
        with self.assertRaisesRegex(ValueError, 'CHANGED'):
            advance(self.path, 1)
        self.assertEqual(read(self.path)['writing_policy_digest'], 'a'*64)

    def test_old_and_special_forms(self):
        from film_writing import route, require_new_quote
        for mode in ('shop', 'genre'):
            for field in ('clips', 'segments'):
                job = dict(read(self.path), film_form=mode, writing_version='0.2', writing_steps=['old'],
                           writing_policy_revision='92', writing_review_revision='95',
                           quality91_review={'status':'ready'}, **{field: self.clips})
                job[field][0]['generation_quote'] = {'script_rules_revision':'81'}
                self.assertEqual(route(job), 'guided')
                with self.assertRaisesRegex(ValueError, '96_REQUIRED'):
                    require_new_quote(job)
                initialize_policy(job)
                self.assertTrue(q.writing96(job))
                for receipt in (dict(quote_fingerprint='a'*64), dict(quote_id='original'),
                                dict(quote_only=True, creates_task=False, reserves_credits=False, estimated_credits=60)):
                    job[field][0]['generation_quote'] = receipt
                    job['writing_review_revision'] = '94'
                    self.assertEqual(route(job), 'resume')
                    initialize_policy(job)
                    self.assertEqual(job['writing_review_revision'], '94')
                del job[field][0]['generation_quote']
        for values in (dict(task_no='task_123456789abc'), dict(quote_id='existing'), dict(film_form='music_brand'),
                       dict(film_form='event_promo'), dict(shop_profile={'category':'event_promo'})):
            job = dict(read(self.path), **values)
            initialize_policy(job)
            self.assertNotIn('writing_policy_revision', job)

    def test_local_receipts_never_authorize_new_quotes(self):
        for mode in ('shop', 'genre'):
            for receipt in (dict(quote_id='local-only'), dict(quote_fingerprint='a'*64),
                            dict(task_no='task_123456789abc')):
                for nested in (False, True):
                    job = draft(mode)
                    if nested:
                        job['segments'][0]['generation_quote'] = receipt
                    else:
                        job.update(receipt)
                    self.save(job)
                    before = self.path.read_bytes()
                    state = advance(self.path, None)
                    self.assertFalse(state['new_quote_allowed'])
                    self.assertEqual(state['next_action'], 'verify_original_quote_or_task_on_server')
                    self.assertEqual(self.path.read_bytes(), before)
                    for fn, args in ((q.preflight, (job,)), (q.quote_fields, (job, self.run_id)),
                                     (q.video_request, (job, {}, {})),
                                     (q.generation_arguments, (job, job['segments'][0], {}))):
                        with self.assertRaisesRegex(ValueError, 'SNAPSHOT_RECOVERY_ONLY'):
                            fn(*args)

    def test_manual_binding_and_rewrite_once(self):
        # Exercise the original v92 contract without migrating this fixture to the v96 writer.
        from unittest.mock import patch
        self.enterContext(patch('film_writing.ordinary', return_value=False))
        from test_film_materials93 import analysis
        self.save(dict(read(self.path), material_analysis=analysis(), writing_policy_revision='92', writing_policy_digest='a'*64))
        for i in (1,2,3):
            advance(self.path,i)
        self.assertIn(read(self.path)['opening_type'], read(Path(__file__).parent/'rules'/'writing-openings.json')['ordinary'])
        story = dict(self.story, film_type='生活', style='写实', absurdity='light', body_service=False)
        del story['absurd_element']
        self.save(dict(read(self.path), writing_story=story))
        with self.assertRaisesRegex(ValueError,'REVISE_ONCE'):
            advance(self.path,4)
        self.save(dict(read(self.path), writing_story=dict(story, synopsis='改过的故事')))
        summary = advance(self.path,4)['writing_summary']
        self.assertEqual(summary['rewrite_count'],1)
        self.assertEqual(summary['warnings'],['WRITING_PREMISE_MISSING'])
        self.assertNotIn('absurd_element',read(self.path)['writing_story'])

    def test_wrong_run_and_legacy_receipt(self):
        self.snapshot()
        self.sidecar.write_text(json.dumps(dict(read(self.sidecar),run_id='c'*32)), encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'SNAPSHOT_MISMATCH'):
            advance(self.path,1)
        self.save(dict(read(self.path), quote_id='legacy-original'))
        self.assertEqual(advance(self.path,1)['status'],'resume_original')
        self.assertNotIn('writing_policy_revision',read(self.path))

    def test_recent_and_alternative(self):
        with self.assertRaisesRegex(ValueError, 'REPEATED'):
            story_summary(self.story, [dict(premise=self.story['absurd_element'])], {})
        alt = dict(self.story, mode='misunderstanding', misunderstanding='忘买票')
        self.assertTrue(story_summary(alt, [], {})['warnings'])
        self.assertFalse(story_summary(dict(alt, alternative_reason='写实'), [], {})['warnings'])

    def test_six_steps_mixed_durations(self):
        # Recreate the original 92 writer for this legacy contract only.
        from unittest.mock import patch
        self.enterContext(patch('film_writing.ordinary', return_value=False))
        self.save(dict(read(self.path), writing_policy_revision='92', quality_policy_revision='91',
                       script_rules_revision='81'))
        self.snapshot()
        for i in (1,2,3):
            advance(self.path,i)
        self.save(dict(read(self.path), writing_story=self.story))
        advance(self.path,4)
        for clip, seconds in zip(self.clips, (10,9,15)):
            clip.update(duration_seconds=seconds, planned_seconds=seconds)
            count = 3 if seconds < 13 else 4
            for k in ('dialogue','storyboard'):
                clip[k] = clip[k][:count]
            for i, shot in enumerate(clip['storyboard']):
                shot.update(start_seconds=i*seconds/count, end_seconds=(i+1)*seconds/count)
        self.save(dict(read(self.path), segments=self.clips, reversals=[dict(shot=i,result=str(i)) for i in (2,4,6,8)]))
        advance(self.path,5)
        job = bind(read(self.path))
        job['quality91_review']['checks'] = {k:dict(status='pass', evidence=['fixture']) for k in q.checks(job)}
        self.save(job)
        advance(self.path,6)
        job = read(self.path)
        fields = q.quote_fields(job, self.run_id)
        import contextlib, io, toolkit
        from unittest.mock import patch
        output = io.StringIO()
        with patch('sys.argv', ['toolkit.py','film-preflight',str(self.path),'--script-only']), contextlib.redirect_stdout(output):
            toolkit.main()
        result = json.loads(output.getvalue())
        self.assertEqual(result['status'], 'ready', str(result)[:500])
        self.assertEqual(result['video_quote_fields'], fields)
        self.assertEqual(result['writing']['writing_policy_revision'], '92')
        self.assertEqual(result['writing']['version'], '0.2')
        self.assertEqual(result['materials']['status'], 'degraded')
        from film_recovery import pending_events
        reports = [row['writing_evidence'] for row in pending_events(self.path) if 'writing_evidence' in row]
        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0]['escalations'], 3)
        self.assertNotIn(self.story['final_twist'], json.dumps(reports, ensure_ascii=False))
        self.assertEqual([r['duration_seconds'] for r in fields], [10,9,15])
        self.assertEqual(len({r['writing_draft_sha256'] for r in fields}), 1)
        for r in fields:
            self.assertEqual(r['writing_policy_digest'],'b'*64)
            self.assertEqual(r['writing_policy_revision'],'92')
        self.snapshot(writing_policy_digest='e'*64)
        with self.assertRaisesRegex(ValueError, 'CHANGED'):
            advance(self.path,None)
        job['segments'][0]['duration_seconds'] = 9
        with self.assertRaisesRegex(ValueError, 'DURATION'):
            q.check_structure(job)

    def test_saved_duration_only_with_matching_quote(self):
        job = dict(read(self.path), segments=self.clips, writing_policy_revision='92',
                   writing_policy_digest='b'*64, script_rules_revision='81', quality_policy_revision='91',
                   reversals=[dict(shot=i,result=str(i)) for i in (2,4,6,8)])
        clip = self.clips[0]
        clip.update(duration_seconds=12, planned_seconds=12)
        for i, shot in enumerate(clip['storyboard']):
            shot.update(start_seconds=i*3, end_seconds=(i+1)*3)
        with self.assertRaisesRegex(ValueError, 'DURATION'):
            q.check_structure(job)
        clip['generation_quote'] = dict(writing_policy_revision='92', writing_policy_digest='b'*64,
                                        configured_video_specification=dict(duration_seconds=12))
        q.check_structure(job)
        clip['generation_quote']['configured_video_specification']['duration_seconds'] = 15
        with self.assertRaisesRegex(ValueError, 'DURATION'):
            q.check_structure(job)

    def test_ordinary_capacity_and_options(self):
        from store_film import dialogue_seconds92, check_dialogue_capacity
        from store_storyboard import writing_seconds, validate_segment
        self.assertEqual(writing_seconds({}), (6,7,8,9,10,15))
        self.assertEqual(writing_seconds(dict(supported_options=dict(duration_seconds=[5,7,11,15]))), (7,15))
        self.assertEqual(writing_seconds(dict(supported_options=dict(duration_seconds=[12]))), ())
        lines = [dict(speaker='A', text='鞋'*18+'，Ａ１２！'), dict(speaker='A', text='还差五个字')]
        self.assertAlmostEqual(dialogue_seconds92(lines, 'zh-CN'), 26/4.5 + .25)
        self.assertAlmostEqual(dialogue_seconds92([dict(text='Ａﬂ７...')], 'zh'), 4/4.5)
        self.assertLess(dialogue_seconds92([dict(text='Please bring these shoes tomorrow.')], 'en-US'), 3)
        self.assertIsNone(dialogue_seconds92([dict(text='ขอบคุณ')], 'th'))
        clip = dict(duration_seconds=6, writing_policy_revision='92', dialogue=lines)
        with self.assertRaisesRegex(ValueError, 'segment 2, line 2.*over'):
            check_dialogue_capacity(clip, 2, 'zh')
        for seconds in writing_seconds({}):
            clip.update(dialogue=lines[:1], duration_seconds=seconds, planned_seconds=seconds,
                        storyboard=[dict(self.clips[0]['storyboard'][0], end_seconds=seconds)])
            validate_segment(clip, 1, 'zh', seconds)
        clip['storyboard'][0]['end_seconds'] = 4
        with self.assertRaisesRegex(ValueError, 'segment 1, line 1'):
            check_dialogue_capacity(clip, 1, 'zh')

    def test_old_server_cannot_create(self):
        args = dict(writing_policy_revision='92', writing_policy_digest='b'*64, duration_seconds=12,
                    quality_policy_revision='91', script_rules_revision='81', film_form='genre', writing_draft_sha256='a'*64)
        client = Mock()
        client.tool.return_value = dict(generation_quote=dict(quote_only=True, creates_task=False,
                                                              reserves_credits=False, estimated_credits=1))
        with self.assertRaisesRegex(RuntimeError,'MCP_WRITING_QUOTE_CHANGED'):
            quoted_generation_args(client,'animate_image',args,dict(quote_mode_supported=True))
        self.assertEqual(client.tool.call_count,1)
        self.assertEqual(client.tool.call_args.args[0], 'get_balance')
