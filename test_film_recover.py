import json
import tempfile
import unittest
from datetime import date,timedelta
from pathlib import Path
from unittest.mock import Mock,patch

from film_recover import decide, recover, report, work_date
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
        self.client = Mock(project='tea',key=self.path)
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
