import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest

import film_handoff
import film_worklist
from film_writing import material, sha256

RUN = 'a' * 32
TASK = 'task_123456abcdef'
OTHER = 'task_abcdef123456'


class WorklistTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, name, **data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8-sig')
        return path

    def job(self, name='job.json', **data):
        return self.write(name, project_key='shop', **data)

    def test_original_tasks_batched_once_after_preflight(self):
        ids = [f'task_{i:012x}' for i in range(11)]
        path = self.job(film_run_id=RUN, clips=[dict(task_id=t) for t in ids + ids[:1]])
        job = json.loads(path.read_text(encoding='utf-8-sig'))
        policy = film_worklist.after_preflight(path, job, RUN)
        result = film_worklist.run(self.root, 'shop')
        self.assertEqual(result['next_action'], 'get_tasks_status')
        self.assertEqual(policy['next_action'], 'use_original_snapshot')
        self.assertFalse(policy['allow_charge'])
        for item in (policy, result['items'][0]):
            self.assertEqual(item['task_batches'], [ids[:10], ids[10:]])

    def state(self, **fields):
        self.write('.job.json.film-state.json', run_id=RUN, **fields)

    def invoke(self, *extra, code=0, key='shop'):
        def snapshot():
            return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                    for p in self.root.rglob('*') if not p.is_symlink()}

        before = snapshot()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = film_worklist.main([str(self.root), '--project-key', key, *extra])
        self.assertEqual(code, result, output.getvalue())
        self.assertEqual(before, snapshot())
        self.assertNotIn('private', output.getvalue())
        report = json.loads(output.getvalue())
        for field in ('allow_create', 'allow_charge', 'allow_overwrite'):
            self.assertFalse(report[field])
        return report

    def handoff(self, stage, *extra):
        path = self.job(film_run_id=RUN, rules_version=7)
        self.state(events=[])
        (self.root / '稿.txt').write_text('private', encoding='utf-8')
        with contextlib.redirect_stdout(io.StringIO()):
            code = film_handoff.main(['film-handoff', str(path), '--stage', stage,
                                      '--spent-credits', '0', '--script', '稿.txt', *extra])
        self.assertEqual(code, 0)

    def test_priority_ties_and_new(self):
        self.job('稿件/甲.json', writing_steps=[])
        self.job('乙.json', writing_steps=[])
        self.assertEqual(self.invoke()['next_action'], 'choose_job')
        self.handoff('writing')
        self.assertEqual(self.invoke()['next_action'], 'film-preflight')
        self.job('old.json', segments=[dict(task_id=TASK)], clips=[dict(task_no=TASK)])
        result = self.invoke()
        self.assertEqual(result['candidates'], ['old.json'])
        self.assertEqual(result['next_action'], 'get_task')
        self.assertEqual(result['items'][0]['task_nos'], [TASK])
        self.job('other.json', task_no=OTHER)
        self.assertEqual(self.invoke()['next_action'], 'choose_job')
        result = self.invoke('--intent', 'new')
        self.assertEqual(result['next_action'], 'new_draft')
        self.assertTrue(result['allow_new_draft'])
        self.assertFalse(result['candidates'])

    def test_handoff_and_late_event(self):
        self.handoff('generation', '--task-no', TASK)
        self.state(events=[dict(run_id=RUN, task_no=OTHER, project_key='shop')])
        result = self.invoke()
        self.assertEqual(result['next_action'], 'get_tasks_status')
        self.assertEqual(result['items'][0]['task_nos'], [TASK, OTHER])
        self.write('.job.json.film-handoff.json', task_nos=[TASK], checksum='wrong')
        self.assertEqual(self.invoke()['items'][0]['status'], 'unknown')

    def test_uncertain_submission(self):
        self.handoff('generation')
        self.assertEqual(self.invoke()['next_action'], 'verify_submission')
        self.state(events=[dict(run_id=RUN, task_no=TASK)])
        self.assertEqual(self.invoke()['next_action'], 'get_task')

    def test_task_does_not_hide_changed_job(self):
        self.handoff('generation', '--task-no', TASK)
        self.job(film_run_id=RUN, rules_version=7, film_history={}, source_review93={})
        self.assertEqual(self.invoke()['next_action'], 'get_task')
        self.job(film_run_id=RUN, rules_version=7, clips=[dict(text='modified')])
        report = self.invoke()
        self.assertEqual(report['items'][0]['error'], 'JOB_CHANGED')
        self.assertEqual(report['next_action'], 'film-resume')

    def test_stop_and_acknowledged_delivery(self):
        self.job('stop.json', writing_rejected_drafts=['one', 'two'])
        self.job(task_no=TASK)
        self.state(events=[dict(run_id=RUN, stage='delivery', outcome='passed', code='FILM_DELIVERED')])
        self.assertEqual(self.invoke()['next_action'], 'new_draft')
        self.state(events=[], last_delivery_event_id='b' * 32)
        result = self.invoke()
        self.assertEqual({i['status'] for i in result['items']}, {'stopped', 'completed'})
        self.assertTrue(result['allow_new_draft'])
        self.job('stop.json', writing_rejected_drafts=['one', 'two'], task_no=OTHER)
        self.assertEqual(self.invoke()['next_action'], 'get_task')

    def test_writing_material_digests(self):
        job = dict(project_key='shop', writing_version='0.2', writing_sources=['private'])
        job['writing_steps'] = [sha256(material(job, n)) for n in range(1, 7)]
        self.write('story.json', **job)
        self.assertEqual(self.invoke()['items'][0]['status'], 'ready')
        job['writing_sources'] = ['changed']
        self.write('story.json', **job)
        self.assertEqual(self.invoke()['items'][0]['status'], 'writing')

    def test_project_and_run_isolation(self):
        self.write('private.json', project_key='other', task_no=OTHER)
        self.write('unbound.json', task_no=OTHER)
        self.job(film_run_id=RUN, writing_steps=[])
        for event in (dict(run_id='b' * 32, task_no=OTHER),
                      dict(project_key='other', run_id=RUN, task_no=OTHER)):
            self.state(events=[event])
            result = self.invoke()
            self.assertEqual(len(result['items']), 1)
            self.assertEqual(result['items'][0]['status'], 'unknown')
            self.assertNotIn(OTHER, str(result))
        self.invoke(key='../shop', code=2)

    def test_broken_and_legacy(self):
        (self.root / 'private.mp4').write_bytes(b'local')
        self.job(segments=[dict(generation_quote={'quote_id': 'private'})])
        self.job('legacy.json', clips=[dict(file='private.mp4')])
        self.job('bad.json', task_id='private')
        self.job('broken.json', writing_version='0.2')
        (self.root / '.broken.json.film-state.json').write_text('{', encoding='utf-8')
        items = {i['job']: i['status'] for i in self.invoke()['items']}
        self.assertEqual(items, {'job.json': 'unknown', 'legacy.json': 'producing',
                                 'bad.json': 'unknown', 'broken.json': 'unknown'})

    def test_rules_are_not_jobs(self):
        self.handoff('writing')
        data = dict(film_run_id=RUN, shop_profile={'name': 'private'})
        self.job('rules.json', **data)
        self.job('response.json', **data)
        self.job('saved-rules.json', **data, effective_rules={}, segments=[])
        report = self.invoke()
        self.assertEqual(report['next_action'], 'film-preflight')
        self.assertEqual([i['job'] for i in report['items']], ['job.json'])

    def test_only_bound_default_legacy(self):
        old = dict(writing_version='0.2')
        old['writing_steps'] = [sha256(material(old, n)) for n in range(1, 7)]
        self.write('job.json', **old)
        self.state(events=[])
        self.assertFalse(self.invoke(key='default')['items'])
        snapshot = dict(project_key='default', source='get_content_rules', version=7)
        for run, key, snap in ((RUN, 'shop', snapshot), ('c' * 32, 'default', snapshot),
                               (RUN, 'default', dict(snapshot, source='unknown')),
                               (RUN, 'default', dict(snapshot, project_key='shop'))):
            self.write('.job.json.rule-check.json', run_id=run, project_key=key, snapshot=snap)
            self.assertFalse(self.invoke(key='default')['items'])
        self.write('.job.json.rule-check.json', run_id=RUN, project_key='default', snapshot=snapshot)
        self.assertFalse(self.invoke()['items'])
        self.assertEqual(self.invoke(key='default')['next_action'], 'film-preflight')
        self.write('.job.json.rule-check.json',film_run_id=RUN,**snapshot)
        self.assertEqual(self.invoke(key='default')['next_action'],'film-preflight')
        self.write('.job.json.rule-check.json',run_id=RUN,film_run_id='c'*32,**snapshot)
        self.assertFalse(self.invoke(key='default')['items'])
        self.write('.job.json.rule-check.json',run_id=RUN,project_key='default',snapshot=snapshot)
        self.state(events=[dict(run_id=RUN, task_no=TASK, project_key='default')])
        self.assertEqual(self.invoke(key='default')['next_action'], 'get_task')
        self.write('job.json', **old, film_run_id='d' * 32)
        self.assertFalse(self.invoke(key='default')['items'])

    def test_embedded_default_and_ambiguous_event(self):
        self.write('job.json', content_rules=dict(project_key='default', film_run_id=RUN),
                   writing_steps=[], clips=[dict(file='future.mp4')])
        self.assertFalse(self.invoke(key='default')['items'])
        self.state(events=[])
        self.assertEqual(self.invoke(key='default')['next_action'], 'film-writing')
        self.state(events=[dict(run_id=RUN, stage='generation', outcome='started')])
        self.assertEqual(self.invoke(key='default')['next_action'], 'verify_submission')

    def test_links_and_hidden_backups(self):
        source = self.job('.job.json.before-writing-test.json', task_no=TASK)
        os.link(source, self.root / 'linked.json')
        self.assertEqual(self.invoke()['items'], [])


if __name__ == '__main__':
    unittest.main()
