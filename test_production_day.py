"""Original-run schedule recovery; in-memory provider, no network."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from datetime import date, timedelta
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from automation import atomic
import film_boards as boards
import film_handoff
import film_recover
from production_day import resolve
import test_film_budget_plan as fixture


class ScheduleTests(unittest.TestCase):
    save = fixture.WholeFilm.save
    call = fixture.WholeFilm.call
    run_plan = fixture.WholeFilm.run_plan

    def setUp(self):
        fixture.WholeFilm.setUp(self)
        self.run_id = self.job['film_run_id']
        self.day = self.job.pop('plan_date')
        self.journal = self.path.with_name('.job.json.film-state.json')
        self.slot = self.path.with_name('production.json')
        self.schedule = dict(project_key='tea',film_run_id=self.run_id,plan_date=self.day)
        self.save()

    def test_existing_schedule_and_original_checkpoint(self):
        self.job.update(rules_version=56)
        self.save()
        before = self.path.read_bytes()
        script = self.path.parent/'approved.txt'
        script.write_text('approved',encoding='utf8')
        args = SimpleNamespace(job=self.path,command='film-handoff',project_key='tea',run_id=self.run_id,
            rules_version=56,asset=[],stage='writing',spent_credits=0,script=script.name,task_no=[])
        film_handoff.run(args)
        checkpoint = self.path.with_name('.job.json.film-handoff.json')
        digest = checkpoint.read_bytes()
        atomic(self.slot,self.schedule)
        journal = self.journal.read_bytes()
        self.assertEqual(self.run_plan()['day'],self.day)
        self.assertEqual(boards.prepare(self.client,self.path)['day'],self.day)
        self.assertEqual(journal,self.journal.read_bytes())
        self.assertFalse(self.client.tasks)
        self.args.execute=True
        self.assertEqual(self.run_plan()['status'],'processing')
        self.assertEqual(len(self.client.tasks),1)
        self.assertEqual(before,self.path.read_bytes())
        self.assertEqual(checkpoint.read_bytes(),digest)
        args.command='film-resume'
        self.assertEqual(film_handoff.run(args)['status'],'resumed')
        self.slot.unlink()
        self.assertEqual(resolve(self.path,self.job),(date.today(),'bound'))

    def test_missing_unrelated_and_publication_are_not_approval(self):
        self.job['creative_record']=dict(work_id=self.run_id,date=self.day)
        self.save()
        for delta in ({'project_key':'other'},{'film_run_id':'f'*32},{'stage':'publication'},{'film_run_id':None}):
            atomic(self.slot,{**self.schedule,**delta})
            result=boards.prepare(self.client,self.path,36,True)
            self.assertEqual(result['status'],'free_only')
            self.assertEqual(result['reason'],'FILM_SCHEDULE_MISSING')
        self.assertFalse(self.client.tasks)

    def test_conflicting_evidence_never_moves_a_paid_slot(self):
        atomic(self.slot,self.schedule)
        self.client.timeout=True
        with self.assertRaisesRegex(RuntimeError,'PENDING'):
            boards.prepare(self.client,self.path,36,True)
        binding=self.journal.read_bytes()
        atomic(self.slot,dict(self.schedule,plan_date=str(date.today()-timedelta(days=1))))
        result=boards.prepare(self.client,self.path,36,True)
        self.assertEqual(result['reason'],'FILM_SCHEDULE_CONFLICT')
        self.assertEqual(binding,self.journal.read_bytes())
        self.assertEqual(len(self.client.tasks),1)
        ledger=boards.read(self.path.parent/(self.run_id+'.boards.json'))
        self.assertEqual(next(iter(ledger.values()))['asset_id'],'asset_1')

    def test_concurrent_and_invalid_date(self):
        self.job['day_plan']=dict(date=self.day)
        self.save()
        with ThreadPoolExecutor(3) as pool:
            days=list(pool.map(lambda _:resolve(self.path,self.job,bind=True)[0],range(3)))
        self.assertEqual(days,[date.today()]*3)
        self.job['plan_date']='2027-02-30'
        self.save()
        self.assertEqual(resolve(self.path,self.job)[1],'FILM_SCHEDULE_INVALID')
        self.assertEqual(boards.prepare(self.client,self.path,36,True)['status'],'free_only')
        self.assertFalse(self.client.tasks)

    def test_patrol_fourth_step(self):
        self.job['writing_steps']=self.job['writing_steps'][:4]
        self.save()
        journal=boards.read(self.journal)
        atomic(self.journal,dict(journal,usage_date=self.day))
        root=self.path.parent.resolve()
        with patch('film_recover.Path.cwd',return_value=root), \
                patch('film_direct.Production',return_value=self.client), patch('film_recover.report',return_value='confirmed'), redirect_stdout(io.StringIO()) as output:
            film_recover.main([str(root),'--project-key','tea','--execute','--asset-run-id',self.run_id,
                            '--asset-budget','6','--film-budget','216','--daily-budget','300','--weekly-budget','500'])
        row=json.loads(output.getvalue())['results'][0]
        self.assertEqual(row['day'],self.day)
        self.assertEqual(row['action'],'resume_image_task')
        self.assertEqual(len(self.client.tasks),1)

    def test_path_and_schedule_disagree(self):
        from production_day import sources
        self.assertEqual(sources(self.job,'work/20270102/job.json',{})[0],date(2027,1,2))
        self.assertRaisesRegex(ValueError,'SCHEDULE_CONFLICT',sources,
            dict(self.job,production_date='2027-01-02'),'work/2027-01-01/job.json',{})
        self.assertRaisesRegex(ValueError,'SCHEDULE_CONFLICT',sources,
            dict(self.job,plan_date='2027-01-02', usage_date='2027-01-01'),'job.json',{})

    def test_bound_date_survives_removed_slot_but_not_run_change(self):
        atomic(self.slot,self.schedule)
        self.assertEqual(resolve(self.path,self.job,bind=True)[0],date.today())
        self.slot.unlink()
        self.assertEqual(resolve(self.path,self.job)[0],date.today())
        self.assertIsNone(resolve(self.path,dict(self.job,film_run_id='b'*32))[0])
        self.assertIsNone(resolve(self.path,dict(self.job,project_key='another'))[0])

    def test_recovered_date_confers_no_budget(self):
        self.job.update(image_first_authorized=False,production_schedule=dict(date=self.day))
        self.save()
        self.assertEqual(boards.prepare(self.client,self.path,36,True)['status'],'budget_blocked')
        self.assertFalse(self.client.tasks)
