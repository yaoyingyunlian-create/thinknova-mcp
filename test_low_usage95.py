import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import film_writing as writing
import test_writing92 as fixtures
from film_handoff import session_advice, STAGES
from test_film_materials93 import analysis


class LowUsage95(unittest.TestCase):
    def setUp(self):
        case = fixtures.Writing92Tests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.snapshot()
        self.case = case
        self.path = case.path
        (self.path.parent/'.thinknova-toolkit.json').write_text('{}', encoding='utf-8')
        case.save(dict(writing.read(self.path), material_analysis=analysis()))

    def cli(self, command, *args, code=0):
        root = Path(__file__).resolve().parent
        env = dict(os.environ, THINKNOVA_DISPATCHED_TOOLKIT=str(root), PYTHONIOENCODING='ascii')
        result = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(root/'toolkit.py'),
                                 command, str(self.path), *args], env=env, cwd=self.path.parent,
                                capture_output=True, timeout=20)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        raw = result.stdout.decode('utf-8').strip()
        value = json.loads(raw)
        self.assertEqual(raw, json.dumps(value, ensure_ascii=False, separators=(',', ':')))
        return value

    def test_single_step_and_legacy(self):
        writing.advance(self.path, 1)
        before = self.path.read_bytes()
        result = self.cli('film-step-context')
        self.assertEqual(result['step'], 2)
        self.assertIn('提卡', result['next'][0])
        self.assertNotIn('writing_candidates', str(result))
        self.assertEqual(before, self.path.read_bytes())
        job = dict(writing.read(self.path), writing_review_revision='95')
        self.case.save(job)
        self.assertEqual(writing.step_context(self.path, 4)['next'], writing.writing_rules(job)[3])
        self.case.save(dict(job, task_no='task_123456789abc'))
        before = self.path.read_bytes()
        self.assertNotIn('next', writing.step_context(self.path))
        self.assertEqual(writing.batch_check(self.path)['status'], 'resume_original')
        self.assertEqual(before, self.path.read_bytes())

    def test_collect_without_crossing_gap(self):
        with self.assertRaisesRegex(ValueError, 'STEP_REQUIRED'):
            writing.batch_check(self.path)
        writing.advance(self.path, 1)
        self.case.save(dict(writing.read(self.path), knowledge_cards=[], writing_candidates=[], writing_story={}))
        before = self.path.read_bytes()
        result = self.cli('film-writing', '--batch', code=2)
        self.assertEqual(result['issues'][0]['steps'], [2, 3, 4])
        self.assertEqual(len(result['issues'][0]['details']), 3)
        self.assertIn(5, result['issues'][-1]['steps'])
        self.assertEqual(before, self.path.read_bytes())

    def test_batch_preserves_step_checks_and_review_boundary(self):
        writing.advance(self.path, 1)
        state = writing.batch_check(self.path)
        self.assertEqual(state['step'], 4)
        job = writing.read(self.path)
        self.assertEqual(writing.completed(job), 3)
        story = dict(self.case.story, film_type='生活', style='写实', absurdity='light', body_service=False,
                     dialogue=['修鞋'])
        clips = self.case.clips
        for clip in clips:
            clip['location'] = '店内柜台'
        shots = clips[-1]['storyboard']
        for i, shot in enumerate(shots):
            shot.update(start_seconds=i*3, end_seconds=(i+1)*3)
        shots.append(dict(shots[-1], start_seconds=12, end_seconds=15, dialogue_indexes=[]))
        self.case.save(dict(job, writing_story=story, segments=clips,
                            reversals=[dict(shot=i, result=str(i)) for i in (2,4,6,8)]))
        result = self.cli('film-writing', '--batch')
        self.assertEqual(result['completed'], 5)
        self.assertEqual(writing.completed(writing.read(self.path)), 5)
        self.assertEqual(writing.step_context(self.path)['step'], 6)
        before = self.path.read_bytes()
        writing.batch_check(self.path)
        self.assertEqual(before, self.path.read_bytes())

    def test_self_selected_without_library_or_rewrite(self):
        writing.advance(self.path, 1)
        job = writing.read(self.path)
        for key in ('writing_candidates', 'topic_hook_check', 'film_idea', 'reversals'):
            job.pop(key, None)
        job.update(selected_card_id='obsolete-card0', writing_choice=dict(topic='补鞋'),
                   writing_story=dict(synopsis='安静记录修鞋过程'))
        self.case.save(job)
        self.assertIn(writing.advance(self.path, 2)['selected_card_id'], [c['id'] for c in job['knowledge_cards']])
        self.assertEqual(writing.advance(self.path, 3)['choice'], job['writing_choice'])
        self.assertEqual(writing.advance(self.path, 4)['writing_summary']['escalations'], [])
        saved = writing.read(self.path)
        self.assertNotIn('writing_revision_requested', saved)
        self.assertNotIn('film_idea', saved)
        self.assertEqual(writing.advance(self.path, 4)['completed'], 4)

    def test_step_four_uses_actual_language(self):
        from store_film import dialogue_seconds92
        for lang, text in [('vi-VN', 'Xin chào'), ('ja', '東京駅'), ('en-US', 'Try this.')]:
            job = dict(speech_language=lang, writing_story=dict(dialogue=[text]))
            lines = [dict(text=text)]
            with patch('store_film.dialogue_seconds92', wraps=dialogue_seconds92) as estimate:
                result = writing.timing_advice(job, 4)
                estimate.assert_called_once_with(lines, lang, review96=True)
            self.assertEqual(result['dialogue_seconds'], round(dialogue_seconds92(lines, lang, review96=True), 2))

    def test_three_optional_sessions(self):
        binding = dict(project_key='tea', run_id='a'*32, rules_version=4)
        openings = set()
        for stage in STAGES:
            session = session_advice(self.path, binding, stage)
            self.assertTrue(session['same_session_allowed'] and session['suggest_new_session'])
            self.assertEqual(session['resume_args'][:2], ['film-resume', str(self.path)])
            self.assertIn(binding['run_id'], session['resume_args'])
            openings.add(session['opening'])
        self.assertEqual(len(openings), 3)
