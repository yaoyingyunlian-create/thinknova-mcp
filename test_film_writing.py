import json
import tempfile
import unittest
from pathlib import Path
from film_writing import advance, check_ready
from quality91 import preflight
from test_quality91 import draft, bind


class WritingFlowTests(unittest.TestCase):
    def test_no_silent_legacy_or_form_downgrade(self):
        from film_writing import prepare, route
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'job.json'
            for mode in ('genre','event_promo','shop'):
                job = draft(mode)
                with self.assertRaisesRegex(ValueError,'WRITING_STEP_REQUIRED'):
                    preflight(job)
                job.update(script_rules_revision='64', quality_policy_revision='90')
                path.write_text(json.dumps(job),encoding='utf8')
                self.assertEqual(prepare(path)['step'],1)
                restored = json.loads(path.read_text(encoding='utf8'))
                self.assertEqual(restored['script_rules_revision'],'81')
                self.assertEqual(restored['shop_profile'],job['shop_profile'])
                job['segments'][0]['task_id']='task_paid'
                self.assertEqual(route(job),'resume')
                path.write_text(json.dumps(job),encoding='utf8')
                self.assertIsNone(prepare(path))
                self.assertEqual(json.loads(path.read_text(encoding='utf8')),job)
            self.assertEqual(route(dict(film_profile='fiction')), 'other')
            self.assertEqual(route(dict(film_form='shop',customer_intro_request='请介绍门店')), 'customer_directed')

    def test_automatic_progress_is_resumable_before_any_quote(self):
        from automation import assistant_schedule, preflight_store_script
        from film_writing import prepare
        schedule = assistant_schedule()['production']['steps']
        self.assertLess(schedule.index('film-writing'),schedule.index('film-preflight --script-only'))
        self.assertLess(schedule.index('film-preflight --script-only'),schedule.index('get_balance.quote_request'))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'job.json'
            job = draft('genre')
            from test_film_materials93 import analysis
            job.update(material_analysis=analysis(), writing_policy_revision='92', writing_policy_digest='a'*64)
            job.update(script_rules_revision='64', writing_sources=['menu.txt'])
            for card in job['knowledge_cards']:
                card['pain']='开胶'
            path.write_text(json.dumps(job),encoding='utf8')
            with self.assertRaisesRegex(ValueError,'WRITING_STEP_REQUIRED'):
                preflight_store_script(job,{},path.parent,{})
            pending = prepare(path)
            self.assertEqual(pending['step'],3)
            self.assertFalse(pending['creates_task'] or pending['reserves_credits'])
            self.assertEqual(prepare(path),pending)
            job = json.loads(path.read_text(encoding='utf8'))
            self.assertEqual(job['film_profile'],'store_v2')
            self.assertNotIn('project_key',job)
            self.assertEqual(len(job['film_run_id']),32)
            job.update(writing_candidates=[dict(grid=i,audience='客人',scene='路上',pain='开胶',
                       opening_image='掉鞋',reason='看见') for i in (1,2,3)],
                       topic_hook_check=dict(used=False,source='local',reason='none'))
            path.write_text(json.dumps(job),encoding='utf8')
            self.assertEqual(prepare(path)['step'],4)
            self.assertEqual(prepare(path)['opening_type'],prepare(path)['opening_type'])

    def test_quote_requires_same_script_and_revision(self):
        from automation import quoted_generation_args
        from unittest.mock import Mock
        args = dict(writing_draft_sha256='a'*64, quality_policy_revision='91', script_rules_revision='81', film_form='genre')
        client = Mock()
        response = dict(args, quote_only=True, creates_task=False, reserves_credits=False, estimated_credits=10)
        client.tool.return_value = {'generation_quote':response}
        for key in ('writing_draft_sha256','quality_policy_revision','script_rules_revision'):
            value = response.pop(key)
            with self.assertRaisesRegex(RuntimeError,'MCP_WRITING_QUOTE_CHANGED'):
                quoted_generation_args(client,'animate_image',args,{'quote_mode_supported':True})
            response[key] = value
        creation = quoted_generation_args(client,'animate_image',args,{'quote_mode_supported':True})
        self.assertEqual(creation['max_credits'],10)
        self.assertTrue(all(c.args[0]=='get_balance' for c in client.tool.call_args_list))

    def test_event_draw_and_delivery_history(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'.thinknova-toolkit.json').write_text('{}', encoding='utf-8')
            path = root/'job.json'
            job = draft('event_promo')
            job.update(project_key='arena', writing_sources=['event.txt'],
                       topic_hook_check=dict(used=False, source='weekly topics', reason='none current'),
                       writing_candidates=[dict(grid=i,audience='观众',scene=str(i),pain='紧张',
                                                opening_image=str(i),reason='赛场可见') for i in (1,2,3)])
            for card in job['knowledge_cards']:
                card['pain']='紧张'
            ledger = root/'.thinknova'/'creative-review'/(hashlib.sha256(b'arena').hexdigest()+'.json')
            ledger.parent.mkdir(parents=True)
            ledger.write_text(json.dumps({'history':[dict(card_id='card0', grid=1, scene='1',
                                  opening_image='1', opening_type='现场对决', story_structure='甲')]}),encoding='utf-8')
            path.write_text(json.dumps(job),encoding='utf-8')
            for n in (1,2,3):
                result = advance(path,n)
            self.assertEqual(result['selected_card_id'],'card1')
            self.assertEqual(result['choice']['grid'],2)
            self.assertEqual(result['structure'],'乙')
            self.assertNotEqual(result['opening_type'],'现场对决')
            self.assertEqual(result,advance(path,None))
            job=json.loads(path.read_text(encoding='utf-8'))
            job['writing_story']=dict(synopsis='赛前到当天',absurd_element='怪兽')
            path.write_text(json.dumps(job),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'events use none'):
                advance(path,4)

    def test_recent_setup(self):
        from film_writing import repeated_setup
        candidate = dict(scene='desk', audience='family', pain='delay', opening_image='queue')
        old = dict(scene='Desk', opening_image='QUEUE')
        self.assertTrue(repeated_setup(candidate, [old]))
        self.assertFalse(repeated_setup(candidate, [old] + [{}] * 7))
        self.assertFalse(repeated_setup(candidate, [dict(scene='desk')]))

    def test_guided_resume_quote_and_invalidations(self):
        # Exercise the original pre-92 writer and its quote serialization in isolation.
        from unittest.mock import patch
        self.enterContext(patch('film_writing.ordinary', return_value=False))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'job.json'
            job = draft('genre')
            job.update(project_key='fixture', writing_sources=['menu.txt'], topic_hook_check={
                       'source':'local topics file', 'used':False, 'reason':'no current hook'},
                       writing_story={'synopsis':'Customer saves the shoe'},
                       writing_candidates=[dict(grid=i, audience='客人', scene='路上', pain='开胶',
                                                opening_image='掉鞋', reason='能看见') for i in (1,2,3)])
            for c in job['knowledge_cards']:
                c['pain']='开胶'
            path.write_text(json.dumps(job), encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'STEP_REQUIRED'):
                advance(path,2)
            for n in range(1,6):
                self.assertEqual(advance(path,n)['completed'],n)
            job=json.loads(path.read_text(encoding='utf-8'))
            with self.assertRaisesRegex(ValueError,'STEP_REQUIRED: 6'):
                preflight(job)
            path.write_text(json.dumps(bind(job)),encoding='utf-8')
            self.assertEqual(advance(path,6)['completed'],6)
            job=json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(preflight(job)['status'],'ready')
            import toolkit, sys, io
            from contextlib import redirect_stdout
            from unittest.mock import patch
            output=io.StringIO()
            with patch.object(sys,'argv',['toolkit.py','film-preflight',str(path),'--script-only']),redirect_stdout(output):
                self.assertEqual(toolkit.main(),0,output.getvalue())
            result=json.loads(output.getvalue())
            self.assertEqual(result['writing']['completed'],6)
            for i,fields in enumerate(result['video_quote_fields']):
                self.assertEqual(fields['film_run_id'],result['run_id'])
                self.assertEqual(fields['film_segment_number'],i+1)
                self.assertEqual(fields['storyboard'],job['segments'][i]['storyboard'])
                self.assertEqual(fields['writing_draft_sha256'],result['writing']['draft_sha256'])
            from quality91 import video_request
            request = video_request(job, result['video_quote_fields'][0],
                                    dict(prompt='Repair', reference_asset_ids=['asset_first','asset_cast'],
                                         continuity_asset_id='asset_cast', client_request_id='original-request'))
            args = request['quote_request']['arguments']
            self.assertEqual(args['client_request_id'],'original-request')
            self.assertEqual(args['dialogue'],job['segments'][0]['dialogue'])
            job['writing_candidates'][0]['scene']='changed'
            with self.assertRaisesRegex(ValueError,'STEP_REQUIRED: 3'):
                check_ready(job)
