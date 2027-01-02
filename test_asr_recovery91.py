"""Offline fixtures only. No speech model, installer or paid task."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from file_integrity import sha256
from film_recovery import render_film
from render import assemble
from render.check_quality91 import ASR_ACTIONS, speech_windows, transcript_segments
from render.shot_dialogue import protect_cut, reviewed_source, store_native_timing
import source_review93
import test_film_recovery
import test_source_review93


class AsrRecovery(unittest.TestCase):
    def setUp(self):
        self.line = dict(speaker='A', text='local fixture', start=.1, end=.89, no_speech_prob=.01,
                         words=[dict(word='local', start=.2, end=.4, probability=.95),
                                dict(word=' fixture', start=.5, end=.8, probability=.7)])

    def test_verified_source_to_caption_and_word_windows(self):
        fixture = test_source_review93.SourceReview()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        clip = fixture.job['clips'][0]
        clip['dialogue'] = [dict(speaker='A', text='local fixture')]
        row = fixture.approve()['clips'][0]
        transcript = fixture.base / 'transcript.json'
        transcript.write_text(json.dumps(dict(engine='offline-fixture', segment=1,
            source_sha256=sha256(fixture.source), lines=[self.line])), encoding='utf-8')
        check = row['checks']['audio_video_sync']
        check.update(method='local_transcript', transcript_file=transcript.name, transcript_sha256=sha256(transcript),
                     mouth_checks=[dict(status='pass', evidence='fixture', frames=['000001.png', '000002.png'])])
        token = source_review93.verify(fixture.job, fixture.base)
        args = fixture.job, fixture.base, 0, token, fixture.source, 1
        report, lines = reviewed_source(*args)
        protect_cut(clip, 1, report, require_complete=True)
        timing = store_native_timing(report)
        self.assertEqual(timing['status'], 'aligned')
        self.assertEqual(timing['cues']['0'][0], 0)
        self.assertAlmostEqual(timing['cues']['0'][1], .79)
        with patch('render.check_quality91.recognize91') as worker:
            warnings = []
            windows = speech_windows('fixture', .8, 'ffmpeg', 'en', aligned=True, transcript=lines,
                                     warnings=warnings, clip=1, offset=.1)
            worker.assert_not_called()
            self.assertEqual(warnings[0]['words'], [2])
            self.assertAlmostEqual(windows[1][1], .7)
        for obj, field, replacement in [(check['mouth_checks'][0], 'frames', []),
                                        (clip, 'start', .2), (clip['dialogue'][0], 'text', 'other')]:
            before = obj[field]
            obj[field] = replacement
            with self.assertRaisesRegex(ValueError, 'evidence_invalid'):
                reviewed_source(*args)
            obj[field] = before
        transcript.write_bytes(transcript.read_bytes() + b' ')
        with self.assertRaisesRegex(ValueError, 'evidence_invalid'):
            reviewed_source(*args)
        fixture.source.write_bytes(b'changed')
        transcript.write_bytes(transcript.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError, 'evidence_invalid'):
            reviewed_source(*args)

    def test_line_alone_requires_real_worker_and_matching_words(self):
        plain = [{k: v for k, v in self.line.items() if k not in ('words', 'no_speech_prob')}]
        for error, cause in [(ImportError(), 'component_missing'),
                             (RuntimeError('SPEECH_MODEL_UNAVAILABLE: model_cache_missing'), 'model_cache_missing'),
                             (subprocess.TimeoutExpired('worker', 1), 'timeout'),
                             (RuntimeError('SPEECH_TRANSCRIPTION_FAILED'), 'recognition_error')]:
            with patch('render.check_quality91.recognize91', side_effect=error):
                with self.assertRaisesRegex(ValueError, 'FILM_91_ASR_UNVERIFIED.*' + cause):
                    speech_windows('fixture', 1, 'ffmpeg', 'en', transcript=plain)
        segments = transcript_segments([self.line], 0)
        with patch('render.check_quality91.recognize91', return_value=segments):
            self.assertEqual(len(speech_windows('fixture', 1, 'ffmpeg', 'en', transcript=plain, aligned=True)), 2)
            segments[0].words[0].word = 'wrong'
            with self.assertRaisesRegex(ValueError, 'dialogue_mismatch'):
                speech_windows('fixture', 1, 'ffmpeg', 'en', transcript=plain, aligned=True)

    def test_bad_word_evidence_never_falls_back_to_script(self):
        for edit, cause in [(dict(start=.01), 'timestamp_invalid'), (dict(end=.6), 'timestamp_invalid'),
                            (dict(probability=None), 'unverified confidence at word 1'), (dict(word='different'), 'dialogue_mismatch')]:
            line = dict(self.line, words=[dict(self.line['words'][0], **edit), self.line['words'][1]])
            with self.assertRaisesRegex(ValueError, cause):
                speech_windows('fixture', 1, 'ffmpeg', 'en', transcript=[line], aligned=True)

    def test_old_cached_timestamp_error_gets_one_new_local_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path, job = test_film_recovery.FilmRecoveryTests().fixture(root)
            failed = dict(error='FILM_91_ASR_UNVERIFIED: clip 1',asr_reason='timestamp_invalid')
            failure = subprocess.CompletedProcess([],2,json.dumps(failed))
            with patch('film_recovery.subprocess.run',return_value=failure) as proc:
                render_film(root,path,job)
                journal = root/'.job.json.film-state.json'
                state = json.loads(journal.read_bytes())
                state['result'].pop('timestamp_check_v2')
                journal.write_text(json.dumps(state),encoding='utf8')
                for _ in range(2):
                    code,result = render_film(root,path,job)
                    self.assertEqual(code,2)
                    self.assertFalse(result['allow_delivery'])
                self.assertEqual(proc.call_count,2)

    def test_only_transient_failures_get_one_automatic_attempt(self):
        for cause in ASR_ACTIONS:
            with self.subTest(cause=cause), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                path, job = test_film_recovery.FilmRecoveryTests().fixture(root)
                with patch.dict(os.environ, THINKNOVA_REVIEW_PREVIEW='1'):
                    fault = assemble.asr_stop('shot 1', job['clips'][0], root / 'source.mp4', cause, clip=1)
                failure = subprocess.CompletedProcess([], 2, json.dumps(dict(error=str(fault), **fault.details)))
                with patch('film_recovery.subprocess.run', return_value=failure) as run:
                    for _ in range(3):
                        code, result = render_film(root, path, job)
                        self.assertEqual(code, 2)
                        self.assertEqual(result['preview_kind'], 'source_clip')
                        self.assertFalse(result['allow_delivery'] or result['allow_publish'] or result['creates_task'])
                        self.assertIn('film --recheck', result['next_action'])
                    transient = cause in ('timeout', 'recognition_error')
                    self.assertEqual(run.call_count, 2 if transient else 1)
                    self.assertEqual(result['automatic_recheck_used'], transient)
                    from film_recovery import ASR_DETAIL
                    events = result['diagnostic_events']
                    original = next(e for e in events if e['code'] == 'FILM_91_ASR_UNVERIFIED')
                    detail = next(e for e in events if e['code'] == ASR_DETAIL[cause])
                    self.assertEqual(original['stage'], 'assembly')
                    self.assertEqual(detail['stage'], 'captions')
                    self.assertEqual(original['occurred_at'], detail['occurred_at'])
                    self.assertNotEqual(original['event_id'], detail['event_id'])
                    self.assertEqual(any(e['code'] == ASR_DETAIL[cause] and e['outcome'] == 'started'
                                         for e in events), transient)
                    self.assertNotIn('private dialogue', json.dumps(result['diagnostic_events']))
