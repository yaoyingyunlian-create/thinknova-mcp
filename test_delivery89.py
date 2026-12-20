import contextlib
import io
import json
import tempfile
import unittest
from types import SimpleNamespace
import source_review93
from pathlib import Path
from unittest.mock import patch

import automation
import frame_sync
import toolkit


class Delivery89(unittest.TestCase):
    def test_transcript_is_observation_not_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / 'clip.mp4'
            source.write_bytes(b'fixture')
            job = dict(clips=[dict(file=source.name)])
            report = dict(clips=[dict(segment=1, start=2, end=4, frames=[dict(at=2.5, name='f')],
                                      source_sha256=source_review93.sha256(source))])
            args = (job, report, base, base)
            with patch('render.speech_review.recognize', side_effect=ImportError()) as engine:
                self.assertEqual(source_review93.transcript_drafts(*args)[0]['asr_reason'], 'component_missing')
                self.assertEqual(engine.call_count, 1)
            word = SimpleNamespace(word='tea', start=.2, end=.6, probability=.85)
            segment = SimpleNamespace(start=.1, end=.7, text='tea', no_speech_prob=.01, words=[word])
            with patch('render.speech_review.recognize', side_effect=[
                    RuntimeError('SPEECH_WORKER_TIMEOUT'), ([segment], None)]) as engine:
                draft = source_review93.transcript_drafts(*args)[0]
                self.assertEqual(engine.call_count, 2)
            self.assertEqual(draft['mouth_checks'], [dict(status='pending', evidence='', frames=['f'])])
            line = json.loads((base / draft['transcript_file']).read_text(encoding='utf-8'))['lines'][0]
            self.assertEqual((line['speaker'], line['text'], line['words'][0]['start']), ('', 'tea', 2.2))
            self.assertEqual(line['words'][0]['probability'], .85)

    def test_blind_context(self):
        shot = dict(action='打开饭盒', framing='近景', dialogue_indexes=[1], notes='PRIVATE')
        line = dict(speaker='学生', text='我点的是鸡饭。', notes='PRIVATE')
        segment = dict(storyboard=[shot, dict(shot, dialogue_indexes=[])], dialogue=[line])
        with tempfile.TemporaryDirectory() as folder:
            job = Path(folder) / '稿.json'
            for index, code in [(1, 0), (2, 2), (True, 2)]:
                shot['dialogue_indexes'] = [index]
                job.write_text(json.dumps(dict(segments=[segment], project_key='PRIVATE',
                                               quality91_review={'secret': 'PRIVATE'})), encoding='utf-8')
                out = io.StringIO()
                with patch('sys.argv', ['toolkit.py', 'film-audience-context', str(job)]), contextlib.redirect_stdout(out):
                    self.assertEqual(toolkit.main(), code)
                self.assertNotIn('PRIVATE', out.getvalue())
                if not code:
                    frames = json.loads(out.getvalue())['shots']
                    self.assertEqual(frames[0]['dialogue'][0]['text'], line['text'])
                    self.assertEqual(frames[1]['dialogue'], [])

    def test_frame_rate_options(self):
        for options, expected in [(b'-fps_mode ... -vsync ', '-fps_mode'), (b'-fps_mode', '-fps_mode'),
                                  (b'-vsync ...', '-vsync'), (b'', '-fps_mode')]:
            with patch('frame_sync.subprocess.run') as command:
                command.return_value.stdout = options
                self.assertEqual(frame_sync.passthrough('fixture' + str(options))[0], expected)

    def test_quote_contract(self):
        req = dict(writing_policy_revision='92', writing_policy_digest='a'*64, film_form='genre',
                   script_rules_revision='81', quality_policy_revision='91', film_segment_count=6,
                   writing_review_revision='96', duration_seconds=9, writing_draft_sha256='b'*64)
        quote = dict(req, estimated_credits=45, creates_task=False, quote_only=True,
                     reserves_credits=False, specification={'duration_seconds': 9})
        self.assertEqual(automation.verify_generation_quote('animate_image', req, quote), 45)
        for key, value in [('film_segment_count', 4), ('writing_review_revision', None)]:
            with self.assertRaises(RuntimeError):
                automation.verify_generation_quote('animate_image', req, dict(quote, **{key:value}))
