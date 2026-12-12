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
        self.run_steps(False)

    def test_concept(self):
        self.run_steps(True)

    def run_steps(self, concept):
        import quality91 as q
        from film_writing import advance
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job = fixture(root)
            if concept:
                job['event_profile']['footage_mode'] = 'concept'
                if shutil.which('ffmpeg') and shutil.which('ffprobe'):
                    track = root/job['music']
                    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','sine=880:d=36',str(track)],check=True)
                    job['music_license']['sha256'] = hashlib.sha256(track.read_bytes()).hexdigest()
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
            if concept:
                self.assertEqual(set(report['event_checks']),set(music_brand.CONCEPT_CHECKS))
                context = q.review_context(job)
                self.assertNotIn('documented_venue',context['checklist'])
                self.assertNotIn('event_day_climax',context['checklist'])
                self.assertIn('staged key play',context['writing_rules'][3][2])
            else:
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
            if concept:
                from film_writing import check_ready
                changed = json.loads(path.read_text(encoding='utf8'))
                changed['event_profile'].pop('footage_mode')
                with self.assertRaisesRegex(ValueError,'STEP_REQUIRED: 4'):
                    check_ready(changed)
                self.assertEqual(q.review_status(changed)['status'], 'blocked')
            r = subprocess.run([sys.executable,'toolkit.py','film-preflight',str(path),'--script-only'],
                               env=candidate_env(), capture_output=True)
            self.assertEqual(r.returncode,0,(r.stderr+r.stdout)[:1200])
            fields=json.loads(r.stdout)['video_quote_fields']
            self.assertEqual([entry['film_segment_number'] for entry in fields],[1,2,3])
            self.assertTrue(all('dialogue' not in entry and entry['film_form']=='music_brand' for entry in fields))

            inputs = root/'inputs.json'
            inputs.write_text(json.dumps(dict(prompt='Arena wide shot', first_frame_asset_id='asset_frame',
                                              reference_asset_ids=['asset_cast'], continuity_asset_id='asset_cast')),encoding='utf8')
            def call(*extra):
                r = subprocess.run([sys.executable,'toolkit.py','film-preflight',str(path),'--script-only',
                                    '--quote-segment','2','--quote-input',str(inputs),*extra],
                                   env=candidate_env(), capture_output=True)
                self.assertIn(r.returncode,(0,2),r.stderr)
                return json.loads(r.stdout)
            if concept and shutil.which('ffmpeg') and shutil.which('ffprobe'):
                full = subprocess.run([sys.executable,'toolkit.py','film-preflight',str(path),
                                       '--quote-segment','2','--quote-input',str(inputs)],
                                      env=candidate_env(),capture_output=True)
                self.assertEqual(full.returncode,0,(full.stdout+full.stderr)[:1200])
                self.assertEqual(json.loads(full.stdout)['get_balance'],call()['get_balance'])
            request = call()['get_balance']['quote_request']
            args = request['arguments']
            self.assertEqual(request['tool'],'animate_image')
            self.assertEqual(args['film_form'],'music_brand')
            self.assertEqual(args['film_segment_number'],2)
            self.assertEqual(args['reference_asset_ids'],['asset_frame','asset_cast'])
            self.assertFalse({'music','music_license','dialogue','native_dialogue_required'} & args.keys())
            quote = {k:args[k] for k in ('film_form','film_segment_number','film_run_id','client_request_id',
                                          'writing_draft_sha256','script_rules_revision','quality_policy_revision')}
            quote.update(quote_only=True, creates_task=False, reserves_credits=False, estimated_credits=60,
                         audio_mode='natural_sound_local_music',applied_reference_asset_ids=args['reference_asset_ids'],
                         configured_video_specification=dict(ratio='9:16',duration_seconds=15))
            response = root/'response.json'
            def verify(**changes):
                response.write_text(json.dumps(dict(structuredContent=dict(generation_quote=dict(quote,**changes)))),encoding='utf8')
                return call('--quote-response',str(response))
            self.assertEqual(verify()['quote_check']['estimated_credits'],60)
            legacy = dict(tool='animate_image', maximum_credits=60, expires_at='2099-01-01T00:00:00Z',
                          arguments=dict(prompt='thinknova-quoted-video:'+'b'*48,client_request_id=args['client_request_id']))
            checked = verify(legacy_creation=legacy)
            self.assertEqual(checked['quote_check']['creation_route'], 'legacy_creation.arguments')
            self.assertNotIn(legacy['arguments']['prompt'],json.dumps(checked))
            for bad in (dict(maximum_credits=61),dict(expires_at='2000-01-01T00:00:00Z'),
                        dict(arguments=dict(legacy['arguments'],client_request_id='wrong'))):
                error = verify(legacy_creation=dict(legacy,**bad))
                self.assertEqual(error['status'],'blocked')
                self.assertNotIn('quote_check',error)
            for changes in (dict(film_segment_number=1),dict(audio_mode='dialogue'),dict(film_form='event_promo'),
                            dict(applied_reference_asset_ids=['asset_cast']),dict(reserves_credits=True)):
                self.assertEqual(verify(**changes)['status'],'blocked')
            inputs.write_text('{"film_form":"event_promo"}',encoding='utf8')
            self.assertNotIn('get_balance',call())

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
            job['event_profile']['footage_mode'] = 'unknown'
            with self.assertRaisesRegex(ValueError,'FOOTAGE_MODE'):
                music_brand.validate(job)
            job['event_profile']['footage_mode'] = 'concept'
            with self.assertRaisesRegex(ValueError,'FOOTAGE_MODE'):
                music_brand.validate(dict(job, shop_profile={'category':'shop'}))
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
