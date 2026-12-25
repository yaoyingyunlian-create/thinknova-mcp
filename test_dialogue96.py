import unittest

from film_writing import timing_advice
from store_film import dialogue_seconds92
from store_storyboard import validate_segment


class Dialogue96Tests(unittest.TestCase):
    def test_step_four_and_storyboard(self):
        sample = ["Mum, you're here already?",
                  "Somerset MRT's so near! But how come I came out right at your door?",
                  "That's our own private lift, Mum."]
        for texts, seconds in ((sample, 7.52), (sample * 2, 15.04)):
            story = dict(dialogue=texts, silent_seconds=0)
            advice = timing_advice(dict(speech_language='en', writing_story=story), 4)
            self.assertEqual(advice['dialogue_seconds'], seconds)
            lines = [dict(speaker='AB'[i % 2], text=t) for i, t in enumerate(texts)]
            shot = dict(start_seconds=0, end_seconds=8, action='Enter', framing='Wide', sound='Bell',
                        dialogue_indexes=list(range(1, len(lines) + 1)))
            clip = dict(writing_policy_revision='92', writing_review_revision='96', planned_seconds=8,
                        dialogue=lines, storyboard=[shot])
            if seconds < 8:
                validate_segment(clip, 1, 'en', duration=8)
                shot['end_seconds'] = 7.5
                clip['storyboard'].append(dict(shot, start_seconds=7.5, end_seconds=8, dialogue_indexes=[]))
                with self.assertRaisesRegex(ValueError, 'line 3'):
                    validate_segment(clip, 1, 'en', duration=8)
            else:
                with self.assertRaisesRegex(ValueError, 'line 4'):
                    validate_segment(clip, 1, 'en', duration=8)

    def test_first_overflow_uses_whole_passage(self):
        from store_film import check_dialogue_capacity
        clip = dict(writing_policy_revision='92', writing_review_revision='96', duration_seconds=6,
                    dialogue=[dict(text='１'*26), dict(text='好')])
        with self.assertRaisesRegex(ValueError, 'line 1,'):
            check_dialogue_capacity(clip, 1)

    def test_mixed_nfkc_and_quote_without_language(self):
        for lang, text, spoken in [
                ('en', 'Ａ１２', 3/5), ('vi', 'Xin chào', 2/5),
                ('zh', '妈妈，Ｍｕｍ！', 2/4.5 + 1/3.5), ('en', 'You’re here!', 2/3.5),
                ('ms', 'Selamat datang!', 2/3.5), ('vi', 'Đây là cửa hàng!', 4/5),
                ('es', '¡Qué rápido llegaste!', 3/3.5), ('ja', 'お店です', 4/6),
                ('ko', '어서 오세요', 5/5), ('th', 'สวัสดี', 4/8)]:
            for label in (lang, None):
                lines = [dict(text=text)]
                self.assertAlmostEqual(dialogue_seconds92(lines, label, review96=True), spoken + .25, msg=lang)
                lines[0]['text'] = (text + ' ') * 30
                self.assertGreater(dialogue_seconds92(lines, label, review96=True), 8, msg=lang)
