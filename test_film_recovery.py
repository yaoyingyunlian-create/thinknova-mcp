import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from film_recovery import caption_repair, pending_events, render_film, replacement_request
from local_state import state_lock


class FilmRecoveryTests(unittest.TestCase):
    def fixture(self, root):
        path = root / 'job.json'
        job = dict(film=True, quality_policy_revision='91', project_key='store_1', script_rules_revision='81',
                   clips=[dict(file='source.mp4', task_id='task_123456abcdef', text='private dialogue')])
        path.write_text(json.dumps(job), encoding='utf-8')
        (root / 'source.mp4').write_bytes(b'source')
        (root / 'manifest.json').write_text('{"version":"v3.1.83"}', encoding='utf-8')
        return path, job

    def test_local_recheck_budget_and_task_events(self):
        for report, reason in [
            (dict(error='CHECK_FAILED', diagnostics=[dict(code='FILM_CAPTION_ALIGNMENT_PENDING', clip=1)],
                  missing_caption_lines=[dict(clip=1)]), 'CAPTION_ALIGNMENT'),
            (dict(error='LOCAL_RENDER_FAILED', stage='joining', failure='FileNotFoundError'), 'TEMP_MISSING'),
            (dict(error='FILM_RENDER_REPORT_UNAVAILABLE'), 'ASSEMBLY_INTERRUPTED'),
            (dict(error='FILM_91_SILENCE_REMAINS', silence_edit={'clips': [[]]}), 'SILENCE_TRIM'),
        ]:
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                path, job = self.fixture(root)
                failure = subprocess.CompletedProcess([], 2, json.dumps(report))
                with patch('film_recovery.subprocess.run', return_value=failure) as run:
                    self.assertEqual(render_film(root, path, job)[0], 2)
                    self.assertEqual(run.call_count, 2)
                    self.assertEqual(run.call_args.args[0][2:], [str(path), '--json'])
                    self.assertEqual(run.call_args.kwargs['env']['THINKNOVA_RESUME_CAPTIONS'], '1')
                    events = pending_events(path)
                    self.assertEqual(events[2]['code'], 'FILM_AUTO_' + reason)
                    self.assertEqual((events[2]['stage'], events[2]['outcome']), ('recheck', 'started'))
                    self.assertEqual(events[-1]['outcome'], 'failed')
                    self.assertTrue(all(e['task_no'] == 'task_123456abcdef' and e['project_key'] == 'store_1'
                                        and e['toolkit_version'] == 'v3.1.83' and e['rule_version'] == '81' for e in events))
                    self.assertNotIn('private dialogue', json.dumps(events))
                    pending_events(path, {e['event_id'] for e in events})
                    render_film(root, path, job)
                    self.assertEqual(run.call_count, 2)
                    state = json.loads((root / '.job.json.film-state.json').read_text(encoding='utf-8'))
                    claim, = state['automatic_rechecks'].values()
                    self.assertEqual(claim['source_sha256'], [hashlib.sha256(b'source').hexdigest()])
                    self.assertEqual(claim['run_id'], events[0]['run_id'])
                    self.assertEqual(len(claim['script_sha256']), 64)
                    (root / 'source.mp4').write_bytes(b'other')
                    render_film(root, path, job)
                    (root / 'source.mp4').write_bytes(b'source')
                    render_film(root, path, job)
                    self.assertEqual(run.call_count, 5)

    def test_changed_inputs_and_disabled_recheck_stop_before_retry(self):
        for change in ('source', 'script', 'disabled', 'wrong_run'):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                path, job = self.fixture(root)
                if change == 'disabled':
                    job['repair_policy'] = {'recheck': False}
                if change == 'wrong_run':
                    job['film_run_id'] = '0' * 32
                path.write_text(json.dumps(job), encoding='utf-8')

                def interrupt(*args, **kwargs):
                    if change == 'source':
                        (root / 'source.mp4').write_bytes(b'changed')
                    if change == 'script':
                        path.write_text('{}', encoding='utf-8')
                    return subprocess.CompletedProcess([], 2, '{"error":"FILM_CHECK_TIMEOUT"}')

                with patch('film_recovery.subprocess.run', side_effect=interrupt) as run:
                    self.assertEqual(render_film(root, path, job)[0], 2)
                    run.assert_called_once()

    def test_concurrent_callers_share_one_recheck(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path, job = self.fixture(root)
            entered, release = Event(), Event()

            def render(*args, **kwargs):
                if kwargs['env']['THINKNOVA_RESUME_CAPTIONS'] == '0':
                    return subprocess.CompletedProcess([], 2, '{"error":"FILM_CHECK_TIMEOUT"}')
                entered.set()
                self.assertTrue(release.wait(4))
                return subprocess.CompletedProcess([], 0, '{"machine_check":"pass"}')

            with patch('film_recovery.subprocess.run', side_effect=render) as run, ThreadPoolExecutor(2) as pool:
                first = pool.submit(render_film, root, path, job)
                self.assertTrue(entered.wait(3))
                second = pool.submit(render_film, root, path, job)
                release.set()
                self.assertEqual(first.result(), second.result())
                self.assertEqual(run.call_count, 2)

    def test_no_automatic_review_override(self):
        for extra in [dict(dialogue_review={'clip': 1}), dict(native_audio_issues=[1]),
                      dict(diagnostics=[dict(code='FILM_91_ASR_UNVERIFIED')]),
                      dict(silence_edit={'clips': [[{'reasons': ['visual_action']}]]})]:
            with self.subTest(extra=extra), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                path, job = self.fixture(root)
                report = dict(error='FILM_91_SILENCE_REMAINS', **extra)
                with patch('film_recovery.subprocess.run', return_value=subprocess.CompletedProcess([], 2, json.dumps(report))) as run:
                    self.assertEqual(render_film(root, path, job)[0], 2)
                    self.assertEqual(run.call_count, 1)

    def test_interrupted_original_and_interrupted_retry_are_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path, job = self.fixture(root)
            with patch('film_recovery.subprocess.run', side_effect=KeyboardInterrupt) as run:
                for _ in range(2):
                    with self.assertRaises(KeyboardInterrupt):
                        render_film(root, path, job)
                for _ in range(2):
                    self.assertEqual(render_film(root, path, job)[0], 2)
                self.assertEqual(run.call_count, 2)
                self.assertEqual([e['code'] for e in pending_events(path) if e['outcome'] == 'started'],
                                 ['', 'FILM_AUTO_ASSEMBLY_INTERRUPTED'])

    def test_interrupted_human_review_resumes_at_unconfirmed_line(self):
        from render.review_dialogue import main, read_reviews
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'preview.mp4.film.json'
            items = [dict(line=i, candidate_source_seconds=[i, i+1]) for i in (2, 4)]
            record = dict(result=dict(dialogue_reviews=items))
            with patch('render.assemble.pending_media', return_value=(record, None, None)), \
                    patch('sys.stdin.isatty', return_value=True), patch('sys.stdout.isatty', return_value=True), \
                    patch('builtins.print'):
                with patch('builtins.input', side_effect=['YES', '2', '3', 'NO']), self.assertRaises(SystemExit):
                    main(path)
                saved = path.with_name('dialogue-review.json')
                self.assertEqual(len(read_reviews(saved, items)), 1)
                with patch('builtins.input', side_effect=['YES', '4', '5']):
                    main(path)
                self.assertEqual([r['gap'] for r in read_reviews(saved, items)], items)

    def test_partial_review_rejects_stale_and_duplicate_confirmations(self):
        from render.review_dialogue import pending_items, read_reviews
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'dialogue-review.json'
            item = dict(clip=1, line=2, task_no='original', source_sha256='a'*64,
                        script_sha256='b'*64, candidate_source_seconds=[1, 3])
            items = [item, dict(item, line=4)]
            first = dict(gap=item, confirmed=True, source_start=1.5, source_end=2)
            path.write_text(json.dumps(first), encoding='utf-8')
            self.assertEqual(read_reviews(path, pending_items({'dialogue_review': item})), [first])
            self.assertEqual(read_reviews(path, pending_items({'dialogue_reviews': items})), [first])
            for key in ('task_no', 'source_sha256', 'script_sha256'):
                with self.assertRaisesRegex(ValueError, 'REVIEW_MISMATCH'):
                    read_reviews(path, [dict(item, **{key: 'changed'})])
            path.write_text(json.dumps([first, first]), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'REVIEW_MISMATCH'):
                read_reviews(path, items)

    def test_revision91_recheck_without_preview_uses_original_inputs_once(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'manifest.json').write_text('{"version":"fixture"}', encoding='utf-8')
            path = root / 'job.json'
            job = dict(film_profile='store_v2', script_rules_revision='81', quality_policy_revision='91',
                       clips=[dict(file='clip.mp4')])
            path.write_text(json.dumps(job), encoding='utf-8')
            failure = dict(error='FILM_91_ASR_UNVERIFIED: shot 2 line 2', exit_code=2)
            with patch('film_recovery.subprocess.run', return_value=subprocess.CompletedProcess(
                    [], 2, stdout=json.dumps(failure))) as execute:
                self.assertEqual(render_film(root, path, job, True)[1]['error'], 'FILM_RECHECK_SOURCE_MISSING')
                execute.assert_not_called()
                (root / 'clip.mp4').write_bytes(b'fixture')
                for _ in range(2):
                    self.assertEqual(render_film(root, path, job, True)[1]['error'], failure['error'])
                execute.assert_called_once()
                self.assertEqual(execute.call_args.args[0][2], str(path))
                self.assertEqual(execute.call_args.kwargs['env']['THINKNOVA_RESUME_CAPTIONS'], '1')

    def test_only_single_bounded_gap_can_receive_verified_source_times(self):
        from render.review_dialogue import gap, confirmed_cue
        rows = [dict(line=i, status='located', source_start=a, source_end=b, text='fixture')
                for i, (a, b) in enumerate([(0.56, 2.94), (None, None), (9.19, 10.69), (12.75, 14.45)], 1)]
        rows[1].update(status='unmatched', text='咸豆浆点了才冲，才结花。')
        report = dict(status='reported', task_id='task_30d19d425d12', source_sha256='a'*64,
                      script_sha256='b'*64, lines=rows, applied_cut=[0, 16.083])
        item = gap(report, 2)
        self.assertEqual(item['candidate_source_seconds'], [2.94, 9.19])
        review = dict(gap=item, confirmed=True, source_start=4, source_end=7)
        self.assertEqual(confirmed_cue(item, review), (4, 7))
        for change in (dict(source_start=2), dict(source_end=10), dict(source_start=7),
                       dict(confirmed=False), dict(gap=dict(item, source_sha256='c'*64))):
            with self.assertRaises(ValueError):
                confirmed_cue(item, dict(review, **change))
        for other in (dict(report, out_of_order=True), dict(report, applied_cut=[1, 16]),
                      dict(report, lines=rows[:2]), dict(report, status='missing_audio')):
            self.assertIsNone(gap(other, 2))
        rows[2]['status'] = 'unmatched'
        self.assertIsNone(gap(report, 2))

    def test_cli_queues_early_faults_and_final_delivery_with_one_run(self):
        from io import StringIO
        import sys
        import toolkit

        def call(*args):
            with patch.object(sys, 'argv', ['toolkit.py', *args]), patch.object(sys, 'stdout', new_callable=StringIO) as output:
                toolkit.main()
                return json.loads(output.getvalue())

        with tempfile.TemporaryDirectory() as tmp:
            job = str(Path(tmp) / 'film.json')
            initial = call('film-events', job)
            self.assertEqual(initial['events'], [])
            with patch('render.preflight.film_preflight', side_effect=OSError('environment error')):
                failed = call('film-preflight', job)
            self.assertEqual(failed['run_id'], initial['run_id'])
            self.assertEqual(failed['diagnostic_events'][0]['code'], 'FILM_LOCAL_PREFLIGHT_FAILED')
            with patch('toolkit.film_review', return_value={'status': 'blocked', 'error': 'FILM_RECHECK_SOURCE_MISSING',
                                                           'delivery_status': 'preview_available'}):
                failure = call('film', job, '--recheck')
            self.assertEqual({row['stage'] for row in failure['diagnostic_events']}, {'preflight', 'recheck'})
            with patch('toolkit.film_review', return_value={'status': 'awaiting_review', 'delivery_status': 'delivered',
                                                           'sha256': 'a' * 64}):
                first = call('film', job)
                second = call('film', job)
            self.assertEqual(first['diagnostic_events'], second['diagnostic_events'])
            last = second['diagnostic_events'][-1]
            self.assertEqual((last['stage'], last['outcome'], last['code']), ('delivery', 'passed', 'FILM_DELIVERED'))
            self.assertEqual(len(call('film-events', job, '--ack', last['event_id'])['events']), 2)
            with patch('toolkit.film_review', return_value={'status': 'awaiting_review', 'delivery_status': 'delivered',
                                                           'sha256': 'a' * 64}):
                self.assertEqual(len(call('film', job)['diagnostic_events']), 2)
            for stage in ('writing', 'rule_check', 'publication'):
                result = call('film-events', job, '--record-stage', stage, '--outcome', 'passed',
                              '--project-key', 'shop_1', '--met-count', '999', '--unmet-count', '0', '--unknown-count', '1')
                item = result['events'][-1]
                self.assertEqual((item['stage'], item['met_count'], item['unmet_count'], item['unknown_count']),
                                 (stage, 999, 0, 1))
            self.assertEqual(len(call('film-events', job, '--legacy', '--ack', item['event_id'])['events']), 2)
            for invalid in ('-1', '1000'):
                self.assertIn('error', call('film-events', job, '--record-stage', 'rule_check', '--outcome', 'passed',
                                            '--met-count', invalid))
            self.assertEqual(len(call('film-events', job)['events']), 5)

    def test_denial_survives_ack_and_only_suppresses_matching_scope(self):
        from film_recovery import record_external_event, denied_request
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp) / 'film.json'
            def deny(digest):
                record_external_event(Path(__file__).parent, job, 'preflight', 'failed',
                                      'CLIENT_APPROVAL_DENIED', fingerprint=digest)
            deny('a'*64)
            deny('a'*64)
            events = pending_events(job)
            self.assertEqual(len(events), 1)
            pending_events(job, [events[0]['event_id']])
            deny('a'*64)
            self.assertEqual(pending_events(job), [])
            self.assertTrue(denied_request(job, 'a'*64))
            self.assertFalse(denied_request(job, 'b'*64))

    def test_captions_keep_existing_dialogue(self):
        job = {'clips': [{'dialogue': [{'text': '这是一个需要拆分的字幕测试'}]}]}
        revised = caption_repair(job)
        self.assertEqual(''.join(revised['clips'][0]['subs']), job['clips'][0]['dialogue'][0]['text'])
        self.assertTrue(all(len(line) <= 6 for line in revised['clips'][0]['subs']))
        self.assertTrue(revised['align_subtitles'])
        self.assertIsNone(caption_repair({'clips': [{'file': 'clip.mp4'}]}))

    def test_preview_recheck_and_offline_delivery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job_path = root / 'job.json'
            receipt_dir = root / 'film_pending_test'
            receipt_dir.mkdir()
            receipt = receipt_dir / 'preview.mp4.film.json'
            receipt.touch()
            job = {'film': True, 'clips': []}
            (root / 'manifest.json').write_text('{"version":"test"}', encoding='utf-8')
            failed = {'error': 'CHECK_FAILED', 'pending_receipt': str(receipt),
                      'diagnostics': [{'code': 'FILM_CHECK_TIMEOUT'}]}
            passed = {'machine_check': 'pass', 'film_receipt': 'tested'}
            with patch('film_recovery.subprocess.run', side_effect=[
                subprocess.CompletedProcess([], 2, json.dumps(failed)),
                subprocess.CompletedProcess([], 0, json.dumps(passed)),
            ]) as execute:
                code, result = render_film(root, job_path, job)
                self.assertEqual(code, 0)
                self.assertIn('--recheck', execute.call_args.args[0])
                self.assertEqual(execute.call_count, 2)
                self.assertEqual(render_film(root, job_path, job)[1]['run_id'], result['run_id'])
                self.assertEqual(execute.call_count, 2)
            events = pending_events(job_path)
            self.assertEqual([(e['stage'], e['outcome']) for e in events],
                             [('quality', 'started'), ('quality', 'failed'), ('recheck', 'started'), ('recheck', 'passed')])
            self.assertEqual(events, pending_events(job_path))
            self.assertEqual(pending_events(job_path, {events[0]['event_id']}), events[1:])
            self.assertNotIn(str(root), json.dumps(events))

    def test_copy_changes_do_not_render_and_old_preview_can_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / 'manifest.json'
            manifest.write_text('{"version":"old"}', encoding='utf-8')
            job_path = root / 'job.json'
            receipt = root / 'film_pending_test' / 'preview.mp4.film.json'
            receipt.parent.mkdir()
            preview = receipt.with_name('preview.mp4')
            preview.write_bytes(b'preview')
            receipt.write_text(json.dumps({'state': 'pending_check', 'machine_check': 'failed',
                                          'sha256': hashlib.sha256(preview.read_bytes()).hexdigest()}), encoding='utf-8')
            job = {'film': True, 'clips': []}
            failed = {'error': 'CHECK_FAILED', 'pending_receipt': str(receipt),
                      'diagnostics': [{'code': 'FILM_DIALOGUE_MISMATCH'}]}
            passed = {'machine_check': 'pass', 'film_receipt': 'tested'}
            with patch('film_recovery.subprocess.run', side_effect=[
                subprocess.CompletedProcess([], 2, json.dumps(failed)),
                subprocess.CompletedProcess([], 0, json.dumps(passed)),
            ]) as execute:
                first = render_film(root, job_path, job)
                self.assertEqual(render_film(root, job_path, {**job, 'platforms': {'youtube': {}}}), first)
                self.assertEqual(execute.call_count, 1)
                manifest.write_text('{"version":"new"}', encoding='utf-8')
                self.assertEqual(render_film(root, job_path, job, recheck=True)[0], 0)
                self.assertEqual(execute.call_args.args[0][2:4], ['--recheck', str(receipt)])

    def test_store_recheck_recovers_from_generic_receipt_using_originals(self):
        from quality_policy import store_job
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'manifest.json').write_text('{"version":"fixture"}', encoding='utf-8')
            job_path = root / 'job.json'
            receipt = root / 'film_pending_test' / 'preview.mp4.film.json'
            receipt.parent.mkdir()
            preview = receipt.with_name('preview.mp4')
            preview.write_bytes(b'preview')
            receipt.write_text(json.dumps({'state': 'pending_check', 'machine_check': 'failed',
                                          'sha256': hashlib.sha256(preview.read_bytes()).hexdigest(),
                                          'options': {}, 'result': {}}), encoding='utf-8')
            job = {'film_rules_revision': '2.4', 'film_schema_version': 3, 'short_dialogue_seconds': 30,
                   'dialogue_segment_count': 2, 'pending_receipt': str(receipt), 'clips': [{'file': 'original.mp4'}]}
            self.assertTrue(store_job(job))
            self.assertFalse(store_job({'film': True}))
            self.assertFalse(store_job({**job, 'film_profile': 'other'}))
            with patch('film_recovery.subprocess.run', return_value=subprocess.CompletedProcess([], 0, '{}')) as run:
                failure = render_film(root, job_path, job, recheck=True)[1]
                self.assertEqual(failure['error'], 'FILM_RECHECK_SOURCE_MISSING')
                self.assertEqual(failure['missing_clips'], [1])
                run.assert_not_called()
                (root / 'original.mp4').write_bytes(b'paid source')
                self.assertEqual(render_film(root, job_path, job, recheck=True)[0], 0)
                self.assertEqual(run.call_args.args[0][2:], [str(job_path), '--json'])
                preview.write_bytes(b'changed')
                self.assertEqual(render_film(root, job_path, job, recheck=True)[1]['error'],
                                 'PREVIEW_DIGEST_MISMATCH')
                self.assertEqual(run.call_count, 1)

    def test_interrupted_parent_uses_completed_preview_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            receipt = root / 'film_pending_test' / 'preview.mp4.film.json'
            receipt.parent.mkdir()
            receipt.touch()
            (root / 'manifest.json').write_text('{"version":"test"}', encoding='utf8')
            job_path = root / 'job.json'
            job = {'film': True, 'clips': []}
            failed = {'error': 'CHECK_FAILED', 'pending_receipt': str(receipt),
                      'diagnostics': [{'code': 'FILM_CHECK_TIMEOUT'}]}

            def child(args, **kwargs):
                if '--recheck' not in args:
                    return subprocess.CompletedProcess(args, 2, json.dumps(failed))
                checkpoint = Path(kwargs['env']['THINKNOVA_RENDER_CHECKPOINT'])
                checkpoint.write_text(json.dumps({'status': 'succeeded', 'machine_check': 'pass'}), encoding='utf8')
                raise KeyboardInterrupt

            with patch('film_recovery.subprocess.run', side_effect=child) as execute:
                with self.assertRaises(KeyboardInterrupt):
                    render_film(root, job_path, job)
                code, result = render_film(root, job_path, job)
                self.assertEqual(code, 0)
                self.assertEqual(result['machine_check'], 'pass')
                self.assertEqual(execute.call_count, 2)
            self.assertEqual([(e['stage'], e['outcome']) for e in pending_events(job_path)],
                             [('quality', 'started'), ('quality', 'failed'), ('recheck', 'started'), ('recheck', 'passed')])

    def test_paid_replacement_uses_one_stable_budget_checked_intent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job = root / 'job.json'
            job.write_text('{"repair_policy":{"paid_retake":true},"clips":[{},{}]}', encoding='utf8')
            (root / '.job.json.film-state.json').write_text(json.dumps({
                'run_id': 'a' * 32, 'code': 2, 'result': {'error': 'MEDIA_BLACK'},
            }), encoding='utf8')
            decision = {'authorized': True, 'remaining_approved_credits': 60, 'segment_index': 0,
                        'reason_code': 'MEDIA_BLACK', 'tool': 'animate_image', 'arguments': {'prompt': 'A clip'}}
            self.assertEqual(replacement_request(job, {**decision, 'authorized': False})['status'], 'authorization_required')
            quoted = replacement_request(job, decision)
            self.assertEqual(quoted['status'], 'quote_required')
            self.assertEqual(replacement_request(job, decision, 61)['status'], 'budget_blocked')
            request = replacement_request(job, decision, 60)
            self.assertEqual(request['arguments']['client_request_id'],
                             quoted['arguments']['quote_request']['arguments']['client_request_id'])
            self.assertEqual(request, replacement_request(job, decision))
            self.assertEqual(replacement_request(job, {**decision, 'segment_index': 1})['status'],
                             'replacement_already_reserved')

    def test_second_run_does_not_start_during_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with state_lock(root / '.job.json.film-state.json'):
                with patch('film_recovery.state_lock', side_effect=lambda path: state_lock(path, timeout=0)), patch('film_recovery.subprocess.run') as run:
                    self.assertEqual(render_film(root, root / 'job.json', {})[1]['error'], 'FILM_RUN_BUSY')
                    run.assert_not_called()
