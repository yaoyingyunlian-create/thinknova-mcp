import shutil
import subprocess
import tempfile
import unittest


class EventLogoTest(unittest.TestCase):
    def test_reviewed_opening_and_closing_use_same_original(self):
        from store_storyboard import add_event_logo, validate_overlays
        review = dict(source_sha256='a' * 64, start_seconds=0, end_seconds=2, occupied_regions=[])
        closing = dict(review, source_sha256='b' * 64, start_seconds=12, end_seconds=15)
        job = dict(clips=[{}, {}, {}], event_promo=dict(logo_file='brand.png',
                   opening_review=review, closing_review=closing))
        add_event_logo(job)
        add_event_logo(job)
        validate_overlays(job['clips'])
        first, middle, last = job['clips']
        self.assertFalse(middle)
        self.assertEqual(len(first['product_overlays']), 1)
        self.assertEqual(last['product_overlays'][0]['placement_review'], closing)
        self.assertEqual(last['product_overlays'][0]['shape'], 'original')
        self.assertEqual(first['product_overlays'][0]['file'], last['product_overlays'][0]['file'])

from pathlib import Path

from store_storyboard import select_topics, use_quoted_revision, validate_film, validate_overlays


def segment(speaker):
    return {'planned_seconds': 15, 'dialogue': [{'speaker': speaker, 'text': 'Try it.'}],
            'storyboard': [{'start_seconds': 0, 'end_seconds': 15, 'framing': 'wide',
                            'action': 'Opens the box', 'sound': 'Paper', 'dialogue_indexes': [1]}]}


class OriginalJobRecovery(unittest.TestCase):
    def setUp(self):
        self.job = dict(script_rules_revision='81', quality_policy_revision='91',
                        writing_policy_revision='92', writing_checks_revision='93',
                        writing_review_revision='96', writing_policy_digest='a' * 64,
                        film_run_id='b' * 32, project_key='shop', out='result.mp4', speech_language='en',
                        film_form='genre', featured_service='Shoes', clips=[],
                        reversals=[dict(shot=i, result='Turn') for i in range(1, 5)])
        for i in range(1, 4):
            quote = dict(script_rules_revision='81', quality_policy_revision='91', writing_policy_revision='92',
                         writing_policy_digest='a' * 64, film_segment_number=i, duration_seconds=6)
            self.job['clips'].append(dict(file=f'{i}.mp4', task_no=f'task_{i:012x}', asset_id=f'asset_{i:012x}',
                duration_seconds=6, generation_quote=quote,
                dialogue=[dict(speaker=s, text=t) for s, t in [('Guest', 'Try it.'), ('Staff', 'Yes.')]],
                storyboard=[dict(start_seconds=k*3, end_seconds=(k+1)*3, framing='wide',
                                 action='Open box', sound='Paper', dialogue_indexes=[k+1]) for k in range(2)]))

    def test_only_render_accepts_missing_receipt_fields(self):
        import copy
        from store_storyboard import resolve_film_profile
        for key in ('writing_review_revision', 'film_segment_count'):
            job = copy.deepcopy(self.job)
            for clip in job['clips']:
                clip['generation_quote'][key] = self.job[key] if key in self.job else 3
            original = copy.deepcopy(job)
            resolve_film_profile(job)
            self.assertEqual(job['clips'], original['clips'])
            with self.assertRaisesRegex(ValueError, 'QUOTE_REVISION'):
                use_quoted_revision(job)
        for field, value in [('film_segment_count', 4), ('film_segment_count', '3'),
                             ('writing_review_revision', None), ('writing_review_revision', '95'),
                             ('project_key', 'other'), ('film_run_id', 'wrong'), ('film_segment_number', 3),
                             ('duration_seconds', 10), ('writing_policy_digest', 'wrong'),
                             ('script_rules_revision', '65'), ('task_no', 'other')]:
            job = copy.deepcopy(self.job)
            job['clips'][0]['generation_quote'][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                resolve_film_profile(job)
        for field, value in [('file', ''), ('task_no', ''), ('task_id', 'other'), ('task_no', 'task_000000000002')]:
            job = copy.deepcopy(self.job)
            job['clips'][0][field] = value
            with self.assertRaises(ValueError):
                resolve_film_profile(job)
        for change in [dict(task_no='other'), dict(asset_id='other'), dict(dialogue=[]),
                       dict(generation_quote=dict(film_segment_count=2)), dict(planned_seconds=8)]:
            job = copy.deepcopy(self.job)
            job['segments'] = [change, {}, {}]
            with self.assertRaises(ValueError):
                resolve_film_profile(job)
        job = copy.deepcopy(self.job)
        job['clips'][0]['generation_quote']['writing_draft_sha256'] = 'a' * 64
        job['clips'][1]['generation_quote']['writing_draft_sha256'] = 'b' * 64
        with self.assertRaises(ValueError):
            resolve_film_profile(job)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Local media tools unavailable')
    def test_local_recheck(self):
        import json
        import sys
        import source_review93
        from film_recovery import film_run_id
        from file_integrity import sha256
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            base = Path(directory)
            path = base / 'job.json'
            run = self.job['film_run_id'] = film_run_id(path)
            self.job['film_history'] = dict(history_status='unknown', history_reason='other_video_without_delivery',
                                            project_key='shop', film_run_id=run, previous=None)
            for i, clip in enumerate(self.job['clips'], 1):
                subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                                'testsrc2=size=180x320:rate=24', '-f', 'lavfi', '-i',
                                f'sine=frequency={400+i*100}:sample_rate=48000', '-t', '6',
                                '-c:v', 'libx264', '-c:a', 'aac', str(base / clip['file'])], check=True)
            report = self.job['source_review93'] = source_review93.preview(self.job, base)
            for row, clip in zip(report['clips'], self.job['clips']):
                for key, check in row['checks'].items():
                    if key != 'previous_similarity':
                        check.update(status='pass', evidence='synthetic test fixture')
                transcript = base / f"{row['segment']}.json"
                lines = [dict(line, start=k*3+.25, end=k*3+2.75, no_speech_prob=.01,
                              words=[dict(word=line['text'], start=k*3+.4, end=k*3+2.5, probability=.99)])
                         for k, line in enumerate(clip['dialogue'])]
                transcript.write_text(json.dumps(dict(engine='offline-fixture', segment=row['segment'],
                    source_sha256=row['source_sha256'], lines=lines)), encoding='utf-8')
                row['checks']['audio_video_sync'].update(method='local_transcript', transcript_file=transcript.name,
                    transcript_sha256=sha256(transcript), mouth_checks=[dict(status='pass', evidence='fixture',
                        frames=[f['name'] for f in row['frames'] if line['start'] <= f['at'] < line['end']])
                        for line in lines])
            path.write_text(json.dumps(self.job), encoding='utf-8')
            original = sha256(path)
            command = [sys.executable, '-B', '-X', 'utf8', '-c',
                       'import toolkit; raise SystemExit(toolkit.main())', 'film', str(path), '--recheck']
            for attempt in range(2):
                result = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=240)
                self.assertEqual(result.returncode, 0, result.stdout[:1200] + result.stderr[-600:])
                package = json.loads(result.stdout)
                self.assertEqual(package['run_id'], run)
                self.assertEqual(package['delivery_status'], 'delivered')
                self.assertEqual(sha256(path), original)
                self.assertEqual([c['task_id'] for c in package['source_clips']], [c['task_no'] for c in self.job['clips']])
                self.assertEqual([c['source_sha256'] for c in package['source_clips']], [r['source_sha256'] for r in report['clips']])
                self.assertFalse(any(e['stage'] == 'generation' for e in package['diagnostic_events']))
                if attempt:
                    self.assertEqual(package['sha256'], first)
                first = package['sha256']


class StoryboardTests(unittest.TestCase):
    def test_external_export_cannot_pass_revision_81_by_duration(self):
        from quality_policy import check_playback_receipt
        valid = dict(script_rules_revision='81', source_edit_seconds=50,
                     duration_seconds=40, final_playback_rate=1.25)
        check_playback_receipt(81, valid)
        for invalid in ({}, dict(valid, final_playback_rate=1.0), dict(valid, source_edit_seconds=40),
                        dict(valid, source_edit_seconds=None), dict(valid, duration_seconds=float('nan'))):
            with self.assertRaisesRegex(ValueError, 'FILM_81_PLAYBACK_UNVERIFIED'):
                check_playback_receipt('81', invalid)
        check_playback_receipt('64', {})

    def test_assembly_uses_saved_quote_revision_and_refuses_mixed_clips(self):
        legacy = {'generation_quote': {'script_rules_revision': '64'}}
        revised = {'generation_quote': {'script_rules_revision': '81'}}
        job = {'script_rules_revision': '81', 'clips': [legacy, legacy]}
        use_quoted_revision(job)
        self.assertEqual(job['script_rules_revision'], '64')
        with self.assertRaisesRegex(ValueError, 'FILM_81_QUOTE_REVISION_INVALID'):
            use_quoted_revision({'clips': [legacy, revised]})

    def test_whole_film_requires_two_ordered_turns_and_multiple_characters(self):
        segments = [segment('Guest'), segment('Staff'), segment('Guest')]
        turns = [{'shot': 1, 'result': 'A box opens'}, {'shot': 2, 'result': 'An old shoe is inside'}]
        validate_film(segments, 'en', turns)
        with self.assertRaisesRegex(ValueError, 'FILM_81_REVERSALS_INVALID'):
            validate_film(segments, 'en', turns[:1])
        segments[2]['storyboard'][0]['dialogue_indexes'] = [2]
        with self.assertRaisesRegex(ValueError, 'segment 3 shot 1'):
            validate_film(segments, 'en', turns)

    def test_topics_skip_repeats_and_expired_cards(self):
        base = {'grid_cell': 1, 'audience': 'parents', 'scene': 'court', 'concern': 'fit',
                'selling_point': 'size', 'opening': 'runs', 'story': 'misunderstanding'}
        card = {'id': 'old', 'category': 'peer', 'summary': 'Review', 'source': 'example',
                'selling_point': 'fit', 'source_date': '2026-11-01', 'expires_on': '2026-11-08',
                'editorial_check': 'pass'}
        next_topic = {**base, 'grid_cell': 2, 'scene': 'shop', 'opening': 'waits', 'card_id': 'old'}
        result = select_topics({'date': '2026-12-01', 'cards': [card], 'previous': base,
                                'candidates': [base, next_topic, {**base, 'grid_cell': 3}]})
        self.assertEqual(result['active_cards'], [])
        self.assertIsNone(result['selected'])
        self.assertTrue(result['refresh_due'])
        self.assertEqual(result['status'], 'collect_topics')

    def test_local_topic_replenishment_boundary(self):
        card = {'id':'bakery','summary':'Opening day','source':'shop-notes.md','selling_point':'bread',
                'category':'local','source_date':'2026-12-01','expires_on':'2026-12-20','editorial_check':'pass'}
        payload = {'date':'2026-12-07','last_successful_refresh':'2026-12-01','cards':[card]}
        self.assertFalse(select_topics(payload)['refresh_due'])
        self.assertTrue(select_topics(dict(payload, date='2026-12-08'))['refresh_due'])
        self.assertEqual(select_topics({'date':'2026-12-01','cards':[]})['status'], 'collect_topics')

    @unittest.skipUnless(shutil.which('ffmpeg'), 'Local FFmpeg unavailable')
    def test_overlay_uses_reviewed_space_and_retains_original_audio(self):
        from PIL import Image
        from render.assemble import apply_product_overlays, file_digest, probe, render_final_playback

        with tempfile.TemporaryDirectory(prefix='ThinkNova 素材 ') as directory:
            root = Path(directory)
            video = root / '原片 A.mp4'
            Image.new('RGB', (200, 200), 'red').save(root / '细节图.png')
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=blue:s=1080x1920:r=30:d=2',
                            '-f', 'lavfi', '-i', 'sine=440:duration=2', '-c:v', 'libx264', '-c:a', 'aac',
                            str(video)], check=True, timeout=30)
            item = {'kind': 'detail', 'file': '细节图.png', 'shape': 'circle', 'width': 200,
                    'corner': 'top_left', 'start_seconds': .2, 'end_seconds': 1.5}
            validate_overlays([{'product_overlays': [item]}])
            report = []
            args = ('ffmpeg', directory, str(video), str(video), [item], 0, 0, 2, [], 0, directory, report)
            self.assertEqual(apply_product_overlays(*args), str(video))
            self.assertEqual(report[0]['reason'], 'placement_review_unavailable')
            item['placement_review'] = {'source_sha256': file_digest(video), 'start_seconds': .2,
                                        'end_seconds': 1.5, 'occupied_regions': [[0, 0, 400, 500]]}
            output = apply_product_overlays(*args)
            self.assertEqual(report[-1]['status'], 'applied')
            self.assertGreater(report[-1]['x'], 500)
            logo = Image.new('RGBA', (200, 50))
            logo.paste((255, 0, 0, 255), (3, 2, 197, 48))
            logo.save(root / 'logo.png')
            item.update(file='logo.png', shape='original', kind='closing')
            validate_overlays([{'product_overlays': [item]}])
            output = apply_product_overlays(*args)
            self.assertEqual(report[-1]['status'], 'applied')
            with Image.open(root / 'product_0_1.png') as stamp:
                self.assertEqual(stamp.getbbox(), (3, 77, 197, 123))
                self.assertEqual(stamp.getpixel((100, 100)), (255, 0, 0, 255))
            faster = root / '1.25倍.mp4'
            render_final_playback('ffmpeg', output, str(faster), 1.25)
            duration, _, has_audio = probe('ffprobe', str(faster))
            self.assertAlmostEqual(duration, 1.6, delta=.07)
            self.assertTrue(has_audio)
            from array import array
            wav = subprocess.check_output(['ffmpeg', '-v', 'error', '-ss', '0.4', '-i', str(faster),
                                           '-t', '0.25', '-f', 's16le', '-ac', '1', '-ar', '16000', '-'])
            samples = array('h', wav)
            positive_crossings = sum(a <= 0 < b for a, b in zip(samples, samples[1:]))
            self.assertAlmostEqual(positive_crossings * 4, 440, delta=12)


    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Local media tools unavailable')
    def test_revision81_assemble_converts_source_dialogue_to_final_time_once(self):
        import json
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch

        from render import assemble

        with tempfile.TemporaryDirectory(prefix='ThinkNova 逐镜 ') as directory:
            root = Path(directory)
            source = root / '样片 01.mp4'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=160x284:rate=24',
                            '-f', 'lavfi', '-i', 'sine=440:sample_rate=48000', '-t', '15',
                            '-c:v', 'libx264', '-c:a', 'aac', str(source)], check=True, timeout=30)
            clips = [{**segment(speaker), 'file': source.name, 'task_id': f'task_store_81_{index}'}
                     for index, speaker in enumerate(('Guest', 'Staff', 'Guest'), 1)]
            job = root / 'job.json'
            job.write_text(json.dumps({
                'script_rules_revision': 81, 'speech_language': 'en',
                'featured_service': 'Shoes', 'closing_overlay': ['Stop by our shop'], 'out': 'result.mp4', 'clips': clips,
                'reversals': [{'shot': 1, 'result': 'A box opens'}, {'shot': 2, 'result': 'An old shoe is inside'}],
            }), encoding='utf-8')
            speech = [SimpleNamespace(words=[SimpleNamespace(word='Try it', start=.25, end=14.5)])]
            def checked(_ff, _fp, candidate, _srt, options):
                self.assertEqual(options['final_playback_rate'], 1.25)
                self.assertEqual(options['max_dur'], 60)
                return True, [], str(Path(candidate).with_suffix('.jpg')), ''

            with patch.object(sys, 'argv', ['assemble.py', str(job), '--json']), \
                    patch('speech_recovery.recognize', return_value=(speech, None)), \
                    patch.object(assemble, 'run_delivery_check', side_effect=checked), \
                    patch.object(assemble, 'emit') as emit:
                self.assertEqual(assemble.main(), 0)
            result = emit.call_args.args[0]
            self.assertAlmostEqual(result['duration_seconds'], result['source_edit_seconds'] / 1.25, delta=.16)
            self.assertGreater(result['duration_seconds'], 30)
            self.assertLess(result['duration_seconds'], 40)
            from quality_policy import check_playback_receipt
            proof = json.loads((root / 'result.mp4.film.json').read_text(encoding='utf-8'))
            check_playback_receipt('81', proof)
            self.assertEqual(proof['duration_seconds'], result['duration_seconds'])
            cues = assemble.parse_srt(str(root / 'result.srt'))
            self.assertEqual([item['text'] for item in cues], ['Try it.'] * 3)
            self.assertTrue(all(cue['end'] < result['duration_seconds'] for cue in cues))
