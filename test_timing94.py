import copy
import unittest

import film_writing as writing
import test_writing92 as fixtures
from test_film_materials93 import analysis


class Timing94Tests(unittest.TestCase):
    def test_openings(self):
        keywords = writing.read(writing.RULES / 'writing-openings.json')['pain_matches']
        for text in ('chocolate', 'plate', 'lately', 'brush', 'brace', 'latest', 'late2'):
            self.assertEqual(writing.matching_openings(text, keywords), [], text)
        for text in ('running LATE!', 'late-night', '已经ＬＡＴＥ了', '趕時間', '快迟到了'):
            self.assertIn('限时救急', writing.matching_openings(text, keywords), text)
        for text in ('a misunderstanding', 'misunderstood', '拿错了'):
            self.assertIn('生活误会', writing.matching_openings(text, keywords), text)

    def test_spoken_pauses_silence_and_boundaries(self):
        # 180 units / 4.5 plus four pauses, including the first.
        for silent, seconds, warning in ((6, 37.6, True), (6.5, 38, False), (9, 40, False),
                                         (11.5, 42, False), (12, 42.4, True)):
            story = dict(dialogue=['Ａ１，' * 22 + 'a!', '鞋' * 45,
                                   dict(text='b' * 45), dict(text='c' * 45)], silent_seconds=silent)
            result = writing.timing_advice(dict(writing_story=story), 4)
            self.assertEqual(result['dialogue_seconds'], 41)
            self.assertEqual(result['estimated_seconds_at_1_25x'], seconds)
            self.assertIs(result['duration_target_warning'], warning)
            self.assertEqual(result['long_dialogue_lines'], [2])

    def test_no_dialogue_is_not_zero_and_no_summary_mutation(self):
        job = dict(film_form='genre', writing_policy_revision='92', writing_checks_revision='93',
                   writing_review_revision='96', writing_summary={'warnings': []}, writing_story={},
                   writing_choice={}, opening_type='悬疑', story_structure='甲', selected_card_id='c')
        before = copy.deepcopy(job)
        result = writing.guidance(job, 4, writing.writing_rules(job))
        self.assertIn('timing_hint', result)
        self.assertNotIn('estimated_seconds_at_1_25x', result)
        self.assertEqual(job, before)
        job.update(writing_review_revision='95', writing_story=dict(dialogue=['鞋' * 20]))
        self.assertNotIn('estimated_seconds_at_1_25x', writing.guidance(job, 4, writing.writing_rules(job)))

    def test_step_four_and_five(self):
        case = fixtures.Writing92Tests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.snapshot()
        job = writing.read(case.path)
        job['material_analysis'] = analysis()
        for candidate in job['writing_candidates']:
            candidate['pain'] = 'chocolate'
        case.save(job)
        for step in (1, 2, 3):
            state = writing.advance(case.path, step)
        self.assertNotEqual(state['opening_type'], '限时救急')
        story = dict(case.story, film_type='生活', style='写实', absurdity='light', body_service=False,
                     dialogue=['鞋' * 19, '鞋' * 20])
        case.save(dict(writing.read(case.path), writing_story=story))
        state = writing.advance(case.path, 4)
        self.assertEqual(state['long_dialogue_lines'], [2])
        self.assertTrue(state['silent_seconds_assumed'])
        self.assertEqual(state['silent_seconds'], 5)
        self.assertNotIn('timing_basis', state['writing_summary'])
        job = writing.read(case.path)
        digest = job['writing_steps'][3]
        clips = case.clips
        for clip in clips:
            clip['location'] = '店内柜台'
        shots = clips[-1]['storyboard']
        for i, shot in enumerate(shots):
            shot.update(start_seconds=i*3, end_seconds=(i+1)*3)
        shots.append(dict(shots[-1], start_seconds=12, end_seconds=15, dialogue_indexes=[]))
        case.save(dict(job, segments=clips, reversals=[dict(shot=i, result=str(i)) for i in (2,4,6,8)]))
        state = writing.advance(case.path, 5)
        self.assertEqual(state['timing_basis'], 'storyboard')
        self.assertEqual(state['silent_seconds'], 3)
        self.assertEqual(state['estimated_seconds_at_1_25x'], 36)
        self.assertTrue(state['duration_target_warning'])
        self.assertEqual(writing.read(case.path)['writing_steps'][3], digest)
