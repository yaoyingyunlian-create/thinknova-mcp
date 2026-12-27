"""Synthetic local media only; ASR confidence fixtures are not real ASR acceptance."""
import json
import importlib.util
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import quality_policy
from render import assemble
from render.check_quality91 import detect, final_check, parse_silence, plan_edits, protected_windows, recognize91, speech_windows


class Quality91UnitTests(unittest.TestCase):
    def test_planned_silence_only_protects_matching_times(self):
        from render.check_quality91 import unplanned_silence
        self.assertEqual(unplanned_silence([(2, 8)], [[3, 5], [5, 7]], 10), [(2, 3), (7, 8)])
        with self.assertRaisesRegex(ValueError, 'SILENCE_REMAINS'):
            unplanned_silence([(0, 10)], [[0, 10]], 10)
        with self.assertRaisesRegex(ValueError, 'PROTECTION_INVALID'):
            unplanned_silence([(1, 3)], [[0, 20]], 10)

    def test_closing_duplicate_and_trim_start(self):
        job = dict(quality_policy_revision='91', closing_overlay=['Here!', 'A shop'])
        self.assertEqual(assemble.primary_caption_end(job, dict(start=6, end=9, text='Here.'), (7, 10)), 7)
        self.assertEqual(assemble.primary_caption_end(job, dict(start=1, end=2, text='Here.'), (7, 10)), 2)
        self.assertEqual(assemble.primary_caption_end(job, dict(start=8, end=9, text='Different'), (7, 10)), 9)
        self.assertEqual(assemble.edited_timestamp(11, 3, [(0, 2), (4, 7)]) / 1.25, 4)

    def test_aligned_uncertain_words_remain_protected(self):
        warnings = []
        word = SimpleNamespace(word='hello', start=1, end=2, probability=0.1)
        part = SimpleNamespace(words=[word], text='hello', no_speech_prob=0.01)
        with patch('render.check_quality91.recognize91', return_value=[part]):
            spans = speech_windows('fake', 15, 'ffmpeg', 'en', aligned=True, warnings=warnings, clip=2)
            self.assertEqual(spans, [(1, 2)])
            self.assertEqual(warnings[0]['words'], [1])
            for start in (0, None, math.nan, 15):
                part.words = [word, SimpleNamespace(word='again', start=start, end=3, probability=.9)]
                with self.assertRaisesRegex(ValueError, 'clip 2: invalid timestamp at word 2'):
                    speech_windows('fake', 15, 'ffmpeg', 'en', aligned=True, clip=2)

    def test_optional_closing_91_only(self):
        job = dict(out='out.mp4', clips=[dict(file='clip.mp4')], quality_policy_revision='91')
        assemble.validate_job(job)
        assemble.validate_job(dict(job, closing_overlay=[]))
        for invalid in (None, '', [42], ['']):
            with self.assertRaisesRegex(assemble.Stop, 'CLOSING_OVERLAY_INVALID'):
                assemble.validate_job(dict(job, closing_overlay=invalid))
        with self.assertRaisesRegex(assemble.Stop, 'CLOSING_OVERLAY_INVALID'):
            assemble.validate_job(dict(job, quality_policy_revision='90', closing_overlay=[]))

    def test_explicit_revision_only(self):
        for revision in (None, '90', 91, ''):
            self.assertFalse(quality_policy.silence91({'quality_policy_revision': revision}))
        self.assertTrue(quality_policy.silence91({'quality_policy_revision': '91'}))

    def test_unclosed_tail_and_edges(self):
        self.assertEqual(parse_silence('silence_start: 0\nsilence_end: 2\nsilence_start: 8', 15),
                         [(0, 2), (8, 15)])
        self.assertEqual(parse_silence('silence_start: 0', 15), [(0, 15)])
        self.assertEqual(parse_silence('', 15), [])
        with self.assertRaises(ValueError):
            parse_silence('silence_end: 5', 15)

    def test_default_edits_do_not_need_storyboard_opt_in(self):
        cuts, report = plan_edits([(0, 3), (5, 9), (11, 15)], 15, [(3, 5), (9, 11)], [], 1.25)
        self.assertGreater(sum(b-a for a, b in cuts), 7)
        for a, b in cuts:
            for c, d in [(2.8, 5.2), (8.8, 11.2)]:
                self.assertFalse(a < d and b > c)
        self.assertTrue(all(item['removed_seconds'] > 0 for item in report))
        self.assertLess(3 * (15 - sum(b-a for a, b in cuts)) / 1.25, 30)

    def test_action_not_whole_clip_exemption(self):
        clip = {'action_window': [6, 7], 'protected_intervals': [[10, 11]],
                'storyboard': [{'start_seconds': 12, 'end_seconds': 13, 'necessary_action': True}]}
        protected = protected_windows(clip, 15)
        cuts, _ = plan_edits([(5, 15)], 15, [(1, 3)], protected, 1.25)
        self.assertTrue(cuts)
        for a, b in cuts:
            self.assertTrue(all(b <= c or a >= d for c, d in protected))
        self.assertEqual(protected_windows({'start': 2, 'action_window': [4, 5]}, 10), [(2, 3)])
        self.assertEqual(protected_windows({'start': 2, 'cutaway': {'at': 3, 'dur': 1}}, 10), [(3, 4)])
        with self.assertRaises(ValueError):
            protected_windows({'protected_intervals': [[4, math.nan]]}, 15)

    def test_caption_and_overlay_remap(self):
        cuts, _ = plan_edits([(0, 3), (5, 9), (11, 15)], 15, [(3, 5), (9, 11)], [], 1.25)
        begin = assemble.edited_timestamp(9, 0, cuts)
        finish = assemble.edited_timestamp(11, 0, cuts)
        self.assertAlmostEqual(finish - begin, 2)
        self.assertLess(begin, 9)
        # The same function is used by captions and apply_product_overlays.
        self.assertAlmostEqual((finish - begin) / 1.25, 1.6)

    def test_asr_and_detector_fail_closed(self):
        good = SimpleNamespace(start=1.0, end=2.0, word='hello', probability=0.95)
        def segment(word):
            return SimpleNamespace(words=[word], text='hello', no_speech_prob=0.01)
        with patch('render.check_quality91.recognize91', return_value=[segment(good)]):
            self.assertEqual(speech_windows('fake', 15, 'ffmpeg', 'en'), [(1, 2)])
        for probability in (0.1, math.nan):
            word = SimpleNamespace(**{**good.__dict__, 'probability': probability})
            with patch('render.check_quality91.recognize91', return_value=[segment(word)]):
                with self.assertRaisesRegex(ValueError, 'ASR_UNVERIFIED'):
                    speech_windows('fake', 15, 'ffmpeg', 'en')
        with patch('render.check_quality91.recognize91', side_effect=ImportError('missing ASR')):
            with self.assertRaisesRegex(ValueError, 'ASR_UNVERIFIED'):
                speech_windows('fake', 15, 'ffmpeg', 'en')
        with patch('render.check_quality91.subprocess.run', side_effect=OSError('missing detector')):
            with self.assertRaisesRegex(ValueError, 'DETECTION_FAILED'):
                detect('missing', 'fake', 15)
        with self.assertRaisesRegex(ValueError, 'ASR_UNVERIFIED'):
            plan_edits([(0, 15)], 15, [], [], 1.25)

    def test_legacy_quiet_planner_still_requires_opt_in(self):
        self.assertEqual(assemble.plan_quiet_edits([(4, 8)], {'storyboard': []}, [(1, 2)], 20, 1.25)[0], [])

    def test_confidence_worker_protocol_and_timeout(self):
        payload = [{'text': 'hello', 'no_speech_prob': 0.01,
                    'words': [{'word': 'hello', 'start': 1, 'end': 2, 'probability': 0.95}]}]
        result = SimpleNamespace(returncode=0, stdout=json.dumps(payload))
        with patch('render.check_quality91.subprocess.run', return_value=result) as run:
            self.assertEqual(recognize91('fake', 'en', 'ffmpeg')[0].words[0].probability, 0.95)
            self.assertIn('--asr-worker', run.call_args[0][0])
        with patch('render.check_quality91.subprocess.run', side_effect=subprocess.TimeoutExpired('worker', 180)):
            with self.assertRaisesRegex(ValueError, 'ASR_UNVERIFIED'):
                speech_windows('fake', 15, 'ffmpeg', 'en')

    def test_privacy_gate_precedes_normalization_and_uses_job_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'job.json'
            path.write_text(json.dumps({'quality_policy_revision': '91', 'clips': [{}]}), encoding='utf-8')
            with patch.object(sys, 'argv', ['assemble.py', str(path)]), \
                    patch('privacy91.validate', return_value={'status': 'blocked', 'error': 'FILM_PRIVACY_REVIEW_REQUIRED'}) as validate, \
                    patch.object(assemble, 'norm_shot') as normalize:
                with self.assertRaisesRegex(assemble.Stop, 'FILM_PRIVACY_REVIEW_REQUIRED'):
                    assemble.main()
                self.assertEqual(validate.call_args.kwargs, {'media': True, 'base': directory})
                normalize.assert_not_called()
            self.assertEqual([item.name for item in Path(directory).iterdir()], ['job.json'])

    def test_real_privacy_blocks_unknown_and_changed_source(self):
        import privacy91
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'raw.mp4'
            source.write_bytes(b'synthetic binding only')
            requirements = {'version': 1, 'rules': [{'role': 'Guest', 'appearance': 'Blue coat',
                'restriction': 'no_front_face', 'original': 'No front face', 'source_reference': 'fixture'}]}
            report = {'status': 'pass', 'stage': 'video', 'review_source': 'managed_engine',
                'task_id': 'task_synthetic', 'film_run_id': 'fixture', 'project_key': 'fixture',
                'requirements_sha256': privacy91.digest(requirements), 'asset_id': 'asset_synthetic',
                'receipt_id': 'a' * 48, 'expires_at': time.time() + 3600, 'sampled_review': True,
                'every_frame_verified': False, 'source_sha256': assemble.file_digest(str(source))}
            job = {'quality_policy_revision': '91', 'privacy_requirements': requirements,
                'film_run_id': 'fixture', 'project_key': 'fixture',
                'clips': [{'file': source.name, 'task_id': 'task_synthetic', 'privacy_review': report}]}
            self.assertEqual(privacy91.validate(job, media=True, base=directory)['status'], 'ready')
            report['review_source'] = 'unknown'
            self.assertEqual(privacy91.validate(job, media=True, base=directory)['status'], 'blocked')
            report['review_source'] = 'managed_engine'
            job['clips'].append({'file': source.name, 'task_id': 'task_unreviewed'})
            self.assertEqual(privacy91.validate(job, media=True, base=directory)['status'], 'blocked')
            job['clips'].pop()
            source.write_bytes(b'changed source')
            self.assertEqual(privacy91.validate(job, media=True, base=directory)['error'], 'FILM_PRIVACY_SOURCE_CHANGED')


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg unavailable')
class Quality91MediaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='thinknova-quality91-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.ff, self.fp = shutil.which('ffmpeg'), shutil.which('ffprobe')

    def make_source(self):
        path = self.root / 'source.mp4'
        subprocess.run([self.ff, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=160x284:rate=30',
                        '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000',
                        '-af', "volume=0:enable='lt(t,3)+between(t,5,9)+gte(t,11)'",
                        '-t', '15', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', str(path)],
                       check=True, capture_output=True, timeout=30)
        return str(path)

    def duration(self, path):
        return assemble.probe(self.fp, str(path))[0]

    def test_absolute_check_entry_outside_repository(self):
        source = self.make_source()
        tone = self.root / 'tone.mp4'
        subprocess.run([self.ff, '-v', 'error', '-ss', '3.2', '-i', source, '-t', '1.5',
                        '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', str(tone)],
                       check=True, capture_output=True, timeout=30)
        python = str(Path(sys.executable).resolve())
        script = str((Path(assemble.HERE) / 'check.py').resolve())
        self.assertNotEqual(self.root.resolve(), Path(assemble.HERE).parent.resolve())
        env = dict(os.environ)
        env.pop('PYTHONPATH', None)
        env.pop('PYTHONHOME', None)
        for path, revision91, expected in ((str(tone), True, 0), (source, True, 2), (source, False, 0)):
            with self.subTest(revision91=revision91, media=Path(path).name):
                result = subprocess.run([python, script, path, '--ffmpeg', self.ff, '--ffprobe', self.fp,
                                         '--quality-58', '--allow-silent',
                                         *(['--quality-91'] if revision91 else [])],
                                        cwd=str(self.root), env=env, capture_output=True,
                                        text=True, encoding='utf-8', timeout=90)
                output = result.stdout + result.stderr
                self.assertNotIn('Traceback', output)
                self.assertNotIn('ModuleNotFoundError', output)
                self.assertEqual(result.returncode, expected, output)
                if revision91 and expected == 0:
                    self.assertIn('revision 91: final -35dB silence checked', output)
                elif revision91:
                    self.assertIn('[FILM_91_SILENCE_REMAINS]', output.split('-- FAIL --')[-1])

    def edited(self, source, protected=()):
        quiet = detect(self.ff, source, self.duration(source))
        cuts, report = plan_edits(quiet, 15, [(3, 5), (9, 11)], protected, 1.25)
        output = assemble.trim_store_dialogue(self.ff, source, 0, 15, cuts, str(self.root), 0)
        return output, cuts, report

    def test_real_head_tail_join_short_film_and_subtitles(self):
        source = self.make_source()
        assemble.check_store_source(self.ff, self.fp, source, 1)
        edited, cuts, report = self.edited(source)
        joined = self.root / 'joined.mp4'
        subprocess.run([self.ff, '-v', 'error', '-i', edited, '-i', edited, '-filter_complex',
                        '[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[v][a]', '-map', '[v]', '-map', '[a]',
                        '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', str(joined)],
                       check=True, capture_output=True, timeout=30)
        final = assemble.render_final_playback(self.ff, str(joined), str(self.root / 'final.mp4'), 1.25)
        duration = self.duration(final)
        self.assertLess(duration, 30)
        self.assertGreater(sum(item['removed_seconds'] for item in report), 7)
        final_check(self.ff, final, duration)
        start = assemble.edited_timestamp(3, 0, cuts) / 1.25
        end = assemble.edited_timestamp(5, 0, cuts) / 1.25
        subtitle = self.root / 'final.srt'
        assemble.write_srt([{'start': start, 'end': end, 'text': 'Synthetic dialogue'}], str(subtitle))
        parsed = assemble.parse_srt(str(subtitle))
        self.assertAlmostEqual(parsed[0]['end'] - parsed[0]['start'], 1.6, places=2)
        result = subprocess.run([sys.executable, str(Path(assemble.HERE) / 'check.py'), final,
                                 '--quality-91', '--film', '--store-film', '--store-final-playback',
                                 '--expected-final-seconds', str(duration), '--outro-start', str(duration),
                                 '--no-outro', '--native-dialogue', '--standard-production',
                                 '--dialogue-checked-per-clip', '--srt', str(subtitle)],
                                capture_output=True, text=True, encoding='utf-8', timeout=90)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_necessary_long_action_blocks_delivery(self):
        source = self.make_source()
        edited, cuts, _ = self.edited(source, [(5, 9)])
        self.assertTrue(cuts, 'protect only action interval, still trim head and tail')
        final = assemble.render_final_playback(self.ff, edited, str(self.root / 'protected.mp4'), 1.25)
        with self.assertRaisesRegex(ValueError, 'SILENCE_REMAINS'):
            final_check(self.ff, final, self.duration(final))
        planned = [[assemble.edited_timestamp(t, 0, cuts) / 1.25 for t in (5, 9)]]
        final_check(self.ff, final, self.duration(final), planned)

    def test_real_silent_join_detected_and_hard_under_native(self):
        source = self.make_source()
        with self.assertRaisesRegex(ValueError, 'SILENCE_REMAINS'):
            final_check(self.ff, source, 15)
        result = subprocess.run([sys.executable, str(Path(assemble.HERE) / 'check.py'), source,
                                 '--quality-91', '--native-dialogue', '--standard-production',
                                 '--dialogue-checked-per-clip', '--allow-silent'],
                                capture_output=True, text=True, encoding='utf-8', timeout=90)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn('[FILM_91_SILENCE_REMAINS]', result.stdout.split('-- FAIL --')[-1])

    def test_two_short_edges_form_a_long_join(self):
        source = self.make_source()
        first = assemble.trim_dialogue_shot(self.ff, source, 3, 5.9, str(self.root), 0)
        second = assemble.trim_dialogue_shot(self.ff, source, 8.1, 11, str(self.root), 1)
        final_check(self.ff, first, self.duration(first))
        final_check(self.ff, second, self.duration(second))
        joined = self.root / 'unsafe-join.mp4'
        subprocess.run([self.ff, '-v', 'error', '-i', first, '-i', second, '-filter_complex',
                        '[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[v][a]', '-map', '[v]', '-map', '[a]',
                        '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', str(joined)],
                       check=True, capture_output=True, timeout=30)
        with self.assertRaisesRegex(ValueError, 'SILENCE_REMAINS'):
            final_check(self.ff, str(joined), self.duration(joined))

    def test_corrupt_source_still_rejected(self):
        source = self.root / 'bad.mp4'
        source.write_bytes(b'not an mp4')
        with self.assertRaises((assemble.Stop, ValueError, KeyError, subprocess.CalledProcessError)):
            assemble.check_store_source(self.ff, self.fp, str(source), 1)

    @unittest.skipUnless(importlib.util.find_spec('PIL'), 'PIL absent; run using the existing Python media environment')
    def test_bounded_gap_preview_then_human_recheck(self):
        self.check_gap_preview(False)

    @unittest.skipUnless(importlib.util.find_spec('PIL'), 'PIL absent')
    def test_multiple_gaps_protect_pause_until_review(self):
        self.check_gap_preview(True)

    def check_gap_preview(self, multiple):
        from test_store_storyboard import segment
        source = Path(self.make_source())
        clips = [dict(segment(name), file=source.name, task_id=f'task_{i:012d}')
                 for i, name in enumerate(('Guest', 'Staff', 'Guest'), 1)]
        timings = [(3, 3.5), (3.6, 4), (4.1, 5)] + ([(9, 10), (10, 11)] if multiple else [(9, 11)])
        for clip in clips:
            lines = ['Wait.', 'Here.', 'Okay.'] + (['Thanks.'] if multiple else [])
            clip['dialogue'].extend([dict(speaker='Staff', text=text) for text in lines])
            clip['storyboard'][0]['dialogue_indexes'] = list(range(1, len(timings) + 1))
        path = self.root / 'job.json'
        path.write_text(json.dumps(dict(film=True, film_profile='store_v2', script_rules_revision='81',
            quality_policy_revision='91', speech_language='en', out='final.mp4', featured_service='Repair',
            closing_overlay=[], clips=clips, reversals=[dict(shot=1, result='Opens'), dict(shot=2, result='Finds')])),
            encoding='utf-8')

        def inspect(file, lines, lang, ff, duration, audio, cache, task, terms, *, resume, offline=False):
            rows = []
            for i, (a, b) in enumerate(timings, 1):
                missing = task.endswith('2') and i == 2
                if multiple:
                    missing |= (task.endswith('2') and i == 4) or (task.endswith('3') and i == 2)
                rows.append(dict(line=i, text=lines[i - 1]['text'], status='unmatched' if missing else 'located',
                                 source_start=None if missing else a, source_end=None if missing else b))
            return dict(status='reported', lines=rows, task_id=task, script_sha256='a'*64,
                        source_sha256=assemble.file_digest(file), retried_missing=resume)

        recognized = [SimpleNamespace(text='test', no_speech_prob=.01, words=[
            SimpleNamespace(start=t, end=t + 2, probability=.55, word='test') for t in (3, 9)])]
        with patch.object(sys, 'argv', ['assemble.py', str(path)]), \
                patch.object(os, 'environ', dict(os.environ, THINKNOVA_REVIEW_PREVIEW='1', THINKNOVA_DIALOGUE_REVIEW='null')), \
                patch('render.shot_dialogue.inspect_source', side_effect=inspect), \
                patch('render.check_quality91.recognize91', return_value=recognized), \
                patch.object(assemble, 'run_delivery_check', side_effect=lambda *a: (True, [], 'none', 'fixture')), \
                patch.object(assemble, 'emit') as emitted:
            self.assertEqual(assemble.main(), 2)
            result = emitted.call_args.args[0]
            self.assertTrue(Path(result['preview']).is_file())
            self.assertFalse((self.root / 'final.mp4').exists())
            self.assertEqual(result['stage'], 'shot 2 line 2')
            self.assertEqual(result['dialogue_review']['candidate_source_seconds'], [3.5, 4.1])
            self.assertIsNone(result['source_dialogue_timing'][1]['lines'][1]['source_start'])
            approvals = [dict(gap=item, confirmed=True, source_start=timings[item['line']-1][0],
                              source_end=timings[item['line']-1][1]) for item in result['dialogue_reviews']]
            if multiple:
                self.assertTrue(result['silence_review'])
                self.assertEqual([(r['gap']['clip'], r['gap']['line']) for r in approvals], [(2, 2), (2, 4), (3, 2)])
            os.environ['THINKNOVA_DIALOGUE_REVIEW'] = json.dumps(approvals if multiple else approvals[0])
            self.assertEqual(assemble.main(), 0)
            receipt = json.loads((self.root / 'final.mp4.film.json').read_text(encoding='utf-8'))
            self.assertEqual(receipt['confirmed_dialogue'], approvals if multiple else approvals[0])

    def test_actual_assembly_records_91_timeline(self):
        from PIL import Image
        import privacy91
        from test_store_storyboard import segment
        source = self.make_source()
        clips = [dict(segment(speaker), file=Path(source).name, task_id='task_synthetic_' + str(index))
                 for index, speaker in enumerate(('Guest', 'Staff', 'Guest'))]
        for clip in clips:
            clip['dialogue'].append({'speaker': 'Staff', 'text': 'Here.'})
            clip['storyboard'][0]['dialogue_indexes'] = [1, 2]
        stamp = self.root / 'product.png'
        Image.new('RGB', (200, 200), 'red').save(str(stamp))
        clips[0]['product_overlays'] = [{'file': str(stamp), 'kind': 'detail', 'shape': 'circle',
            'corner': 'top_left', 'width': 200, 'start_seconds': 9, 'end_seconds': 11,
            'placement_review': {'source_sha256': assemble.file_digest(source), 'start_seconds': 9,
                                 'end_seconds': 11, 'occupied_regions': []}}]
        job = {'film': True, 'film_profile': 'store_v2', 'script_rules_revision': '81',
               'quality_policy_revision': '91', 'speech_language': 'en', 'out': 'assembled.mp4',
               'featured_service': 'Repair', 'closing_overlay': [], 'clips': clips,
               'reversals': [{'shot': 1, 'result': 'Opens'}, {'shot': 2, 'result': 'Finds shoe'}]}
        requirements = {'version': 1, 'rules': [{'role': 'Guest', 'appearance': 'Blue coat',
            'restriction': 'no_front_face', 'original': 'No front face', 'source_reference': 'synthetic fixture'}]}
        job.update(privacy_requirements=requirements, film_run_id='fixture', project_key='fixture')
        for clip in clips:
            clip['privacy_review'] = {'status': 'pass', 'stage': 'video', 'review_source': 'managed_engine',
                'task_id': clip['task_id'], 'film_run_id': 'fixture', 'project_key': 'fixture',
                'requirements_sha256': privacy91.digest(requirements), 'asset_id': 'asset_synthetic',
                'receipt_id': 'a' * 48, 'expires_at': time.time() + 3600, 'sampled_review': True,
                'every_frame_verified': False, 'source_sha256': assemble.file_digest(source)}
        path = self.root / 'job.json'
        path.write_text(json.dumps(job), encoding='utf-8')
        native = {'status': 'aligned', 'cues': {'0': [3, 5], '1': [9, 11]}, 'task_id': 'synthetic'}
        recognized = [SimpleNamespace(text='test', no_speech_prob=0.01, words=[
            SimpleNamespace(start=t, end=t + 2, probability=0.55, word='test') for t in (3, 9)])]
        # Real FFmpeg normalization/edit/speed/loudnorm and final detector;
        # controlled recognition and unrelated editorial checks only.
        def gate(ff, fp, video, srt, options):
            final_check(ff, video, self.duration(video))
            self.assertEqual(options['quality_policy_revision'], '91')
            return True, [], str(self.root / 'no-sheet.jpg'), 'synthetic media gate'
        with patch.object(sys, 'argv', ['assemble.py', str(path)]), \
                patch('render.shot_dialogue.inspect_source', side_effect=lambda *a, **kw: {'lines': [{}, {}]}), \
                patch('render.shot_dialogue.protect_cut'), \
                patch('render.native_dialogue.inspect_store_clip', return_value=native), \
                patch('render.check_quality91.recognize91', return_value=recognized), \
                patch.object(assemble, 'run_delivery_check', side_effect=gate), \
                patch.object(assemble, 'emit') as emitted:
            self.assertEqual(assemble.main(), 0)
        output = emitted.call_args.args[0]
        self.assertEqual(output['quality_policy_revision'], '91')
        self.assertLess(output['duration_seconds'], 30)
        self.assertAlmostEqual(output['silence_edit']['original_seconds'], 45, places=1)
        self.assertGreater(output['silence_edit']['removed_seconds'], 20)
        self.assertAlmostEqual(output['silence_edit']['edited_source_seconds'] / 1.25,
                               output['duration_seconds'], delta=0.35)
        self.assertTrue(all(item['internal_cuts'] for item in output['edit_timeline']))
        movie = str(self.root / 'assembled.mp4')
        quiet = detect(self.ff, movie, self.duration(movie))
        captions = assemble.parse_srt(assemble.delivery_targets(movie)[1])
        self.assertEqual(len(captions), 6)
        self.assertEqual(len(quiet), 7)
        for cue, before, after in zip(captions, quiet, quiet[1:]):
            self.assertAlmostEqual(cue['start'], before[1], delta=0.3)
            self.assertAlmostEqual(cue['end'], after[0], delta=0.3)
        [overlay] = output['product_overlays']
        self.assertEqual(overlay['status'], 'applied')
        expected = assemble.edited_timestamp(9, 0, output['edit_timeline'][0]['internal_cuts']) / 1.25
        self.assertAlmostEqual(overlay['film_start_seconds'], expected, places=2)
        self.assertAlmostEqual(overlay['film_end_seconds'] - overlay['film_start_seconds'], 1.6, places=2)
        receipt = json.loads((self.root / 'assembled.mp4.film.json').read_text(encoding='utf-8'))
        self.assertIn('silence_edit', receipt)
        self.assertEqual(receipt['privacy_source_binding']['receipt_authenticity'],
                         'recheck_via_authenticated_get_result_before_publication')


if __name__ == '__main__':
    unittest.main()
