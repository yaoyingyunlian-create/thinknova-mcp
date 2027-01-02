import unittest
from unittest.mock import patch
from types import SimpleNamespace

import film_budget_plan as plan
import test_film_boards as fixtures


class WholeFilm(unittest.TestCase):
    def setUp(self):
        fixtures.TestBoards.setUp(self)
        self.args = SimpleNamespace(job=self.path,limit=216,execute=False,wait=0,weekly_budget=216,
            daily_budget=216,whole_film=True,prepare_assets=False,folder=self.path.parent/'sources',task=None)
        self.base = self.client.call
        self.client.call = self.call
        self.estimates = []

    save = fixtures.TestBoards.save

    def call(self,tool,args):
        if tool=='get_balance' and 'film_estimate' in args:
            self.estimates.append(args['film_estimate'])
            return dict(film_estimate=dict(estimate_only=True,creates_task=False,reserves_credits=False,
                items=[dict(spec=s,estimated_credits=60 if s['tool']=='animate_image' else 6)
                       for s in args['film_estimate']]))
        return self.base(tool,args)

    def run_plan(self):
        return plan.produce(self.args,self.client)

    def test_estimate_without_any_assets(self):
        before = self.path.read_bytes()
        info = self.run_plan()['cost_plan']
        self.assertEqual(info['estimated_total_credits'],216)
        self.assertEqual([r['remaining'] for r in info['breakdown'].values()],[12,6,18,180])
        self.assertEqual(self.client.tasks,{})
        self.assertEqual(self.path.read_bytes(),before)
        self.assertFalse(self.client.requests)
        self.assertNotIn('asset_',str(self.estimates))

    def test_no_price_no_spend(self):
        self.args.execute=True
        self.client.call=lambda tool,args: {} if 'film_estimate' in args else self.base(tool,args)
        with self.assertRaisesRegex(ValueError,'ESTIMATE_UNAVAILABLE'):
            self.run_plan()
        self.assertFalse(self.client.tasks)

    def test_budget_before_first_charge(self):
        self.args.execute=True
        for key in ('limit','weekly_budget','daily_budget'):
            setattr(self.args,key,215)
            with self.assertRaisesRegex(ValueError,'BUDGET_INSUFFICIENT'):
                self.run_plan()
            setattr(self.args,key,216)
        self.assertFalse(self.client.tasks)

    def test_original_after_timeout(self):
        self.args.execute = self.client.timeout = True
        with self.assertRaisesRegex(RuntimeError,'CONNECTION_PENDING'):
            self.run_plan()
        self.assertEqual(len(self.client.tasks),1)
        for _ in range(5):
            self.assertEqual(self.run_plan()['status'],'processing')
        self.assertEqual(len(self.client.tasks),6)
        result = self.run_plan()
        self.assertIn(result['status'],('writing','inspect_frames','bound'))
        self.assertEqual(result['cost_plan']['committed_credits'],36)
        self.assertEqual(result['cost_plan']['estimated_remaining_credits'],180)
        self.assertEqual(len(self.client.tasks),6)

    def test_applied_price_drift(self):
        def changed(tool,args):
            result = self.call(tool,args)
            if 'generation_quote' in result:
                result['generation_quote']['estimated_credits'] = 7
            return result
        self.client.call = changed
        self.args.execute = True
        with self.assertRaisesRegex(ValueError,'BUDGET_INSUFFICIENT'):
            self.run_plan()
        self.assertFalse(self.client.tasks)

    def test_used_video_not_estimated_twice(self):
        self.client.rules['recovery']['tasks']=[dict(segment=1,status='succeeded',credits=51,credit_status='charged')]
        result = self.run_plan()['cost_plan']
        self.assertEqual(result['estimated_total_credits'],207)
        self.assertEqual(result['committed_credits'],51)
        self.assertEqual(len(self.estimates[0]),4)

    @patch('film_boards.missing',return_value=[])
    @patch('film_direct.run')
    @patch('film_direct.collect',return_value={'type':'video'})
    @patch('film_direct.attach',return_value=dict(status='blocked',edit_job='draft',error='MCP_PRIVACY_REVIEW_BUSY'))
    def test_reused_clip_requires_review_before_next_charge(self,attach,collect,create,missing):
        self.args.execute=True
        self.args.wait=30
        self.client.rules['recovery']['tasks']=[
            dict(segment=1,status='succeeded',credits=51,credit_status='charged',task_id='task_orig')]
        self.assertEqual(self.run_plan()['error'],'MCP_PRIVACY_REVIEW_BUSY')
        self.assertIs(attach.call_args.kwargs['client'],self.client)
        collect.assert_called_once()
        edit,saved = plan.direct.edit_job(self.path,self.job)
        saved['clips'][0]['file']='one.mp4'
        (edit.parent/'one.mp4').write_bytes(b'original')
        plan.boards.atomic(edit,saved)
        with patch('film_direct.refresh_privacy',return_value='MCP_PRIVACY_ENGINE_NOT_CONFIGURED'):
            self.assertEqual(self.run_plan()['error'],'MCP_PRIVACY_ENGINE_NOT_CONFIGURED')
        create.assert_not_called()
        collect.assert_called_once()
