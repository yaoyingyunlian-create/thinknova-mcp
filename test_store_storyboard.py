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
