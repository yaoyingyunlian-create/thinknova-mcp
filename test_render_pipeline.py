"""Real local media smoke using synthetic video/audio only."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import automation


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Local media tools unavailable')
class RenderTests(unittest.TestCase):
    def test_normalize_concat_loudness_and_quality_gate(self):
        with tempfile.TemporaryDirectory(prefix='thinknova-local-render-') as directory:
            root=Path(directory).resolve()
            self.assertTrue(root.name.startswith('thinknova-local-render-'))
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=160x284:rate=30','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','3','-c:v','libx264','-c:a','aac','-shortest',str(root/'shot0.mp4')],check=True,capture_output=True,timeout=30)
            result=automation.compose(root,1)
            probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','stream=width,height,codec_type','-of','json',str(result)]))
            video=next(x for x in probe['streams'] if x['codec_type']=='video')
            self.assertEqual((video['width'],video['height']),(1080,1920))
            self.assertTrue(any(x['codec_type']=='audio' for x in probe['streams']))


    def test_standard_store_assembly_preserves_late_and_reversed_native_dialogue(self):
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch
        from render import assemble

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'shop source.mp4'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=160x284:rate=24',
                            '-f', 'lavfi', '-i', 'sine=frequency=400:sample_rate=48000', '-t', '10',
                            '-c:v', 'libx264', '-c:a', 'aac', str(source)], check=True, timeout=20)
            job = root / 'job.json'
            job.write_text(json.dumps({
                'film_profile': 'store_v2', 'film_schema_version': 3, 'script_rules_revision': '64',
                'short_dialogue_seconds': 10, 'dialogue_segment_count': 1, 'speech_language': 'en',
                'featured_service': 'Coffee', 'closing_overlay': ['Cafe'], 'out': 'result.mp4',
                'clips': [{'file': source.name, 'task_id': 'task_synthetic', 'start': 0.2, 'dur': 6,
                           'dialogue': [{'speaker': 'Guest', 'text': 'Coffee first.'},
                                        {'speaker': 'Staff', 'text': 'Try this.'}]}],
            }), encoding='utf-8')
            words = [SimpleNamespace(word='Try this', start=0.6, end=1.7),
                     SimpleNamespace(word='Coffee first', start=8, end=9.4)]
            def gate(_ff, _fp, candidate, _srt, _options):
                return True, [], str(Path(candidate).with_suffix('.jpg')), ''
            with patch.object(sys, 'argv', ['assemble.py', str(job), '--json']), \
                    patch('speech_recovery.recognize', return_value=([SimpleNamespace(words=words)], None)) as asr, \
                    patch.object(assemble, 'run_delivery_check', side_effect=gate), patch.object(assemble, 'emit') as emit:
                self.assertEqual(assemble.main(), 0)
            output = emit.call_args.args[0]
            [report] = output['source_dialogue_timing']
            self.assertEqual(report['actual_order'], [2, 1])
            self.assertEqual(report['cut_dialogue_lines'], [1])
            first, second = report['lines']
            self.assertGreater(first['film_start'], second['film_start'])
            self.assertEqual(first['source_start'], 8)
            self.assertNotEqual(first['source_start'], first['film_start'])
            captions = (root / 'result.srt').read_text(encoding='utf-8')
            self.assertLess(captions.index('Try this.'), captions.index('Coffee first.'))
            self.assertGreater(output['duration_seconds'], 9)
            self.assertTrue((root / 'result.mp4').is_file())
            asr.assert_called_once()

    def test_reference_tail_is_the_last_frame_in_strict_portrait(self):
        from PIL import Image
        from file_integrity import sha256
        from toolkit import prepare_video_tail

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for shape, duration in [('768x1344', 3), ('720x1280', 1)]:
                with self.subTest(shape=shape):
                    source = root / f'clip {shape}.mp4'
                    result = root / f'tail {shape}.jpg'
                    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                                    f'color=red:s={shape}:r=4:d={duration - 0.5}', '-f', 'lavfi', '-i',
                                    f'color=blue:s={shape}:r=4:d=0.5', '-filter_complex', 'concat=n=2:v=1:a=0',
                                    '-c:v', 'libx264', str(source)], check=True, timeout=30)
                    before = sha256(source)
                    info = prepare_video_tail(source, result)
                    self.assertEqual(info['timestamp_ms'], duration * 1000 - 250)
                    self.assertEqual((info['source_sha256'], info['sha256']), (before, sha256(result)))
                    with Image.open(result) as picture:
                        self.assertEqual(picture.size, (720, 1280))
                        red, _, blue = picture.getpixel((360, 640))
                        self.assertGreater(blue, red + 100)
                    with self.assertRaisesRegex(ValueError, 'REFERENCE_OUTPUT_EXISTS'):
                        prepare_video_tail(source, result)
                    self.assertEqual(sha256(source), before)
            invalid = root / 'invalid.mp4'
            invalid.write_bytes(b'no video')
            with self.assertRaisesRegex(ValueError, 'REFERENCE_VIDEO_TAIL_UNAVAILABLE'):
                prepare_video_tail(invalid, root / 'broken.jpg')
            self.assertFalse((root / 'broken.jpg').exists())

    def test_pending_preview_recheck(self):
        from render import assemble
        from publish.dispatch import film_review
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video, output = root / 'render.mp4', root / 'final.mp4'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                            'testsrc2=size=64x64:rate=12', '-t', '1', '-c:v', 'libx264', str(video)],
                           check=True, capture_output=True, timeout=20)
            settings = {'outro_start': 0.8, 'speech_language': 'zh', 'max_dur': 40}
            with patch.object(assemble, 'emit') as emit:
                self.assertEqual(assemble.save_pending(shutil.which('ffmpeg'), str(video), None,
                                 str(root / 'missing.jpg'), str(output), settings, {}, [], 'speech crash'), 2)
            preview = Path(emit.call_args.args[0]['preview'])
            receipt = Path(emit.call_args.args[0]['pending_receipt'])
            self.assertFalse(output.exists())
            self.assertEqual(preview.read_bytes(), video.read_bytes())
            with self.assertRaisesRegex(RuntimeError, 'FILM_CHECK_REQUIRED'):
                film_review(root / 'publish.json', {'job': {}, 'artifacts': [
                    {'role': 'video', 'file': str(preview), 'sha256': assemble.file_digest(preview)}]})
            preview.write_bytes(b'changed')
            with patch.object(assemble, 'run_delivery_check') as check:
                with self.assertRaisesRegex(assemble.Stop, 'PREVIEW_DIGEST_MISMATCH'):
                    assemble.recheck(str(receipt), False)
                check.assert_not_called()
            preview.write_bytes(video.read_bytes())

            def passed(_ff, _fp, rendered, _srt, options):
                self.assertEqual(options, settings)
                sheet = Path(rendered).with_name('delivery_sheet.jpg')
                sheet.write_bytes(b'test contact sheet')
                return True, [], str(sheet), ''

            with patch.object(assemble, 'run_delivery_check', side_effect=passed), patch.object(assemble, 'emit'):
                self.assertEqual(assemble.recheck(str(receipt), False), 0)
            proof = json.loads((root / 'final.mp4.film.json').read_text(encoding='utf-8'))
            self.assertEqual(proof['sha256'], assemble.file_digest(output))
            self.assertEqual(proof['machine_check'], 'pass')



if __name__=='__main__':unittest.main()
