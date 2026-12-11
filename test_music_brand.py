import hashlib
import os
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import music_brand
from test_quality91 import draft


def fixture(root):
    job = draft('event_promo')
    track = root / 'beat.wav'
    if not track.exists():
        track.write_bytes(b'fixture')
    job.update(film_form='music_brand', music=track.name,
               music_license=dict(source='test tone', commercial_use=True,
                                  sha256=hashlib.sha256(track.read_bytes()).hexdigest()))
    for clip in job['segments']:
        clip.pop('dialogue')
        for shot in clip['storyboard']:
            shot['dialogue_indexes'] = []
    return job


def candidate_env():
    return dict(os.environ, THINKNOVA_DISPATCHED_TOOLKIT=str(Path(__file__).resolve().parent), PYTHONUTF8='1')


class MusicTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'requires ffmpeg')
    def test_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=160x284:rate=24',
                            '-f', 'lavfi', '-i', 'sine=440:sample_rate=48000', '-t', '15',
                            '-c:v', 'libx264', '-c:a', 'aac', str(root/'shot.mp4')], check=True)
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'sine=880:d=5', str(root/'beat.wav')], check=True)
            silence = root / 'silence.wav'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'anullsrc=d=1', str(silence)], check=True)
            with self.assertRaisesRegex(ValueError, 'TRACK_UNUSABLE'):
                music_brand.verify_track('ffmpeg', silence, 1, -6)
            job = fixture(root)
            clips = [dict(file='shot.mp4', location=c['location'], duration_seconds=15,
                          storyboard=c['storyboard']) for c in job['segments']]
            plan = dict(clips=clips, featured_service='Arena', out='result.mp4', film_profile='store_v2',
                        script_rules_revision='81', quality_policy_revision='91', film_form='music_brand',
                        music=job['music'], music_license=job['music_license'])
            path = root/'job.json'
            path.write_text(json.dumps(plan), encoding='utf8')
            r = subprocess.run([sys.executable, 'toolkit.py', 'film', str(path)],
                               env=candidate_env(), capture_output=True, timeout=240)
            self.assertEqual(r.returncode, 0, (r.stdout+r.stderr)[-2000:])
            package = json.loads(r.stdout.decode('utf8'))
            self.assertEqual(package['film_form'], 'music_brand')
            self.assertEqual(package['review_requirements']['speech_status'], 'not_applicable')
            receipt = json.loads((root/'result.mp4.film.json').read_text(encoding='utf8'))
            self.assertEqual(receipt['speech_status'], 'not_applicable')
            self.assertEqual(receipt['machine_check'], 'pass')
            self.assertAlmostEqual(receipt['duration_seconds'], 36, delta=.25)
            self.assertEqual(receipt['final_playback_rate'], 1.25)
            self.assertEqual(receipt['music_sha256'], job['music_license']['sha256'])
            import array, cmath
            samples = array.array('h', subprocess.check_output(['ffmpeg','-v','error','-ss','8','-i',
                str(root/'result.mp4'),'-t','1','-ac','1','-ar','8000','-f','s16le','-']))
            def energy(hz):
                return abs(sum(x*cmath.exp(-2j*cmath.pi*hz*i/8000) for i,x in enumerate(samples)))
            for hz in (440, 880):
                self.assertGreater(energy(hz), max(10000, energy(1100)*10))

    def test_steps(self):
        import quality91 as q
        from film_writing import advance
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job = fixture(root)
            path = root/'draft.json'
            job.update(writing_sources=['arena.txt'], topic_hook_check=dict(used=False, source='local', reason='none'),
                       writing_candidates=[dict(grid=i, audience='player', scene=str(i), pain='nerves',
                                                opening_image=str(i), reason='visible') for i in (1,2,3)],
                       writing_story=dict(synopsis='life to arena', beat_plan='bass on jump', brand_plan='jersey and floor'))
            for card in job['knowledge_cards']:
                card['pain'] = 'nerves'
            path.write_text(json.dumps(job), encoding='utf8')
            for i in range(1, 6):
                advance(path, i)
            job = json.loads(path.read_text(encoding='utf8'))
            self.assertEqual(job['film_form'], 'music_brand')
            self.assertEqual(job['shop_profile']['category'], 'event_promo')
            old = job['quality91_review']
            report = q.review_template(job)
            self.assertIn('documented_venue',report['event_checks'])
            for group in ('checks','event_checks'):
                for check in report[group].values():
                    check.update(status='pass', evidence=['synthetic visual test'])
            report.update(reviewer='fixture', fact_evidence=old['fact_evidence'],
                          action_evidence=dict(old['action_evidence'],closing_lines=[]))
            report['independent_context'].update(isolated=True,evidence=['synthetic'])
            job['quality91_review']=report
            path.write_text(json.dumps(job), encoding='utf8')
            self.assertEqual(advance(path,6)['completed'],6)
            r = subprocess.run([sys.executable,'toolkit.py','film-preflight',str(path),'--script-only'],
                               env=candidate_env(), capture_output=True)
            self.assertEqual(r.returncode,0,(r.stderr+r.stdout)[:1200])
            fields=json.loads(r.stdout)['video_quote_fields']
            self.assertEqual([entry['film_segment_number'] for entry in fields],[1,2,3])
            self.assertTrue(all('dialogue' not in entry and entry['film_form']=='music_brand' for entry in fields))

    def test_invalid(self):
        from quality91 import check_structure
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job = fixture(root)
            music_brand.validate(job,root)
            from store_storyboard import use_quoted_revision
            job['segments'][0]['generation_quote'] = dict(script_rules_revision='81', film_form='genre')
            with self.assertRaisesRegex(ValueError,'QUOTE_FILM_FORM'):
                use_quoted_revision(job)
            job['segments'][0].pop('generation_quote')
            for changes in (dict(voice='tts.wav'), dict(audio='mute'), dict(dialogue=[dict(text='hi')])):
                with self.assertRaises(ValueError):
                    music_brand.validate(dict(job, segments=[dict(c,**changes) for c in job['segments']]))
            with self.assertRaises(ValueError):
                check_structure(dict(job,film_form='event_promo'))
            (root/job['music']).write_bytes(b'altered')
            with self.assertRaisesRegex(ValueError,'SOURCE_CHANGED'):
                music_brand.validate(job,root)
            job['segments'][0]['storyboard'][0]['dialogue_indexes'] = [1]
            with self.assertRaisesRegex(ValueError,'SHOT_INVALID'):
                music_brand.validate(job)
