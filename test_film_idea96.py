"""Synthetic head-spa draft; no MCP, provider, quote or credit calls."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import film_writing as w
from test_film_materials93 import analysis
from test_quality91 import draft


class Idea96Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'job.json'
        self.idea = dict(code='SPA01', trouble='顾客带着三部手机来头疗', escalation='电话逐个响起',
                         cast='顾客和师傅', scene='头疗室', resolution='放下手机体验头疗', twist='师傅的手机响了')
        j = self.job = draft('genre')
        j.pop('quality91_review')
        j.update(project_key='fixture', selected_card_id='spa', writing_sources=['说明.md'], material_analysis=analysis('service'),
                 writing_policy_revision='92', writing_policy_digest='b'*64, film_idea=self.idea,
                 continuity_asset_id='asset_shop', story95_references=dict(
                     cast={'顾客':'asset_a', '师傅':'asset_b'}, scene='asset_shop', limit=4))
        fact = '师傅轻按头部'
        j['shop_profile'].update(name='松风头疗', featured_service='头疗',
                                 confirmed_facts=dict(methods_and_reasons=[fact]))
        j['knowledge_cards'] = [dict(id='spa', fact=fact, source='说明.md', audience='顾客',
            fact_reference=dict(group='methods_and_reasons', index=0), situation='体验头疗',
            pain='总被电话打断', visible_action=fact, visible_result='顾客闭眼微笑', limitations=['只展示体验，不承诺疗效'])]
        j['writing_story'] = dict(synopsis='头疗时谁最忙', mode='misunderstanding', misunderstanding='顾客是老板',
            alternative_reason='三部手机让人误会', escalations=['铃响','按掉又响','三机齐响'],
            film_type='生活短剧', style='反差喜剧', absurdity='none', body_service=True,
            product_resolution=self.idea['resolution'], final_twist=self.idea['twist'])
        lines = ['电话又响了！','先放这儿吧。','师傅，能做头疗吗？','您是老板吧？',
                 '三部一起响了！','您有三家公司？','我是修手机的。','先试试头疗吧。',
                 '终于清静了。','怎么还有铃声？','这回不是我的。','今天我也来松风头疗做头疗吧。']
        actions = ['掏手机','指桌面','顾客再掏一部手机递给师傅','师傅瞪眼','三机齐响','师傅比三','展示维修单',
                   fact+'，顾客闭眼微笑','顾客闭眼休息','师傅摸口袋','顾客摊手','师傅关机']
        for i, clip in enumerate(j['segments']):
            clip.update(location=self.idea['scene'], appearing_cast=['顾客','师傅'],
                        reference_asset_ids=[f'asset_frame{i}','asset_a','asset_b','asset_shop'],
                        reference_roles=['first_frame','customer','staff','scene'])
            for n, (line, shot) in enumerate(zip(clip['dialogue'], clip['storyboard'])):
                line['text'] = lines[4*i+n]
                shot.update(action=actions[4*i+n], start_seconds=3*n, end_seconds=3*n+3)
            clip['storyboard'].append(dict(shot, start_seconds=12, end_seconds=15,
                                            dialogue_indexes=[], action=['顾客翻包','顾客放下手机','师傅坐上邻座'][i]))
        middle = j['segments'][1]['storyboard']
        middle[2]['framing'] = '特写'
        middle[3]['end_seconds'] = middle[4]['start_seconds'] = 13
        middle[4]['action'] = '师傅看着维修单愣住'
        j['reversals'] = [dict(shot=n, result=actions[k]) for n,k in [(1,0),(3,2),(6,4),(9,7)]]
        self.save(j)

    def save(self, job):
        self.path.write_text(json.dumps(job, ensure_ascii=False), encoding='utf-8')

    def script_only(self, expected):
        import toolkit
        with patch('sys.argv', ['toolkit.py', 'film-preflight', str(self.path), '--script-only']), \
                patch.object(toolkit, 'emit') as output:
            code = toolkit.main()
        result = output.call_args.args[0]
        self.assertEqual(code, expected, result)
        return result

    def test_single_draft(self):
        with patch('film_writing.random.SystemRandom', side_effect=AssertionError):
            w.advance(self.path, 1)
            w.advance(self.path, 2)
            self.assertNotIn('writing_candidates', str(w.step_context(self.path)['next']))
            state = w.batch_check(self.path)
        self.assertEqual(state['completed'], 5, state)
        self.assertEqual(state['film_idea'], self.idea)
        self.assertEqual(state['choice']['pain'], self.idea['trouble'])
        pending = self.script_only(2)
        self.assertEqual(pending['step'], 6, pending)
        self.assertFalse(pending['creates_task'] or pending['reserves_credits'])
        job = w.read(self.path)
        self.assertEqual(job['shop_profile'], self.job['shop_profile'])
        job['film_idea']['twist'] = '手机没电了'
        self.assertEqual(w.completed(job), 2)

    @staticmethod
    def review_fixture(context, report):
        """Simulated reader receives only the exported draft context and blank review fields."""
        clips = context['draft']['segments']
        shots = [s['action'] for c in clips for s in c['storyboard']]
        lines = [d['text'] for c in clips for d in c['dialogue']]
        report['checks'] = {k: dict(status='pass', evidence=['synthetic SPA shot 9: ' + k])
                            for k in context['checklist']}
        p = report['writing_checks']
        p.update(customer_speaker='顾客', customer_segment=1, customer_line=3, customer_request=lines[2],
                 customer_is_buyer=True, customer_location='头疗室', customer_interaction=shots[2],
                 customer_reason='顾客向师傅提出到店头疗请求', usage_segment=2, usage_shot=4,
                 usage_action=shots[8], usage_object='头部', usage_result='顾客闭眼微笑',
                 usage_reason='轻按时顾客以微笑回应，不作疗效承诺', closing_destination='松风头疗',
                 closing_action='做头疗', closing_reason='师傅也想在松风头疗体验服务')
        for row, clip in zip(p['lines'], clips):
            for line, shot in zip(row, clip['storyboard']):
                line.update(complete=True, short_reason='现场短答', reason='对白配合动作：'+shot['action'])
        s = p['standards']
        s['causal_chain'].update(reason='来电打断休息，放下手机接受服务')
        s['opening_two_lines'].update(reason='先响铃再接话示意搁下手机')
        s['three_new_consequences'].update(reason='从一部到第二部再到三机齐响')
        s['reveal_closeup'].update(shot=8, framing='特写', action=shots[7], clue=lines[0], reason='维修单解释多部手机')
        s['service_steps'].update(shots=[9], actions=[shots[8]], reason='一个镜头展示手部动作')
        s['local_language'].update(locale='普通话', expression='师傅', reason='顾客使用日常称谓')
        s['resolved_without_repeating_trouble'].update(reason='铃声来源已转向师傅')
        s['closing_service_place_time'].update(service='头疗', place='松风头疗', time='今天', reason='师傅也要体验头疗')
        s['silent_epilogue'].update(reason='坐上邻座延续角色倒转')
        s['blind_retelling'].update(trouble='多台电话轮番打断顾客', discovery='手机属于待修物品',
            ending='接待者也想休息', source_quotes=[lines[0], shots[8], shots[-1]], reason='用行动交代双方身份')
        s['creative_choice'].update(reason='身体服务只用生活误会')
        s['reaction'].update(shot=10, action=shots[9], reason='看单据后意外停顿')
        s['ending_visual'].update(mode='back_in_store', reason='最后仍在店内邻座')
        s['two_twists'].update(shots=[8,15], actions=[shots[7], shots[-1]], reason='身份误会后主客互换')
        s['sharing'].update(recipient='工作电话不断的朋友', reason='来电打扰引起共鸣')
        s['budget'].update(video=180, reference_images=20, first_frames=40, retries=60,
                           authorized_credits=300, authorization_source='synthetic-only', reason='三段及一次重出预算')
        report['story95'] = dict(mechanisms=['维修单揭露身份','师傅转为顾客'], store_shot=3, change_shot=9)

    def test_market_dialogue_advisory_only(self):
        """Operations sample, original lines re-timed for the segment speech budget."""
        import quality91 as q
        from test_quality91 import bind
        j = self.job
        j.pop('reversals')
        j['writing_story'] = dict(synopsis='头转不回来，鱼贩却以为顾客在讲价')
        j['film_idea'].update(trouble='脖子僵硬', escalation='摊主接连降价', cast='安哥、鱼贩、菜档老板、师傅、太太',
                              scene='鱼档、店内', resolution='体验肩颈服务', twist='第二天恢复原价')
        cast = j['story95_references']['cast'] = {n:f'asset_person{i}' for i,n in
            enumerate(['安哥','鱼贩','菜档老板','师傅','太太'])}
        j['story95_references']['limit'] = 5
        groups = [
            [('安哥','这条怎样卖？哎哟，脖子硬到……','歪头指鱼'),
             ('鱼贩','今天一条鱼都还没卖出去，安哥，帮我开个张啦！','招呼安哥'),
             ('鱼贩','便宜一点给你啦，拿回去煮，很新鲜的！','弯腰递鱼')],
            [('鱼贩','这样还不满意啊？好啦，再减一点！','蹲低'),
             ('菜档老板','安哥，我这边的菜也减，一起拿回去啦！','举菜'),
             ('鱼贩','连这条我留着今晚吃的，也送给你啦！','塞鱼进篮')],
            [('安哥','我头转不回来。','转头'),
             ('鱼贩','不要不回来！好啦，再减给你！','挥手降价'),
             ('师傅','','师傅轻按头部'), ('安哥','哎，现在这样转，舒服多了咯！','转头微笑')],
            [('鱼贩','今天满意了？那就原价。','指价签'), ('太太','','太太把安哥的头轻轻推歪')]]
        j['segments'] = []
        for i, group in enumerate(groups):
            names = sorted({n for n,_,_ in group} | {'安哥'})
            clip = dict(location='鱼档' if i != 2 else '店内', appearing_cast=names,
                        reference_asset_ids=[f'asset_frame{i}', *(cast[n] for n in names), 'asset_shop'],
                        reference_roles=['first_frame'] + ['cast']*len(names) + ['scene'],
                        dialogue=[], storyboard=[], duration_seconds=15, planned_seconds=15)
            start = 0
            for (speaker,line,action), end in zip(group, [[4,10,15],[5,10,15],[2,6,10,15],[7,15]][i]):
                if line:
                    clip['dialogue'].append(dict(speaker=speaker,text=line))
                clip['storyboard'].append(dict(start_seconds=start,end_seconds=end,action=action,framing='中景',
                    sound='现场声',dialogue_indexes=[len(clip['dialogue'])] if line else []))
                start = end
            j['segments'].append(clip)
        self.save(j)
        pending = self.script_only(2)
        self.assertEqual(pending['step'], 6, pending.get('detail'))
        j = w.read(self.path)
        history = w.advance(self.path, 5)['story95_history']['report_template']
        report = bind(j)['quality91_review']
        report['checks'] = {k:dict(status='pass',evidence=['fixture '+k]) for k in q.checks(j)}
        report['writing_checks']['standards']['budget'].update(video=240, reference_images=20, first_frames=40,
            retries=0, authorized_credits=300, authorization_source='synthetic-only', reason='四段，不含重出')
        history.update(source='synthetic-only', coverage='complete_project', reviewer='fixture-only', isolated=True,
                       current=dict(cause='歪头', relationship='顾客与鱼贩', reversal='原价'))
        for row in history['examples'].values():
            for key, item in row.items():
                item.update(same=False, reason='synthetic contrast: '+key)
        report['story95_history'] = history
        self.save(j)
        self.assertEqual(w.advance(self.path, 6)['completed'], 6)
        self.assertEqual(self.script_only(0)['status'], 'ready')

    def test_controlled_review_and_preflight(self):
        self.controlled_review(False)

    def test_refresh_old_board_before_review(self):
        self.controlled_review(True)

    def controlled_review(self, refresh):
        import quality91 as q
        from test_quality91 import bind
        if refresh:
            for clip in self.job['segments']:
                clip['first_frame_coverage'] = dict(first_frame_asset_id=clip['reference_asset_ids'][0],
                    scene='asset_shop', evidence='已核对画面中的头疗室门店背景与门店图一致')
            self.save(self.job)
        self.script_only(2)
        job = w.read(self.path)
        if refresh:
            from types import SimpleNamespace
            import film_rule_check
            rules = self.path.with_name('rules.json')
            rules.write_text(json.dumps(dict(project_key='fixture', film_run_id=job['film_run_id'],
                version=1, defaults_revision='64', effective_rules={}, rule_sources={},
                writing_policy_digest=job['writing_policy_digest'], writing_policy_revision='92',
                video_reference_capabilities=dict(status='configured', minimum_reference_count=1,
                    supported_reference_count=3, expanded_board_supported=False,
                    reference_role_combinations=[['first_frame','customer','staff']]))), encoding='utf-8')
            film_rule_check.run(SimpleNamespace(command='snapshot', job=self.path, project_key='fixture', rules=rules))
            self.assertEqual(w.advance(self.path, 6)['completed'], 5)
            job = w.read(self.path)
            self.assertTrue(list(self.path.parent.glob('.*.before-rebind-*.bak')))
            for clip in job['segments']:
                self.assertEqual(clip['reference_roles'], ['first_frame','customer','staff'])
        fifth = w.advance(self.path, 5)
        context = q.review_context(job)
        self.assertNotIn(self.idea['code'], json.dumps(context))
        report = bind(job)['quality91_review']
        self.review_fixture(context, report)
        history = fifth['story95_history']['report_template']
        history.update(source='synthetic-only', coverage='complete_project', reviewer='fixture-only',
                       isolated=True, current=dict(cause='手机来电', relationship='顾客与师傅', reversal='角色互换'))
        for row in history['examples'].values():
            for key, item in row.items():
                item.update(same=False, reason='synthetic contrast: ' + key)
        report['story95_history'] = history
        budget = report['writing_checks']['standards']['budget']
        source = budget.pop('authorization_source')
        self.assertIn('BUDGET_CONFIRMATION_REQUIRED', str(q.review_status(job)))
        budget['authorization_source'] = source
        result = q.review_status(job)
        self.assertEqual(result['status'], 'ready', result.get('missing_fields') or result)
        self.save(job)
        self.assertEqual(w.advance(self.path, 6)['completed'], 6)
        saved = w.read(self.path)
        self.assertEqual(saved['story_receipt'], w.story_receipt(saved))
        if refresh:
            import toolkit
            shots = self.path.with_name('shots.json')
            shots.write_text(json.dumps({str(i):dict(prompt='Observe the two actors.') for i in range(1,4)}), encoding='utf-8')
            def preflight(*args):
                with patch('sys.argv', ['toolkit.py','film-preflight',str(self.path),'--script-only',*args]), patch.object(toolkit,'emit') as output:
                    code = toolkit.main()
                result = output.call_args.args[0]
                self.assertEqual(code, 0, result.get('error'))
                return result
            self.assertEqual(len(preflight()['video_quote_fields']), 3)
            batch = preflight('--quote-all','--quote-input',str(shots))['quote_batch']
            self.assertEqual([c.get('error') for c in batch['segments']], [None]*3)
            self.assertTrue(all('get_balance' in c for c in batch['segments']))
            shots.write_text(json.dumps(dict(prompt='Observe the two actors.')), encoding='utf-8')
            second = preflight('--quote-segment','2','--quote-input',str(shots))
            self.assertIn('get_balance', second)
            self.assertEqual(second['creation_check']['reason'], 'FILM_USAGE_EVIDENCE_REQUIRED')
        for _ in range(2):
            self.assertEqual(self.script_only(0)['status'], 'ready')
            self.assertEqual(w.read(self.path), saved)
        saved['film_idea']['escalation'] = '停电'
        self.assertEqual(w.completed(saved), 2)
        self.save(saved)
        w.advance(self.path, 3)
        self.assertNotEqual(q.draft_sha256(w.read(self.path)), report['draft_sha256'])

    def test_history_repeats_are_advisory(self):
        j = dict(self.job)
        del j['film_idea']
        w.initialize_policy(j)
        self.assertIn('claim_film_idea', w.writing_rules(j)[0][2])
        with patch.object(w, 'history', return_value=[dict(premise='顾客是老板')]):
            for n in range(1, 5):
                result = w.advance(self.path, n)
        self.assertIn('WRITING_RECENT_PREMISE_REPEATED', result['writing_summary']['warnings'])

    def test_pre_claim_digest_contract(self):
        import quality91 as q
        job = self.job
        del job['film_idea']
        job.update(writing_version='0.2', film_run_id='c'*32, opening_type='生活', story_structure='甲',
                   writing_choice=dict(grid=1, audience='顾客', scene='头疗室', pain='手机响',
                                       opening_image='电话', reason='生活'))
        w.initialize_policy(job)
        job.update(writing_candidates=[dict(job['writing_choice'], grid=n) for n in (1,2,3)],
                   topic_hook_check=dict(used=False, source='fixture', reason='none'))
        for clip in job['segments']:
            clip.pop('appearing_cast')
        job['quality91_review'] = dict(reviewer='synthetic-only', independent_context=dict(isolated=True, sha256='d'*64))
        job['story_review'] = dict(context_sha256='e'*64)
        # Golden hashes computed with 8b3c1e2, not an assertion of review validity.
        job['selected_card_id'] = 'card0'
        steps = [w.sha256(w.material(job, n)) for n in range(1, 7)]
        self.assertEqual(w.sha256([*steps, q.draft_sha256(job), w.story_receipt(job)]),
                         '819d461c61678d21add898c6730dc2abe823e1fc98bc2bed73d79239da40b875')
        self.assertEqual(w.sha256(w.writing_rules(job, review_context=True, archived95=True)),
                         'd8703f4c2d882100e176a15f867d6fea47d1ca06450cbf4c3712984b13ec2059')
        self.assertEqual(w.completed(dict(job, writing_steps=steps)), 6)
        saved = dict(job, task_no='task_123456789abc')
        prior = q.sha256(q.review_context(saved, archived95=True))
        self.assertTrue(q._context_matches(saved, prior))
        self.assertFalse(q._context_matches(dict(saved, film_idea=None), prior))
        self.assertFalse(q._context_matches(saved, '0'*64))
        self.assertNotIn('前1/3', str(q.review_context(job)))
        self.assertNotIn('前1/3', str(w.writing_rules(dict(job, film_idea=None), review_context=True)))

    def test_empty_inventory(self):
        self.save(dict(self.job, film_idea=None))
        self.assertIn('writing_candidates', w.prepare(self.path)['detail'])
        job = w.read(self.path)
        job.update(writing_candidates=[dict(grid=i, audience='顾客', scene='头疗室', pain='电话',
                   opening_image='三部手机', reason='看得见') for i in (1,2,3)],
                   topic_hook_check=dict(source='fixture', used=False, reason='无'))
        self.save(job)
        self.assertEqual(w.advance(self.path, 3)['choice']['grid'], 1)

    def test_invalid_not_empty_and_fact_check(self):
        for key in self.idea:
            self.save(dict(self.job, film_idea=dict(self.idea, **{key: 1})))
            self.assertIn('film_idea.' + key, w.prepare(self.path)['detail'])
        self.job['knowledge_cards'][0]['fact'] = '虚构疗效'
        self.save(self.job)
        self.assertIn('fact_reference', w.prepare(self.path)['detail'])
