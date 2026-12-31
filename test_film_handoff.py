"""Offline restart tests; each command runs in a new interpreter."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from film_handoff import digest

CLI = Path(__file__).with_name('film_handoff.py').resolve()
TASK = 'task_123456789abc'


def write(path, data):
    path.write_text(json.dumps(data), encoding='utf-8')


class HandoffTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.job = root / 'job.json'
        self.journal = root / '.job.json.film-state.json'
        self.rules = root / '.job.json.rule-check.json'
        self.checkpoint = root / '.job.json.film-handoff.json'
        self.script = root / '确认稿.txt'
        self.script.write_text('private draft', encoding='utf-8')
        self.asset = root / 'clip.mp4'
        self.run_id = 'a' * 32
        self.data = dict(project_key='store', film_run_id=self.run_id, rules_version=7)
        write(self.job, self.data)
        write(self.journal, dict(run_id=self.run_id, events=[]))

    def invoke(self, command, *args, error=None):
        proc = subprocess.run([sys.executable, '-X', 'utf8', '-B', str(CLI), command,
                               str(self.job), *args], capture_output=True, encoding='utf-8', timeout=10)
        self.assertEqual(proc.returncode, 2 if error else 0, proc.stderr + proc.stdout)
        self.assertNotIn('private draft', proc.stdout)
        result = json.loads(proc.stdout)
        self.assertFalse(result['allow_create'])
        if error:
            self.assertEqual(result['error'], error)
        return result

    def save(self, stage='writing', spent=0, *extra, error=None):
        return self.invoke('film-handoff', '--stage', stage, '--spent-credits', str(spent),
                           '--script', self.script.name, *extra, error=error)

    def resume(self, *args, error=None):
        return self.invoke('film-resume', *args, error=error)

    def test_reviewed_materials_on_paid_writing_checkpoint(self):
        from test_film_materials93 import Materials93
        from film_handoff import preflight_materials
        from quality91 import draft_sha256
        fixture = Materials93()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        card = fixture.image()
        self.data.update(fixture.job)
        refs = dict(material_root=str(fixture.local.root), material_refs=self.data.pop('material_refs'))
        self.data.pop('material_root')
        self.data['story_receipt'] = {'review':'unchanged'}
        write(self.job,self.data)
        original = self.job.read_bytes()
        journal = self.journal.read_bytes()
        draft = draft_sha256(self.data)
        image = fixture.local.root / card['source']
        self.save('writing',6,'--task-no',TASK,'--asset',str(image))
        old = self.checkpoint.read_bytes()
        config = self.job.parent/'reviewed.json'
        write(config,dict(refs,segments=[]))
        self.resume('--bind-materials',config,error='MATERIAL_BINDING_INVALID')
        write(config,dict(refs,material_refs=[dict(refs['material_refs'][0],asset_id='asset_wrong')]))
        self.resume('--bind-materials',config,error='FILM_MATERIAL_UNVERIFIED')
        self.assertEqual(self.checkpoint.read_bytes(),old)
        write(config,dict(refs,material_refs=refs['material_refs'] * 2))
        self.resume('--bind-materials',config,error='MATERIAL_REFS_INVALID')
        write(config,refs)
        self.resume('--bind-materials',config,'--run-id','b'*32,error='RUN_MISMATCH')
        self.assertEqual(self.checkpoint.read_bytes(),old)
        self.assertEqual(preflight_materials(self.data,self.job,{})['missing_reason'],'no_in_use_image')
        receipt = self.resume('--bind-materials',config,'--run-id',self.run_id)
        self.assertEqual(receipt['task_nos'],[TASK])
        self.assertEqual(receipt['spent_credits'],6)
        self.assertEqual(receipt['bound_material_count'],1)
        saved = self.checkpoint.read_bytes()
        self.resume('--bind-materials',config)
        self.assertEqual(saved,self.checkpoint.read_bytes())
        self.assertEqual(next(self.job.parent.glob('*.bak')).read_bytes(),old)
        self.assertEqual(self.job.read_bytes(),original)
        self.assertEqual(self.journal.read_bytes(),journal)
        self.assertEqual(draft_sha256(json.loads(original)),draft)
        self.assertEqual(preflight_materials(self.data,self.job)['status'],'ready')
        self.assertIsNone(preflight_materials(self.data,self.job)['usage_segment'])
        self.assertEqual(preflight_materials(self.data,self.job,dict(reference_asset_ids=['asset_demo']))['status'],'ready')
        self.assertTrue(preflight_materials(self.data,self.job,dict(reference_asset_ids=['asset_wrong']))['blocks_quote'])
        write(config,dict(refs,material_refs=[]))
        self.resume('--bind-materials',config,error='MATERIAL_BINDING_CONFLICT')
        write(self.job,dict(self.data,segments=[{}]))
        self.resume(error='JOB_CHANGED')
        self.job.write_bytes(original)
        self.save('generation',6)
        self.assertEqual(self.resume()['bound_material_count'],1)
        self.resume('--bind-materials',config,error='WRITING_HANDOFF_REQUIRED')
        card['authorized'] = False
        fixture.local.save(card)
        self.assertTrue(preflight_materials(self.data,self.job)['blocks_quote'])

    def test_non_usage_binding_and_revoked_rights(self):
        from film_handoff import preflight_materials
        from test_film_materials93 import Materials93
        fixture = Materials93()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        card = dict(fixture.image(), in_use=False, visual_observation='顾客在家')
        fixture.local.save(card)
        self.data.update(fixture.job, segments=[dict(first_frame_asset_id='asset_demo')])
        self.data.pop('material_root')
        config = self.job.parent / 'reviewed.json'
        write(config, dict(material_root=str(fixture.local.root), material_refs=self.data.pop('material_refs')))
        write(self.job, self.data)
        self.save('writing', 0)
        self.resume('--bind-materials', config)
        self.assertEqual(self.resume()['bound_material_count'], 1)
        for args in (None, dict(film_segment_number=1, reference_asset_ids=['asset_demo'])):
            result = preflight_materials(self.data, self.job, args)
            self.assertEqual(result['missing_reason'], 'no_in_use_image', result)
            self.assertFalse(result['blocks_quote'])
            self.assertIsNone(result['usage_segment'])
            self.assertIsNone(result['usage_asset_id'])
        fixture.local.save(dict(card, authorized=False))
        self.resume(error='FILM_MATERIAL_UNVERIFIED')
        self.assertTrue(preflight_materials(self.data, self.job)['blocks_quote'])

    def test_directory_script(self):
        self.script = self.job.parent / '今日脚本'
        self.script.mkdir()
        target = self.script / 'DRAFT.txt'
        self.assertEqual(self.save(error='SCRIPT_MISSING')['missing_path'], str(target))
        target.write_text('private draft', encoding='utf-8')
        self.save()
        self.assertEqual(self.resume()['confirmed_script'], str(target))

    def legacy_checkpoint(self):
        self.save('generation', 168, '--task-no', TASK)
        record = json.loads(self.checkpoint.read_bytes())
        for key in ('handoff_version', 'core_fields', 'core_sha256', 'checksum'):
            del record[key]
        write(self.checkpoint, dict(record, checksum=digest(record)))
        return self.checkpoint.read_bytes()

    def test_review_writes_survive_fresh_sessions(self):
        self.data.update(segments=[dict(dialogue='original')], quote_id='quote')
        write(self.job, self.data)
        self.save('generation', 168, '--task-no', TASK)
        saved = self.checkpoint.read_bytes()
        for key in ('film_history', 'source_review93'):
            self.data[key] = dict(status='pending')
            write(self.job, self.data)
            result = self.resume()
            self.assertEqual((result['task_nos'], result['spent_credits']), ([TASK], 168))
        for field, value in [('segments', [dict(dialogue='original', film_history={})]),
                             ('task_no', 'task_abcdef123456'), ('spent_credits', 0), ('quote_id', 'other')]:
            write(self.job, {**self.data, field:value})
            self.assertEqual(self.resume(error='JOB_CHANGED')['changed_fields'], [field])
            self.save('generation', 168, error='JOB_CHANGED')
            if field == 'segments':
                self.save('assembly', 168, error='JOB_CHANGED')
        self.assertEqual(self.checkpoint.read_bytes(), saved)

    def test_legacy_upgrade_once_under_contention(self):
        old = self.legacy_checkpoint()
        write(self.job, dict(self.data, film_history={'history_status':'unknown'}, source_review93={}))
        procs = [subprocess.Popen([sys.executable, '-B', str(CLI), 'film-resume', str(self.job)],
                                  stdout=subprocess.PIPE) for _ in range(3)]
        for proc in procs:
            out = json.loads(proc.communicate(timeout=15)[0])
            self.assertEqual(proc.returncode, 0, out)
            self.assertEqual(out['spent_credits'], 168)
            self.assertFalse(out['allow_create'])
        self.assertEqual([x.read_bytes() for x in self.job.parent.glob('*.bak')], [old])
        self.assertEqual(json.loads(self.checkpoint.read_bytes())['handoff_version'], 2)
        self.assertEqual(self.resume()['task_nos'], [TASK])

    def test_legacy_needs_exact_backup(self):
        self.job.write_bytes(b'  ' + self.job.read_bytes())
        backup = self.job.parent / 'original.backup'
        backup.write_bytes(self.job.read_bytes())
        old = self.legacy_checkpoint()
        write(self.job, dict(self.data, film_history={}, price=0))
        self.resume('--original-job', str(backup), error='LEGACY_JOB_UNVERIFIED')
        self.save('assembly', 168, error='LEGACY_JOB_UNVERIFIED')
        write(self.job, dict(self.data, film_history={}))
        self.resume(error='LEGACY_JOB_UNVERIFIED')
        self.resume('--original-job', str(self.job), error='LEGACY_JOB_UNVERIFIED')
        self.assertEqual(self.checkpoint.read_bytes(), old)
        self.assertEqual(self.resume('--original-job', str(backup))['spent_credits'], 168)

    def test_three_restarts(self):
        self.save()
        first = self.resume()
        self.assertEqual(first['next_action'], 'film-preflight')
        self.assertEqual(first['confirmed_script'], str(self.script))
        self.save('generation', 60, '--task-no', TASK)
        second = self.resume()
        self.assertEqual(second['task_nos'], [TASK])
        self.assertEqual(second['next_action'], 'get_task')
        self.assertEqual(second['spent_credits'], 60)
        self.asset.write_bytes(b'original')
        self.data['clips'] = [dict(task_id=TASK, file=self.asset.name)]
        write(self.job, self.data)
        self.save('assembly', 60)
        third = self.resume()
        self.assertEqual(third['assets'], [str(self.asset)])
        self.assertEqual(third['stage'], 'assembly')
        self.assertEqual(third['task_nos'], [TASK])
        self.assertEqual(third['next_action'], 'get_task')
        self.assertEqual(self.resume(), third)
        self.save('writing', 0, error='STALE_HANDOFF')
        saved = self.checkpoint.read_bytes()
        self.asset.write_bytes(b'modified')
        self.resume(error='ASSET_CHANGED')
        self.save('assembly', 60, error='ASSET_CHANGED')
        self.assertEqual(saved, self.checkpoint.read_bytes())
        self.asset.unlink()
        self.resume(error='ASSET_MISSING')

    def test_identity_and_script(self):
        self.save()
        self.resume('--project-key', 'another', error='PROJECT_MISMATCH')
        self.resume('--run-id', 'b' * 32, error='RUN_MISMATCH')
        self.resume('--rules-version', '8', error='RULES_VERSION_MISMATCH')
        for key, value in [('project_key', 'another'), ('rules_version', 8)]:
            write(self.job, {**self.data, key: value})
            self.resume(error='HANDOFF_MISMATCH')
        write(self.job, dict(self.data, clips=[dict(text='new')]))
        self.resume(error='JOB_CHANGED')
        write(self.job, self.data)
        self.script.write_text('private other', encoding='utf-8')
        self.resume(error='SCRIPT_CHANGED')
        self.script.unlink()
        self.resume(error='SCRIPT_MISSING')

    def test_unknown_submission_and_late_receipt(self):
        self.resume(error='HANDOFF_MISSING')
        self.save('generation')
        self.assertEqual(self.resume()['next_action'], 'verify_submission')
        event = dict(task_no=TASK, run_id=self.run_id)
        write(self.journal, dict(run_id=self.run_id, events=[event]))
        self.assertEqual(self.resume()['task_nos'], [TASK])
        write(self.journal, dict(run_id='b' * 32))
        self.resume(error='RUN_MISMATCH')
        self.journal.unlink()
        self.resume(error='RUN_MISSING')
        self.assertFalse(self.journal.exists())

    def test_corrupt_checkpoint_cannot_drop_tasks(self):
        self.save('generation', 60, '--task-no', TASK)
        saved = json.loads(self.checkpoint.read_text(encoding='utf-8'))
        saved['task_nos'] = []
        write(self.checkpoint, saved)
        self.resume(error='INVALID_HANDOFF')
        self.save('generation', 60, error='INVALID_HANDOFF')

    def test_rules_and_extra_asset(self):
        del self.data['rules_version']
        write(self.job, self.data)
        self.save(error='RULES_VERSION_MISMATCH')
        snap = dict(project_key='store', version=7, defaults_revision=91)
        rules = dict(project_key='store', run_id=self.run_id, snapshot=snap)
        write(self.rules, rules)
        self.asset.write_bytes(b'original')
        self.save('writing', 0, '--asset', self.asset.name)
        self.assertEqual(self.resume()['rules_version'], 7)
        snap['defaults_revision'] = 92
        write(self.rules, rules)
        self.resume(error='HANDOFF_MISMATCH')
        snap['defaults_revision'] = 91
        write(self.rules, rules)
        self.asset.write_bytes(b'changed')
        self.resume(error='ASSET_CHANGED')


if __name__ == '__main__':
    unittest.main()
