"""Local worker fixtures only; no model download or vendor calls."""
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

from render.check_quality91 import speech_windows


def speech(start=.1, end=.2, text='hello', probability=.95):
    word = SimpleNamespace(word=text, start=start, end=end, probability=probability)
    return [SimpleNamespace(text=text, words=[word], no_speech_prob=.01)]


@patch('render.check_quality91.recognize91')
class TimestampRecovery(unittest.TestCase):
    args = ('shot.mp4', 1, 'ffmpeg', 'en')
    lines = [dict(start=1.1, end=1.2, text='hello')]

    def test_decimal_source_edges(self, worker):
        worker.return_value = speech()
        self.assertEqual(speech_windows(*self.args, transcript=self.lines, offset=1), [(.1, .2)])
        worker.assert_called_once_with('shot.mp4', 'en', 'ffmpeg')

    def test_same_audio_one_retry(self, worker):
        worker.side_effect = [speech(end=.1), speech()]
        warnings = []
        self.assertEqual(speech_windows(*self.args, warnings=warnings, clip=3), [(.1, .2)])
        self.assertEqual(worker.call_args_list, [call('shot.mp4', 'en', 'ffmpeg'),
                                                call('shot.mp4', 'en', 'ffmpeg', vad=False)])
        self.assertEqual(warnings[0]['code'], 'FILM_91_ASR_TIMESTAMP_REEXTRACTED')

    def test_retry_rechecks_evidence(self, worker):
        for retry, reason in [(speech(end=.200001), 'timestamp_invalid'),
                              (speech(end=.1), 'timestamp_invalid'),
                              (speech(probability=.2), 'confidence_invalid'),
                              (speech(text='different'), 'dialogue_mismatch')]:
            with self.subTest(reason=reason):
                worker.reset_mock()
                worker.side_effect = [speech(end=.1), retry]
                with self.assertRaisesRegex(ValueError, reason):
                    speech_windows(*self.args, transcript=self.lines, offset=1)
                self.assertEqual(worker.call_count, 2)

    def test_unbound_retry_cannot_change_words(self, worker):
        worker.side_effect = [speech(end=.1), speech(text='different')]
        with self.assertRaisesRegex(ValueError, 'dialogue_mismatch'):
            speech_windows(*self.args, aligned=True)

    def test_no_retry_for_reviewed_words_or_confidence(self, worker):
        line = dict(self.lines[0], no_speech_prob=.01,
                    words=[dict(word='hello', start=1.1, end=1.21, probability=.99)])
        with self.assertRaisesRegex(ValueError, 'timestamp_invalid'):
            speech_windows(*self.args, transcript=[line], offset=1)
        worker.assert_not_called()
        worker.return_value = speech(probability=.1)
        with self.assertRaisesRegex(ValueError, 'confidence_invalid'):
            speech_windows(*self.args)
        self.assertEqual(worker.call_count, 1)
