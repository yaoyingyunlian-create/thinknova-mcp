import json
import tempfile
import unittest
from datetime import date,timedelta
from pathlib import Path
from unittest.mock import Mock,patch

from film_recover import decide, recover, report, work_date, main
from film_recovery import pending_events


class Recovery(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.path = self.root/'job.json'
        self.run_id = 'a'*32
        self.item = dict(status='producing',run_id=self.run_id)
        self.path.write_text(json.dumps(dict(project_key='tea',film_run_id=self.run_id,
                                            segments=[{}, {}, {}])),encoding='utf8')
        self.client = Mock(project='tea',key=self.path,directory=self.root)
        self.day = date.today()
        self.rows = [dict(task_id=f'task_{i:012}',date=str(self.day),segment=i,status='succeeded',
                          credit_status='charged',recovery=False) for i in (1,2,3)]
        self.rows[0].update(status='failed',credit_status='refunded',error_code='MCP_DELIVERY_CHECK_TIMEOUT',
                            original_exhausted=True,has_asset=False)
        self.snapshot = dict(run_id=self.run_id,project_key='tea',tasks=self.rows,paid_retake=True)
        self.client.call.return_value = dict(recovery=self.snapshot)
        self.caps = (200,500,4000)

    def test_limits(self):
        self.assertEqual(decide(self.rows,1,self.day,self.caps,True)[0],'quote')
        for auth,day,caps in [(False,self.day,self.caps),(True,self.day-timedelta(days=1),self.caps),(True,self.day,None)]:
            self.assertNotEqual(decide(self.rows,1,day,caps,auth)[0],'quote')
        for change in [dict(status='queued'),dict(has_asset=True),dict(recovery=True),dict(credit_status='frozen'),
                       dict(original_exhausted=False)]:
            self.assertNotEqual(decide([dict(self.rows[0],**change)],1,self.day,self.caps,True)[0],'quote')
        self.assertIsNone(work_date({},'job.json'))

    @patch('film_direct.secure_state.load',return_value={'limit':300})
    @patch('film_direct.run',return_value={'status':'queued'})
    def test_server_window_and_run_total(self,create,load):
        day = date(2025,12,30)
        self.snapshot.update(business_date='2026-01-05',tasks=self.rows[:2])
        self.rows[0].update(date=str(day),credits=80)
        self.rows[1].update(date='2026-01-04',credits=150)
        (self.root/(self.run_id+'.boards.json')).write_text('{"frame:1":{"cost":15}}',encoding='utf8')
        def patrol(run=self.run_id,caps=self.caps):
            return recover(self.client,self.path,self.item,day,caps,approved_run=run)
        with patch('film_direct.collect',return_value={'type':'video'}),patch('film_direct.attach',return_value={'edit_job':'ok'}):
            for run in (None,'b'*32):
                self.assertEqual(patrol(run),'free_only')
            for caps in (None,(200,0,500),(200,True,500),(200,500)):
                self.assertEqual(patrol(caps=caps),'free_only')
            for value in ('2026-01-06','2025-12-29','20260105','2026-02-30',None):
                self.snapshot['business_date']=value
                self.assertEqual(patrol(),'free_only')
            self.snapshot['business_date']='2026-01-05'
            self.assertEqual(patrol(caps=(165,500,4000)),'budget_blocked')
            create.assert_not_called()
            self.client.call.side_effect=[dict(recovery=self.snapshot),self.rows[0]]
            self.assertEqual(patrol(),'queued')
            cmd=create.call_args.args[0]
            self.assertEqual(cmd.limit,35)
            self.assertEqual(cmd.replace_task,self.rows[0]['task_id'])
            with self.assertRaisesRegex(RuntimeError,'BUDGET'):
                cmd.spend_guard(35,dict(daily_used_or_reserved=470),'rid')
            with self.assertRaisesRegex(RuntimeError,'BUDGET'):
                cmd.spend_guard(35,dict(daily_used_or_reserved=0,weekly_used_or_reserved=3970),'rid')
            self.snapshot['tasks']=self.rows[1:2]
            self.client.call.side_effect=None
            self.assertEqual(patrol(),'queued')
            self.assertIn('fr97-new-',create.call_args.args[0].recovery_id)

    def test_mixed_task_dates(self):
        day = date(2026,1,5)
        rows = [dict(self.rows[0],date='2025-12-30')]
        snapshot = dict(business_date=str(day))
        self.assertEqual(decide(rows,1,day,self.caps,True,snapshot)[0],'quote')
        for invalid in ('2025-12-29','2026-01-06','2025-12-32','20260105',None):
            self.assertEqual(decide([dict(rows[0],date=invalid)],1,day,self.caps,True,snapshot)[0],'free_only')
        old = dict(rows[0],date=str(self.day-timedelta(days=1)))
        self.assertEqual(decide([old],1,self.day,self.caps,True,{})[0],'free_only')

    @patch('builtins.print')
    @patch('film_recover.report',return_value='confirmed')
    @patch('film_direct.secure_state.load',return_value={'limit':60})
    @patch('film_direct.run',return_value={'status':'queued'})
    def test_cli_scope_and_server_clock(self,create,*mocks):
        items = []
        snapshots = {}
        for run,day in ((self.run_id,date(2024,1,1)),('b'*32,self.day)):
            path = self.root/(run+'.json')
            path.write_text(json.dumps(dict(project_key='tea',film_run_id=run,plan_date=str(day),
                                            segments=[{},{}])),encoding='utf8')
            (self.root/('.'+path.name+'.film-state.json')).write_text(
                json.dumps(dict(run_id=run,project_key='tea')),encoding='utf8')
            items.append(dict(job=path.name,status='producing',run_id=run))
            snapshots[run]=dict(self.snapshot,run_id=run,business_date=str(day+timedelta(days=6 if run==self.run_id else 0)),
                                tasks=[dict(self.rows[0],date=str(day))])
        def call(tool,args):
            if tool=='get_content_rules':
                return dict(recovery=snapshots[args['film_run_id']])
            if tool=='get_balance':
                self.assertEqual(args, {})
                return dict(daily_usage=dict(project_key='tea', status='unavailable'))
            self.assertEqual(tool,'get_task')
            return self.rows[0]
        self.client.call.side_effect=call
        with patch('film_recover.Path.cwd',return_value=self.root),patch('film_recover.scan',return_value=items), \
                patch('film_direct.Production',return_value=self.client):
            main([str(self.root),'--project-key','tea','--execute','--run-id',self.run_id,
                  '--film-budget','200','--daily-budget','500','--weekly-budget','4000'])
        create.assert_called_once()
        self.assertEqual(create.call_args.args[0].run_id,self.run_id)

    @patch('film_direct.collect')
    @patch('film_direct.run')
    def test_free_replay(self,create,collect):
        def source(client,task,wait,folder):
            path = self.root/(task+'.mp4')
            path.write_bytes(b'fixture')
            return dict(type='video',file=str(path),asset_id='asset_1',task_id=task)
        collect.side_effect = source
        raw = self.path.read_bytes()
        for _ in range(2):
            self.assertEqual(recover(self.client,self.path,self.item,self.day,None),'free_only')
        self.assertEqual(collect.call_count,2)
        self.assertEqual(self.path.read_bytes(),raw)
        create.assert_not_called()
        self.snapshot['project_key']='other'
        self.assertEqual(recover(self.client,self.path,self.item,self.day,self.caps),'snapshot_unavailable')

    def test_offline_ack(self):
        self.client.call.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            report(self.client,self.path,'wait_original')
        ids = [e['event_id'] for e in pending_events(self.path,[])]
        self.assertEqual(len(ids),1)
        self.client.call.side_effect = None
        self.client.call.return_value = dict(acknowledged=ids)
        self.assertEqual(report(self.client,self.path,'wait_original'),'confirmed')
        self.assertFalse(pending_events(self.path,[]))

    def test_original_budget_not_interchangeable(self):
        from film_recover import segment_limit
        budget = dict(video=120, retries=10, reference_images=15, first_frames=15,
                      authorized_credits=160, authorization_source='owner',reason='approved work')
        job = dict(writing_version='0.2',image_first_authorized=True,
                   writing_checks=dict(standards=dict(budget=budget)))
        rows = [self.rows[0],dict(self.rows[1],credits=60,recovery=True)]
        self.assertEqual(segment_limit(job,rows,10,self.caps,False),60)
        self.assertEqual(segment_limit(job,rows,10,self.caps,True),10)
        rows.append(dict(self.rows[1],segment=1,credits=10,recovery=True))
        self.assertEqual(segment_limit(job,rows,10,self.caps,True),0)
        self.assertEqual(segment_limit(job,rows,10,(85,500,4000),False),5)
        budget['authorization_source']=''
        self.assertEqual(segment_limit(job,rows,10,self.caps,False),0)

    @patch('film_direct.run')
    @patch('film_direct.local')
    def test_reconcile_only_on_verified_handoff(self,local,create):
        item = dict(self.item,status='unknown',error='JOB_CHANGED')
        local.return_value = dict(status='resumed',run_id=self.run_id,project_key='tea',
                                  next_action='film-writing',task_nos=[])
        self.assertEqual(recover(self.client,self.path,item,self.day,self.caps),'film-writing')
        local.return_value['run_id']='b'*32
        self.assertEqual(recover(self.client,self.path,item,self.day,self.caps),'JOB_CHANGED')
        create.assert_not_called()

    @patch('film_direct.run')
    @patch('film_direct.attach',return_value=dict(status='blocked',edit_job='saved',error='FILM_PRIVACY_REVIEW_REQUIRED'))
    @patch('film_direct.collect',return_value=dict(type='video'))
    def test_missing_privacy_receipt_prevents_next_order(self,collect,attach,create):
        self.snapshot['tasks']=[dict(self.rows[1],segment=1,credits=60)]
        self.assertEqual(recover(self.client,self.path,self.item,self.day,self.caps),'FILM_PRIVACY_REVIEW_REQUIRED')
        create.assert_not_called()

    @patch('film_direct.run')
    def test_no_charge_for_uncertain_or_image_only(self,create):
        self.snapshot['tasks']=self.rows[:1]
        for flag in [dict(images_only=True),dict()]:
            if not flag:
                self.rows[0]['credit_status']='frozen'
            self.assertEqual(recover(self.client,self.path,self.item,self.day,self.caps,**flag),'free_only')
        self.snapshot.update(status='unavailable')
        self.assertEqual(recover(self.client,self.path,self.item,self.day,self.caps),'snapshot_unavailable')
        create.assert_not_called()

    @patch('builtins.print')
    @patch('film_recover.report',return_value='confirmed')
    @patch('film_direct.run')
    def test_blocked_old_job_preserves_daily_slot(self,create,report,output):
        job = json.loads(self.path.read_bytes())
        job.update(plan_date=str(self.day-timedelta(days=1)))
        self.path.write_text(json.dumps(job),encoding='utf8')
        (self.root/'.job.json.film-state.json').write_text(json.dumps(dict(run_id=self.run_id)),encoding='utf8')
        item = dict(self.item,job='job.json',status='unknown',error='FILM_PRIVACY_REVIEW_REQUIRED')
        with patch('film_recover.Path.cwd',return_value=self.root),patch('film_recover.scan',return_value=[item]), \
                patch('film_direct.Production',return_value=self.client):
            main([str(self.root),'--project-key','tea'])
        state = json.loads(output.call_args.args[0])
        self.assertEqual(state['results'][0]['next_action'],'verify_privacy_evidence')
        self.assertEqual(state['next_action'],'check_independent_daily_slot')
        self.assertFalse(state['allow_charge'])
        self.assertEqual(json.loads(self.path.read_bytes()),job)
        create.assert_not_called()

    @patch('film_direct.local')
    @patch('film_direct.collect')
    def test_assembly_uses_original_identity(self,collect,render):
        self.rows[0].update(status='succeeded',credit_status='charged')
        def src(client,task,wait,folder):
            dest = self.root/(task+'.mp4')
            dest.write_bytes(b'fixture')
            return dict(type='video',file=str(dest),task_id=task,asset_id='asset_2')
        collect.side_effect = src
        render.return_value = dict(delivery_status='delivered')
        self.assertEqual(recover(self.client,self.path,self.item,self.day,None),'delivered')
        journal = self.root/'.job.direct.json.film-state.json'
        self.assertEqual(json.loads(journal.read_text())['run_id'],self.run_id)
        self.assertEqual(collect.call_count,3)
        render.assert_called_once()

    @patch('film_direct.secure_state.load',return_value={'limit':60})
    @patch('film_direct.run',return_value={'status':'queued'})
    def test_replacement(self,create,load):
        self.snapshot['tasks'] = self.rows[:1]
        self.client.call.side_effect = [dict(recovery=self.snapshot),self.rows[0]]
        self.assertEqual(recover(self.client,self.path,self.item,self.day,self.caps),'queued')
        cmd = create.call_args.args[0]
        self.assertEqual(cmd.segment,1)
        self.assertEqual(cmd.limit,60)
        self.assertEqual(cmd.recovery_id,'fr97-task_000000000001-200-500-4000-'+self.run_id+'-1')
