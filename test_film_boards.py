import subprocess
import tempfile
from unittest.mock import patch
import unittest
from datetime import date, timedelta
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import film_boards as boards
from film_writing import material,sha256,completed
from film_recover import recover
from test_story_references97 import draft,rules


class Client:
    project = 'tea'
    timeout = False
    changed = False

    def __init__(self,folder,job):
        self.directory = folder
        self.key = folder/'key'
        self.key.touch()
        self.tasks = {}
        self.rules = dict(rules(5),project_key=self.project,writing_policy_digest=job['writing_policy_digest'],
                          recovery=dict(run_id=job['film_run_id'],project_key=self.project,tasks=[]))
        self.requests = []

    def call(self,tool,args):
        if tool=='get_content_rules':
            return self.rules
        if tool=='get_task':
            tid = args.get('task_id') or self.tasks.get(args.get('client_request_id'))
            return dict(task_id=tid,status='succeeded' if tid else 'not_found')
        if tool=='get_result':
            return dict(task_id=args['task_id'],status='succeeded',charged_credits=6,
                        assets=[dict(type='image',download_url=getattr(self,'url',None),asset_id='asset_'+args['task_id'][5:])])
        if tool=='get_balance':
            req = args['quote_request']
            self.requests.append(req)
            ids = req['arguments'].get('reference_asset_ids',[])
            return dict(available_credits=500,daily_limit=300,daily_used_or_reserved=0,
                        generation_quote=dict(quote_id='a'*48,estimated_credits=6,quote_only=True,
                        creates_task=False,reserves_credits=False,applied_reference_asset_ids=[] if self.changed else ids))
        assert tool in ('generate_image','edit_image')
        rid = args['client_request_id']
        assert rid not in self.tasks
        self.tasks[rid] = 'task_'+str(len(self.tasks)+1)
        if self.timeout:
            self.timeout = False
            raise RuntimeError('FILM_CONNECTION_PENDING')
        return dict(task_id=self.tasks[rid])


class TestBoards(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'job.json'
        self.job = j = draft()
        j.update(project_key='tea',plan_date=date.today().isoformat(),script_rules_revision='81',
                 quality_policy_revision='91',writing_version='0.2',image_first_authorized=True,
                 fictional_cast=['甲','乙'],reference_prompts=dict(fictional_scene=True,scene='fictional shoe shop'),
                 writing_checks=dict(standards=dict(budget=dict(video=180,reference_images=18,
                  first_frames=18,retries=0,authorized_credits=216,authorization_source='approved',reason='unit test'))))
        j.pop('story95_references')
        j.pop('continuity_asset_id')
        j['segments']=j['segments'][:3]
        for c in j['segments']:
            c.pop('first_frame_asset_id')
            c.pop('first_frame_coverage')
            c['appearing_cast']=['甲','乙']
        j['writing_steps']=[sha256(material(j,n)) for n in range(1,7)]
        self.client = Client(self.path.parent,j)
        boards.atomic(self.path.parent/'.job.json.film-state.json',dict(run_id=j['film_run_id'],events=[]))
        self.save()

    def save(self):
        boards.atomic(self.path,self.job)

    def prepare(self,cap=36):
        return boards.prepare(self.client,self.path,cap,bool(cap))

    def legacy_print_job(self):
        j = self.job
        j['segments'] = [dict(location='快印店',duration_seconds=15,
            storyboard=[dict(framing='近景',action=f'店主A拿起第{i}份样张',sound='翻页声'),
                        *[dict(action='后续镜头') for _ in range(4 if i==1 else 3)]],
            dialogue=[dict(speaker=n,text='不应出现在图片中') for n in ('店主A','店主B')*2])
            for i in range(1,4)]
        j.pop('fictional_cast')
        j.pop('reference_prompts')
        j['writing_steps']=j['writing_steps'][:4]
        j['story_review']=dict(status='checked')
        self.client.rules.update(rules(3,False,[['first_frame','cast','cast']]))
        self.save()
        plan = self.prepare(None)
        self.assertEqual(plan['status'],'prepare_image_plan')
        boards.atomic(Path(plan['plan_file']),dict(project_key=j['project_key'],film_run_id=j['film_run_id'],
            fictional_cast=['店主A','店主B'],reference_prompts=dict(cast={'店主A':'adult','店主B':'adult'},
            fictional_scene=True,scene='print shop')))

    def test_legacy_storyboard_only_resume(self):
        self.legacy_print_job()
        raw = self.path.read_bytes()
        self.assertEqual(completed(self.job),4)
        self.assertEqual(self.prepare(None)['status'],'quoted')
        self.assertEqual(self.client.requests[-1]['tool'],'generate_image')
        self.assertFalse(self.client.tasks)
        for _ in range(3):
            self.assertEqual(self.prepare()['status'],'processing')
        self.client.timeout=True
        with self.assertRaisesRegex(RuntimeError,'PENDING'):
            self.prepare()
        for _ in range(2):
            self.assertEqual(self.prepare()['status'],'processing')
        state = self.prepare()
        self.assertEqual(state['status'],'inspect_frames')
        self.assertEqual(self.path.read_bytes(),raw)
        edits = [x['arguments'] for x in self.client.requests if x['tool']=='edit_image']
        self.assertEqual(len(edits),3)
        for i,request in enumerate(edits,1):
            for word in ('快印店','近景',f'店主A拿起第{i}份样张'):
                self.assertIn(word,request['prompt'])
            for word in ('asset_preview','后续镜头','不应出现在图片中','翻页声'):
                self.assertNotIn(word,str(request))
            self.assertEqual(request['reference_asset_ids'],['asset_1','asset_2','asset_3'])
            self.assertEqual(request['client_request_id'],boards.request_id(self.job,'frame',i))
        boards.atomic(Path(state['observation_file']),{str(r['segment']):dict(r,evidence='柜台及打印机与场景图匹配')
                      for r in state['frames']})
        self.assertTrue(self.prepare()['changed'])
        self.assertFalse(self.prepare()['changed'])
        saved = boards.read(self.path)
        self.assertEqual(saved['film_run_id'],self.job['film_run_id'])
        self.assertEqual(saved['writing_steps'],self.job['writing_steps'])
        self.assertEqual(next(self.path.parent.glob('*.bak')).read_bytes(),raw)
        for old,new in zip(self.job['segments'],saved['segments']):
            self.assertTrue(all(new[k]==v for k,v in old.items()))
            self.assertNotIn('first_frame_prompt',new)
            self.assertNotIn('prompt',new)
        self.assertEqual(len(self.client.tasks),6)

    def test_missing_late_action_allows_quote_only(self):
        self.legacy_print_job()
        self.job['segments'][2]['storyboard'][0].pop('action')
        self.save()
        self.assertEqual(self.prepare(None)['status'],'quoted')
        with self.assertRaisesRegex(ValueError,'segment 3'):
            self.prepare()
        self.assertFalse(self.client.tasks)

    def test_image_hint_precedence(self):
        clip = dict(first_frame_prompt='approved',prompt='legacy',storyboard=[dict(action='lift cup')])
        hints = dict(frames={'1':'override'})
        self.assertEqual(boards.opening_description(clip,1,hints),'approved')
        clip['first_frame_prompt']='  '
        self.assertEqual(boards.opening_description(clip,1,hints),'override')
        self.assertEqual(boards.opening_description(clip,2,hints),'legacy')
        clip.pop('prompt')
        self.assertIn('lift cup',boards.opening_description(clip,2,hints))

    def test_reconnect(self):
        self.assertEqual(self.prepare(None)['status'],'quoted')
        self.assertFalse(self.client.tasks)
        self.client.timeout=True
        with self.assertRaisesRegex(RuntimeError,'PENDING'):
            self.prepare()
        for _ in range(5):
            self.assertEqual(self.prepare()['status'],'processing')
        self.assertEqual(self.prepare()['status'],'bound')
        self.assertFalse(self.prepare()['changed'])
        j = boards.read(self.path)
        self.assertEqual(completed(j),4)
        self.assertEqual(len(self.client.tasks),6)
        self.assertEqual(j['continuity_asset_id'],'asset_1')
        self.assertEqual(j['segments'][0]['reference_asset_ids'],['asset_4','asset_1','asset_2','asset_3'])
        self.assertEqual(self.client.requests[-1]['tool'],'edit_image')
        self.assertEqual(boards.read(next(self.path.parent.glob('*.bak'))),self.job)

    def test_patrol_recovers_old_tasks(self):
        j = self.job
        j['reference_boards']=dict(cast={'甲':'asset_a','乙':'asset_b'},scene='asset_shop')
        for n,c in enumerate(j['segments']):
            c['first_frame_task_id']='task_old'+str(n)
        self.save()
        action = recover(self.client,self.path,dict(status='writing',run_id=j['film_run_id']),date.today(),None)
        self.assertEqual(action,'resume_writing')
        self.assertEqual(boards.read(self.path)['segments'][0]['first_frame_asset_id'],'asset_old0')
        self.assertFalse(self.client.requests)

    def test_three_slot_old_job(self):
        from test_film_materials93 import analysis
        import quality91
        import film_materials
        self.client.rules.update(rules(3,False,[['first_frame','cast','cast']]))
        self.client.url='mock'
        self.job['material_analysis']=analysis('service')
        self.job['writing_steps']=[sha256(material(self.job,n)) for n in range(1,7)]
        self.save()
        def download(url,dest,task,image_id):
            subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','color=blue:s=288x512',
                            '-frames:v','1',str(dest)],check=True)
        with patch('film_direct.download',side_effect=download):
            for _ in range(6):
                self.assertEqual(self.prepare()['status'],'processing')
            state = self.prepare()
            self.assertEqual(state['status'],'inspect_frames')
            proof = {str(r['segment']):dict(r,evidence='店内打印机和柜台可见',privacy_checked=True,
                     in_use=r['segment']==2,visual_observation='两人使用打印机' if r['segment']==2 else '两人交谈')
                     for r in state['frames']}
            boards.atomic(Path(state['observation_file']),proof)
            self.assertEqual(self.prepare()['status'],'bound')
        j = boards.read(self.path)
        with patch('film_writing.check_ready'),patch('quality91.bind_policy'),patch('quality91.review_status',return_value={'status':'ready'}):
            for i,fields in enumerate(quality91.quote_fields(j,j['film_run_id'])):
                args = quality91.video_request(j,fields,{})['quote_request']['arguments']
                self.assertEqual(args['continuity_asset_id'],'asset_1')
                self.assertEqual(args['reference_asset_ids'],['asset_'+str(i+4)]+(['asset_2','asset_1'] if i==1 else ['asset_1','asset_2']))
                report = film_materials.check_job_materials(j,self.path,args)
                self.assertEqual(report['status'],'ready')
                self.assertEqual((report['usage_segment'],report['usage_asset_id']),(2,'asset_5'))
        self.assertEqual(len(self.client.tasks),6)

    def test_protect(self):
        with self.assertRaisesRegex(RuntimeError,'BUDGET'):
            self.prepare(1)
        self.client.rules.update(rules(2))
        with self.assertRaisesRegex(ValueError,'STORY95'):
            self.prepare()
        self.client.rules.update(rules(5))
        self.client.rules['recovery']['tasks']=[dict(task_id='task_original')]
        self.assertEqual(self.prepare()['status'],'resume_original')
        self.client.rules['recovery']['tasks']=[]
        self.job['image_first_authorized']=False
        self.save()
        self.assertEqual(self.prepare()['status'],'budget_blocked')
        self.assertFalse(self.client.tasks)

    def test_old_quoted_frame_and_authorized_boards(self):
        for n,c in enumerate(self.job['segments']):
            c.update(first_frame_request_id='quoted-'+str(n),first_frame_quote_only=True)
        self.save()
        hints = dict(project_key='tea',film_run_id=self.job['film_run_id'],
                     reference_boards=dict(cast={'甲':'asset_a','乙':'asset_b'},scene='asset_shop'))
        boards.atomic(self.path.parent/('.'+self.job['film_run_id']+'.image-plan.json'),hints)
        with self.assertRaisesRegex(ValueError,'SCOPE_INVALID'):
            self.prepare()
        self.client.rules.update(effective_rules=dict(authorized_asset_ids=['asset_a','asset_b','asset_shop']))
        self.assertEqual(self.prepare()['status'],'processing')
        self.assertEqual(list(self.client.tasks),['quoted-0'])
        self.assertEqual(self.client.requests[0]['tool'],'edit_image')

    def test_changed_script_and_pause(self):
        self.prepare()
        self.job['paused']=True
        self.save()
        self.assertEqual(self.prepare()['status'],'resume_original')
        self.job['paused']=False
        self.job['segments'][1]['prompt']='another location'
        self.save()
        with self.assertRaisesRegex(ValueError,'SCRIPT_CHANGED'):
            self.prepare()
        self.assertEqual(len(self.client.tasks),1)

    def test_no_resubmit_unknown(self):
        self.client.timeout = True
        with self.assertRaises(RuntimeError):
            self.prepare()
        self.client.tasks.clear()
        with self.assertRaisesRegex(RuntimeError,'UNCERTAIN'):
            self.prepare()
        self.assertEqual(len(self.client.requests),1)

    def test_parallel_and_changed_quote(self):
        self.job['story95_references']=dict(cast={'甲':'asset_a','乙':'asset_b'},scene='asset_shop')
        self.save()
        self.client.changed=True
        with self.assertRaisesRegex(ValueError,'QUOTE_CHANGED'):
            self.prepare()
        self.client.changed=False
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda _: self.prepare(),range(2)))
        self.assertEqual(len(self.client.tasks),2)
        self.assertEqual(len(set(self.client.tasks)),2)

    def test_checkpoint_and_legacy_hints(self):
        from types import SimpleNamespace
        import film_handoff
        j = self.job
        hints = dict(project_key='tea',film_run_id=j['film_run_id'],fictional_cast=j.pop('fictional_cast'),
                     reference_prompts=j.pop('reference_prompts'))
        j['rules_version']=56
        self.save()
        script = self.path.parent/'confirmed.txt'
        script.write_text('approved',encoding='utf-8')
        args = SimpleNamespace(job=self.path,command='film-handoff',project_key='tea',run_id=j['film_run_id'],
            rules_version=56,asset=[],stage='writing',spent_credits=0,script=script.name,task_no=[])
        film_handoff.run(args)
        state = self.prepare()
        self.assertEqual(state['status'],'prepare_image_plan')
        self.assertFalse(self.client.tasks)
        boards.atomic(Path(state['plan_file']),hints)
        for _ in range(6):
            self.assertEqual(self.prepare()['status'],'processing')
        self.assertEqual(self.prepare()['status'],'bound')
        args.command='film-resume'
        self.assertEqual(film_handoff.run(args)['status'],'resumed')
        script.write_text('changed',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'SCRIPT_CHANGED'):
            self.prepare()

    def test_patrol_window_and_cumulative_budget(self):
        run = self.job['film_run_id']
        self.job['plan_date']='2025-12-30'
        self.save()
        snapshot = self.client.rules['recovery']
        def pay(caps=(216,300,500),scope=run):
            return boards.prepare(self.client,self.path,6,True,patrol_caps=caps,patrol_run=scope)['status']
        self.assertEqual(pay(),'free_only')
        for value in ('2026-01-06','2025-12-29','20260105','invalid',None):
            snapshot['business_date']=value
            self.assertEqual(pay(),'free_only')
        snapshot['business_date']='2026-01-04'
        self.assertEqual(pay(),'free_only')
        snapshot['image_guard_version']=99
        self.assertEqual(self.prepare()['status'],'free_only')
        self.assertEqual(pay(scope='b'*32),'free_only')
        for caps in (None,(216,300,0),(216,5,500),(216,True,500)):
            self.assertEqual(pay(caps),'free_only')
        self.assertFalse(self.client.tasks)
        self.assertEqual(pay(),'processing')
        self.assertRegex(next(iter(self.client.tasks)),rf'^fi99-{run}-20251230-6-300-500-[a-f0-9]{{16}}$')
        snapshot['business_date']='2026-01-05'
        self.assertEqual(pay(),'budget_blocked')
        self.assertEqual(len(self.client.tasks),1)

    def test_recover_cross_day_lost_receipt_does_not_order_again(self):
        run = self.job['film_run_id']
        self.job['plan_date'] = '2025-12-31'
        self.save()
        self.client.rules['recovery'].update(business_date='2026-01-01', image_guard_version=99)
        self.client.timeout = True
        with self.assertRaisesRegex(RuntimeError,'PENDING'):
            boards.prepare(self.client,self.path,6,True,patrol_caps=(216,300,500),patrol_run=run)
        self.assertEqual(len(self.client.tasks), 1)
        self.client.rules['recovery']['business_date'] = '2026-01-02'
        outcome = boards.prepare(self.client,self.path,6,True,patrol_caps=(216,300,500),patrol_run=run)
        self.assertEqual(outcome['status'], 'budget_blocked')
        self.assertEqual(len(self.client.tasks), 1)
        self.assertEqual(len(self.client.requests), 1)

    def test_old_day_and_scope(self):
        self.job['plan_date']=(date.today()-timedelta(days=1)).isoformat()
        self.save()
        self.assertEqual(self.prepare()['status'],'free_only')
        self.client.project='other'
        with self.assertRaisesRegex(ValueError,'PROJECT_MISMATCH'):
            self.prepare()
        self.assertFalse(self.client.tasks)
