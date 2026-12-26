import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import contextlib
import io
import os

import quality91
import source_review93 as review
from file_integrity import sha256


class SourceReview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.source = self.base / 'original.mp4'
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                        'testsrc2=size=160x120:rate=25', '-f', 'lavfi', '-i',
                        'sine=frequency=440', '-t', '1', str(self.source)], check=True)
        self.job = dict(project_key='shop', writing_policy_revision='92', writing_checks_revision='93',
                        quality_policy_revision='91', film_run_id='current', script_rules_revision='81',
                        film_history=dict(history_status='first_film', project_key='shop', film_run_id='current'),
                        clips=[dict(task_no='t1', file=self.source.name, start=.1, dur=.8)])
        self.path = self.base / 'job.json'
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.job), encoding='utf-8')

    def test_exempt(self):
        for changes in [dict(writing_checks_revision=None), dict(writing_policy_revision='91'),
                        dict(film_form='shop'), dict(shop_profile=dict(category='event_promo')),
                        dict(film_form='music_brand'), dict(story_narrative=True),
                        dict(script_rules_revision='81-exp1', quality_policy_revision='91-exp1')]:
            self.assertIsNone(review.verify({**self.job, **changes}, self.base))

    def test_workspace_evidence_and_first_film(self):
        folder = self.base / '原片 复核'
        folder.mkdir()
        job = folder / 'job.json'
        self.job['clips'][0]['file'] = str(self.source)
        self.job['film_history']['history_reason'] = 'current_video_only'
        job.write_text(json.dumps(self.job), encoding='utf8')
        seen = set()
        for args in ([], ['--compact']):
            result = subprocess.run([sys.executable, '-X', 'utf8', 'toolkit.py', 'film-source-review',
                                     str(job), *args], env=dict(os.environ, PYTHONIOENCODING='cp1252',
                                                               THINKNOVA_DISPATCHED_TOOLKIT=str(Path.cwd())),
                                    capture_output=True, encoding='utf8', check=True)
            data = json.loads(result.stdout)
            self.assertEqual(data['history_action'], 'first_film_confirmed')
            self.assertFalse(data['allow_delivery'])
            self.assertNotIn('asr_reason', data)
            sheet = Path(data['contact_sheet_paths'][0])
            self.assertEqual(sheet.parent.parent, folder)
            self.assertNotIn(sheet, seen)
            seen.add(sheet)
            self.assertTrue(sheet.read_bytes().startswith(b'\xff\xd8'))
            if not args:
                checks = data['source_review93']['clips'][0]['checks']
                self.assertEqual(checks['previous_similarity']['status'], 'first_film')
                self.assertEqual(checks['audio_video_sync']['status'], 'pending')
        self.job['film_history'].update(history_status='unknown', history_reason='video_scope_conflict')
        self.job['owner_first_film93'] = dict(confirmed=True, evidence='old', project_key='shop')
        self.assertEqual(review._history(self.job, folder)[0]['decision'], 'conflict')

    def test_review_failures(self):
        for function, failure, code in [
                ('review_directory', PermissionError(), 'FILM_REVIEW_ACCESS_DENIED'),
                ('preview', ValueError(), 'FILM_REVIEW_SAMPLING_FAILED'),
                ('sheet_paths', ValueError(), 'FILM_CONTACT_SHEET_INVALID')]:
            out = io.StringIO()
            with patch.object(review, function, side_effect=failure), contextlib.redirect_stdout(out):
                self.assertEqual(review.main([str(self.path)]), 2)
            data = json.loads(out.getvalue())
            self.assertEqual(data['error'], code)
            self.assertNotIn('asr_reason', data)
        out = io.StringIO()
        with patch('render.speech_review.recognize', side_effect=ImportError()), contextlib.redirect_stdout(out):
            self.assertEqual(review.main([str(self.path), '--transcribe']), 2)
        self.assertEqual(json.loads(out.getvalue())['asr_reason'], 'component_missing')

    def test_gate(self):
        original = sha256(self.source)
        cmd = [sys.executable, '-X', 'utf8', '-B']
        blocked = subprocess.run(cmd + ['render/assemble.py', str(self.path), '--json'], capture_output=True)
        self.assertEqual(blocked.returncode, 2)
        self.assertIn(review.ERROR.encode(), blocked.stdout)
        # Bypass the workspace updater; exercise only the local command registry.
        result = json.loads(subprocess.check_output(cmd + [
            '-c', 'import toolkit; raise SystemExit(toolkit.main())', 'film-source-review', str(self.path)]))
        self.assertEqual(len(list(Path(result['samples']).glob('*.png'))), 3)
        self.assertIs(result['preview_only'], True)
        self.assertIs(result['allow_delivery'], False)
        self.assertIs(result['allow_publish'], False)
        self.assertEqual(result['next_action'], 'review_contact_sheets')
        self.assertIn('联系表待审', result['message'])
        self.assertEqual(result['contact_sheets'][0]['name'], 'contact-001.jpg')
        report = self.job['source_review93'] = result['source_review93']
        row = report['clips'][0]
        with self.assertRaisesRegex(ValueError, 'segment=1 check=product_use'):
            review.verify(self.job, self.base)
        for key, check in row['checks'].items():
            check.update(status='first_film' if key == 'previous_similarity' else 'pass', evidence='fixture')
        row['checks']['audio_video_sync']['method'] = 'listened'
        self.save()
        proof = review.verify(self.job, self.base)
        for target, key, value in [(row, 'task_id', 'other'), (row, 'end', .8),
                                   (row['frames'][0], 'sha256', '0'*64), (report, 'project_key', 'other'),
                                   (row['checks']['audio_video_sync'], 'status', 'fail'),
                                   (row['checks']['product_use'], 'evidence', '')]:
            before = target[key]
            target[key] = value
            with self.assertRaises(ValueError):
                review.verify(self.job, self.base)
            target[key] = before
        video = self.base / 'delivery.mp4'
        video.write_bytes(self.source.read_bytes())
        receipt = self.base / 'receipt.json'
        receipt.write_text(json.dumps(dict(machine_check='pass', sha256=original,
                                           source_review93_sha256=proof)), encoding='utf-8')
        copy = dict(title='今天谁拿错了杯子？', body='你也遇过吗？', topics=['#AI', '#shop', '#tea'])
        package = dict(platforms=dict(tiktok=copy), video=str(video), sha256=original,
                       film_receipt=str(receipt), source_job93=str(self.path), source_review93_sha256=proof,
                       quality_policy_revision='91', writing_policy_revision='92', writing_checks_revision='93',
                       project_key='shop', asset_sha256=original, task_sha256=original,
                       source_clips=quality91.source_clips(self.job, self.base))
        copy['quality91_publication_review'] = dict(
            publication_sha256=quality91.publication_sha256(package, 'tiktok'), fact_evidence=[],
            checks={key: dict(status='pass', evidence=['fixture']) for key in quality91.PUBLICATION_CHECKS})
        self.assertEqual(quality91.publication_preflight(package, 'tiktok')['status'], 'ready_for_handoff')
        self.assertEqual(sha256(self.source), original)
        for bad in [dict(project_key='other'), dict(source_review93_sha256=''), dict(source_clips=[])]:
            self.assertEqual(quality91.publication_preflight({**package, **bad}, 'tiktok')['error'], review.ERROR)
        self.source.write_bytes(b'changed')
        self.assertEqual(quality91.publication_preflight(package, 'tiktok')['error'], review.ERROR)

    def approve(self, legacy=False):
        report = self.job['source_review93'] = (
            review._legacy_sample if legacy else review.preview)(self.job, self.base)
        for row in report['clips']:
            for key, check in row['checks'].items():
                first = key == 'previous_similarity' and not report['previous']
                check.update(status='first_film' if first else 'pass', evidence='local observation')
            if not legacy:
                row['checks']['audio_video_sync']['method'] = 'listened'
        return report

    def test_bound_missing_history_warns_only(self):
        raw = self.job['film_history']
        raw.update(history_status='unknown', previous=None, history_reason='other_video_without_delivery')
        report = self.job['source_review93'] = review.preview(self.job, self.base)
        checks = report['clips'][0]['checks']
        self.assertEqual(checks['previous_similarity']['status'], 'not_compared')
        with self.assertRaisesRegex(ValueError, 'product_use'):
            review.verify(self.job, self.base)
        for key, check in checks.items():
            if key != 'previous_similarity':
                check.update(status='pass', evidence='observed')
        checks['audio_video_sync']['method'] = 'listened'
        self.assertTrue(review.verify(self.job, self.base))
        checks['previous_similarity']['status'] = 'first_film'
        with self.assertRaisesRegex(ValueError, 'previous_similarity'):
            review.verify(self.job, self.base)
        for change in [dict(error='timeout'), dict(ok=False), dict(history_reason='service_error'),
                       dict(film_run_id='wrong'), dict(project_key='wrong'), dict(previous={}),
                       dict(history_reason='delivery_binding_invalid'), dict(history_reason='video_scope_conflict')]:
            job = dict(self.job, film_history=dict(raw, **change))
            self.assertEqual(review._history(job, self.base)[0]['decision'], 'conflict')

    def test_missing_word_timestamps_blocks_draft(self):
        from types import SimpleNamespace
        report = review.preview(self.job, self.base)
        with patch('render.speech_review.recognize', return_value=([SimpleNamespace(words=None)], None)) as worker:
            draft, = review.transcript_drafts(self.job, report, self.base, self.base)
        self.assertEqual(worker.call_count, 1)
        self.assertEqual((draft['status'], draft['asr_reason']), ('blocked', 'no_speech'))
        self.assertNotIn('transcript_file', draft)

    def test_reviewed_storyboard_defaults(self):
        clip = self.job['clips'][0]
        segment = dict(task_id='t1', duration_seconds=10, dialogue=[dict(speaker='A', text='hello')],
                       storyboard=[dict(start_seconds=0, end_seconds=10, dialogue_indexes=[1],
                                        framing='wide', action='wave', sound='voice')])
        self.job['segments'] = [segment]
        self.approve()
        self.assertTrue(review.verify(self.job, self.base))
        restored, = quality91.reviewed_render_clips(self.job)
        from store_storyboard import validate_segment
        validate_segment(restored, 1, 'en', duration=10)
        self.assertEqual(restored['task_id'], 't1')
        self.assertNotIn('dialogue', clip)
        for change in [dict(task_id='wrong'), dict(planned_seconds=9), dict(dialogue=[])]:
            with self.assertRaises(ValueError):
                quality91.reviewed_render_clips(dict(self.job, clips=[dict(clip, **change)]))

    def test_history_and_contact_sheet(self):
        self.job['film_history']['history_status'] = 'unknown'
        self.job['first_film93'] = True
        self.job['clips'].append(dict(task_no='t2', file=self.source.name))
        report = review.preview(self.job, self.base, self.base)
        self.assertEqual(report['history']['decision'], 'unknown')
        self.assertEqual([r['segment'] for r in report['clips']], [1, 2])
        self.assertEqual([[f['at'] for f in r['frames']] for r in report['clips']],
                         [[.12, .6, .88], [0, .52, .96]])
        self.assertEqual(sha256(self.base / 'contact-001.jpg'), report['contact_sheets'][0]['sha256'])
        self.approve()
        with self.assertRaisesRegex(ValueError, 'history'):
            review.verify(self.job, self.base)
        self.job['owner_first_film93'] = dict(confirmed=True, project_key='shop', evidence='owner checked archive')
        approved = self.approve()
        self.assertTrue(review.verify(self.job, self.base))
        checks = approved['clips'][1]['checks']
        checks['face_continuity']['evidence'] = ''
        with self.assertRaisesRegex(ValueError, 'segment=2 check=face_continuity missing evidence'):
            review.verify(self.job, self.base)
        checks['face_continuity']['evidence'] = 'local observation'
        for changes in [dict(project_key='other'), dict(film_run_id='other'),
                        dict(history_status='has_history'), dict(previous=dict(run_id='other'))]:
            job = {**self.job, 'film_history': {**self.job['film_history'], **changes}}
            with self.assertRaisesRegex(ValueError, 'history'):
                review.verify(job, self.base)
        self.job['previous_video93'] = self.source.name
        with self.assertRaisesRegex(ValueError, 'history'):
            review.verify(self.job, self.base)

    def test_local_cross_check(self):
        line = dict(speaker='A', text='local fixture')
        self.job['clips'][0]['dialogue'] = [line]
        row = self.approve()['clips'][0]
        check = row['checks']['audio_video_sync']
        check.update(method='local_transcript')
        transcript = self.base / 'private.json'
        data = dict(engine='fixture', source_sha256=sha256(self.source), segment=1,
                    lines=[dict(line, start=.1, end=.89)])
        transcript.write_text(json.dumps(data), encoding='utf-8')
        check.update(transcript_file=transcript.name, transcript_sha256=sha256(transcript))
        with self.assertRaisesRegex(ValueError, 'segment=1 check=audio_video_sync'):
            review.verify(self.job, self.base)
        check.update(mouth_checks=[dict(frames=['000001.png', '000002.png'], status='pass', evidence='observed')])
        self.assertTrue(review.verify(self.job, self.base))
        self.assertNotIn(line['text'], json.dumps(row))
        for changes in [dict(start=.2), dict(text='different'), dict(end=.95)]:
            data['lines'] = [dict(dict(line, start=.1, end=.89), **changes)]
            transcript.write_text(json.dumps(data), encoding='utf-8')
            check['transcript_sha256'] = sha256(transcript)
            with self.assertRaises(ValueError):
                review.verify(self.job, self.base)

    def test_archived_receipt(self):
        self.job.pop('film_history')
        report = self.approve(legacy=True)
        for frame in report['clips'][0]['frames']:
            image = review.media(['ffmpeg', '-nostdin', '-v', 'error', '-ss', str(frame['at']),
                                  '-i', str(self.source), '-map', '0:V:0', '-frames:v', '1', '-vf',
                                  'scale=480:-2', '-c:v', 'png', '-threads', '1', '-f', 'image2pipe', '-'])
            self.assertEqual(review.hashlib.sha256(image).hexdigest(), frame['sha256'])
        receipt = dict(machine_check='pass', sha256=sha256(self.source), source_review93_sha256=review.digest(report))
        self.assertEqual(review.verify_delivery(self.job, self.base, receipt, self.source), review.digest(report))
        self.job['film_history'] = dict(history_status='unknown', project_key='shop', film_run_id='current')
        self.assertEqual(review.verify_delivery(self.job, self.base, receipt, self.source), review.digest(report))
        self.save()
        proof = self.base / 'legacy.film.json'
        proof.write_text(json.dumps(receipt), encoding='utf-8')
        review.publication(dict(source_job93=str(self.path), film_receipt=str(proof), project_key='shop',
                                video=str(self.source), source_clips=quality91.source_clips(self.job, self.base),
                                **receipt))
        with self.assertRaises(ValueError):
            review.verify(self.job, self.base)
        with self.assertRaises(ValueError):
            review.verify_delivery(self.job, self.base, dict(receipt, sha256='bad'), self.source)

    def test_previous(self):
        previous = self.base / 'previous.mp4'
        previous.write_bytes(self.source.read_bytes())
        self.job.update(previous_video93=previous.name)
        self.job['film_history'].update(history_status='has_history',
                                        previous=dict(run_id='older', film_sha256=sha256(previous)))
        report = self.job['source_review93'] = review.sample(self.job, self.base)
        for item in report['clips'][0]['checks'].values():
            item.update(status='pass', evidence='fixture')
        report['clips'][0]['checks']['audio_video_sync']['method'] = 'human_review'
        self.assertTrue(review.verify(self.job, self.base))
        previous.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            review.verify(self.job, self.base)


if __name__ == '__main__':
    unittest.main()
