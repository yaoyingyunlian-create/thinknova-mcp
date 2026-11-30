from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from render.native_dialogue import inspect, script_lines


def transcript(*words):
    return [SimpleNamespace(words=[SimpleNamespace(word=text, start=start, end=end)
                                   for text, start, end in words])], None


class NativeClipDialogueTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / 'original.mp4'
        self.source.write_bytes(b'source fixture')
        self.cache = self.source.parent / '.native-dialogue'
        self.lines = ['Meet our team.', 'Try a free fitting.', 'Book today!']
        self.asr = self.enterContext(patch('speech_recovery.recognize'))
        self.silence = self.enterContext(patch('render.native_dialogue.acoustic_silence', return_value=False))

    def check(self, *, audio=True, resume=False, start=0, task='task_0123456789ab'):
        return inspect(self.source, self.lines, 'en', 'ffmpeg', 8, audio, self.cache, task, start, resume=resume)

    def test_script_and_source_identity_are_reused(self):
        self.assertEqual(script_lines({'dialogue': [{'text': 'Book today!'}], 'subs': ['else']}), ['Book today!'])
        self.asr.return_value = transcript(('Meet our team', 0.1, 1.2), ('Try a free fitting', 2, 3.5), ('Book today', 5, 6))
        first = self.check()
        self.assertEqual(first['status'], 'aligned')
        self.assertEqual(first, self.check(start=0.0, resume=True))
        self.asr.assert_called_once()
        self.check(task='task_aaaaaaaaaaaa')
        self.source.write_bytes(b'changed fixture')
        third = self.check()
        self.assertNotEqual(first['source_sha256'], third['source_sha256'])
        self.assertEqual(self.asr.call_count, 3)

    def test_recovery_only_recognizes_missing_window_and_keeps_other_cues(self):
        self.asr.side_effect = [
            transcript(('Meet our team', 0.1, 1.2), ('Book today', 5, 6)),
            RuntimeError('SPEECH_WORKER_CRASHED: local runtime'),
            transcript(('Try a free fitting', 0.8, 2.3)),
        ]
        first = self.check()
        self.assertEqual(first['status'], 'transcription_unavailable')
        self.assertEqual(first['missing_lines'], [2])
        self.assertEqual(first, self.check())
        repaired = self.check(resume=True)
        self.assertEqual(repaired['status'], 'aligned')
        self.assertEqual(repaired['cues']['0'], first['cues']['0'])
        self.assertEqual(repaired['cues']['2'], first['cues']['2'])
        for call in self.asr.call_args_list[1:]:
            self.assertEqual(call.kwargs['audio_window'], [1.2, 3.8])
        self.assertEqual(repaired['cues']['1'], [2, 3.5])

    def test_consistent_unrelated_greeting_is_a_mismatch(self):
        self.asr.return_value = transcript(('Howdy folks', 0.4, 1.2))
        report = self.check()
        self.assertEqual(report['status'], 'dialogue_mismatch')
        self.assertEqual(report['evidence'], 'two_consistent_wrong_transcripts')

    def test_disagreeing_transcripts_are_not_a_generation_defect(self):
        self.asr.side_effect = [transcript(('Howdy folks', 0.4, 1.2)), transcript(('ZZZZ', 0.4, 1.2))]
        report = self.check()
        self.assertEqual(report['status'], 'timing_pending')
        self.assertEqual(report, self.check(resume=True))
        self.assertEqual(self.asr.call_count, 2)

    def test_skipped_line_requires_a_silent_gap(self):
        first = transcript(('Meet our team', 0.1, 1.2), ('Book today', 5, 6))
        self.asr.side_effect = [first, transcript(), first, transcript()]
        self.silence.side_effect = [False, False, False, True]
        self.assertEqual(self.check()['status'], 'timing_pending')
        report = self.check(task='task_aaaaaaaaaaaa')
        self.assertEqual(report['evidence'], 'silent_gap_between_aligned_lines')
        self.assertEqual(report['missing_lines'], [2])

    def test_missing_track_and_objective_silence_skip_asr(self):
        self.assertEqual(self.check(audio=False)['status'], 'missing_audio')
        self.silence.return_value = True
        self.assertEqual(self.check(task='task_aaaaaaaaaaaa')['status'], 'silent_audio')
        self.asr.assert_not_called()

    def test_short_drama_reports_source_order_and_protects_late_dialogue(self):
        from render.shot_dialogue import inspect_source, protect_cut

        lines = [{'speaker': '游客', 'text': '我的无人机卡那儿了', 'start_seconds': 0, 'end_seconds': 3},
                 {'speaker': '钟照雪', 'text': '人先上来东西我替你取', 'start_seconds': 5, 'end_seconds': 8}]
        self.asr.return_value = transcript(('人先上来东西我替你取', 0.2, 2.5), ('我的无人机卡那了', 8, 9.7))
        source_report = inspect_source(self.source, lines, 'zh', 'ffmpeg', 10, True, self.cache, 'task_fixture')
        self.assertEqual(source_report['actual_order'], [2, 1])
        self.assertTrue(source_report['out_of_order'])
        self.assertEqual(source_report['lines'][0]['source_start'], 8)
        self.assertIn('outside_target_window', source_report['lines'][0]['issues'])
        cut = {'start': 0, 'dur': 8}
        protect_cut(cut, 10, source_report)
        self.assertEqual(source_report['cut_dialogue_lines'], [1])
        self.assertGreater(cut['dur'], 9.7)
        inspect_source(self.source, lines, 'zh', 'ffmpeg', 10, True, self.cache, 'task_fixture')
        self.asr.assert_called_once()

    def test_short_drama_repeated_line_and_asr_failure_keep_original_cut(self):
        from render.shot_dialogue import inspect_source, protect_cut

        lines = [{'speaker': '游客', 'text': '抓紧别松手'}]
        self.asr.return_value = transcript(('抓紧别松手', 1, 2), ('抓紧别松手', 7, 9))
        repeated = inspect_source(self.source, lines, 'zh', 'ffmpeg', 10, True, self.cache, 'task_repeat')
        self.assertEqual(repeated['lines'][0]['status'], 'uncertain')
        self.asr.side_effect = RuntimeError('ASR unavailable')
        failed = inspect_source(self.source, lines, 'zh', 'ffmpeg', 10, True, self.cache, 'task_unavailable')
        cut = {'start': 0.8, 'dur': 3}
        protect_cut(cut, 10, failed)
        self.assertEqual(cut, {'start': 0.8, 'dur': 3})
        self.assertEqual(failed['status'], 'transcription_unavailable')

    def test_store_source_timing_keeps_inverted_original_order(self):
        from render.shot_dialogue import inspect_source, protect_cut, store_native_timing

        lines = [{'speaker': 'buyer', 'text': self.lines[0]},
                 {'speaker': 'staff', 'text': self.lines[1]}]
        self.asr.return_value = transcript(('Try a free fitting', 0.5, 1.4), ('Meet our team', 8, 9.5))
        report = inspect_source(self.source, lines, 'en', 'ffmpeg', 10, True, self.cache, 'task_store')
        clip = {'start': 0.2, 'dur': 6}
        protect_cut(clip, 10, report, require_complete=True)
        self.assertEqual(report['cut_dialogue_lines'], [1])
        self.assertEqual(report['actual_order'], [2, 1])
        checked = store_native_timing(report)
        self.assertEqual(checked['status'], 'aligned')
        self.assertLess(checked['cues']['1'][0], checked['cues']['0'][0])
        self.assertGreater(clip['dur'], 9)
        self.assertEqual(report['lines'][0]['source_start'], 8)
        self.asr.assert_called_once()

    def test_store_source_recheck_uses_only_the_missing_interval(self):
        from render.shot_dialogue import inspect_source, protect_cut, store_native_timing

        lines = [{'speaker': 'staff', 'text': text} for text in self.lines]
        self.asr.side_effect = [
            transcript(('Meet our team', 0.5, 1.4), ('Book today', 8, 9)),
            transcript(('Try a free fitting', 0.5, 1.5)),
        ]
        args = (self.source, lines, 'en', 'ffmpeg', 10, True, self.cache, 'task_recovery')
        report = inspect_source(*args)
        clip = {'start': 0.2, 'dur': 6}
        protect_cut(clip, 10, report, require_complete=True)
        self.assertEqual(clip, {'start': 0.2, 'dur': 6})
        self.assertEqual(store_native_timing(report)['missing_lines'], [2, 3])
        recovered = inspect_source(*args, resume=True)
        self.assertEqual(self.asr.call_args.kwargs['audio_window'], [1.4, 6.6])
        self.assertEqual(recovered['actual_order'], [1, 2, 3])
        self.assertEqual(recovered['lines'][0], report['lines'][0])
        self.assertEqual(recovered, inspect_source(*args, resume=True))
        self.assertEqual(self.asr.call_count, 2)

    def test_thermal_gate_only_holds_a_confirmed_finding_for_the_same_file(self):
        from quality_policy import thermal_review_decision, thermal_review_failure

        digest = 'a' * 64
        report = {'scope': 'thermal', 'status': 'fail', 'delivery_disposition': 'hold_segment',
                  'task_id': 'task_one', 'source_sha256': digest,
                  'checks': {'skin_burn_like': {'status': 'fail', 'start_ms': 900, 'end_ms': 1700},
                             'unauthorized_logo_or_text': {'status': 'uncertain'}}}
        clip = {'task_id': 'task_one', 'shot_review': report}
        decision = thermal_review_decision(clip, digest)
        self.assertEqual(decision['status'], 'hold_segment')
        self.assertIn('clip 2: skin_burn_like (0.9–1.7s)', thermal_review_failure(2, decision))
        self.assertEqual(thermal_review_decision(clip, 'b' * 64)['status'], 'needs_recheck')
        drift = {'same_scene_drift': {'status': 'fail', 'start_ms': 900, 'end_ms': 1700}}
        clip['shot_review'] = {**report, 'checks': drift}
        self.assertEqual(thermal_review_decision(clip, digest)['status'], 'needs_recheck')
        clip['shot_review'].update(same_scene_reference_asset_id='asset_landmark',
                                   reference_digests={'asset_landmark': 'b' * 64})
        self.assertEqual(thermal_review_decision(clip, digest)['status'], 'hold_segment')
        clip['shot_review'] = {'scope': 'thermal', 'status': 'needs_review', 'code': 'FILM_REVIEW_ENGINE_NOT_CONFIGURED'}
        self.assertEqual(thermal_review_decision(clip, digest),
                         {'status': 'needs_recheck', 'reason': 'FILM_REVIEW_ENGINE_NOT_CONFIGURED'})


if __name__ == '__main__':
    unittest.main()
