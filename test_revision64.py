from copy import deepcopy
from difflib import SequenceMatcher
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Row
from unittest.mock import patch

from automation import preflight_store_script
from render import assemble
from store_film import missing_product_facts, repeated_dialogue_lines


class Revision64Tests(unittest.TestCase):
    def test_only_confirmed_distinct_benefits_count(self):
        shop = {'featured_service': '暖机', 'viewer_action': '私信暖机',
                'confirmed_facts': {'methods_and_reasons': ['暖机', '一键排水', '一键排水。'],
                                    'visible_details': ['面板显示余量'],
                                    'customer_situations': ['早班来不及']}}
        self.assertEqual(missing_product_facts(shop), [])
        shop['confirmed_facts']['methods_and_reasons'] = ['暖机']
        shop['confirmed_facts']['visible_details'] = []
        self.assertEqual(missing_product_facts(shop), ['shop_profile.confirmed_facts'])
        shop['confirmed_facts']['visible_details'].append('可拆洗滤网')
        shop.pop('viewer_action')
        shop['viewer_action_spec'] = {'mode': 'message', 'channel': 'dm', 'keyword': '暖机'}
        self.assertEqual(missing_product_facts(shop), [])

    def test_repetition_and_inflight_compatibility(self):
        self.assertEqual(repeated_dialogue_lines(['先看滤网。', '滤网可以拆洗。', '拆洗用温水。']), [2, 3])
        self.assertEqual(repeated_dialogue_lines(['Open the cover.', 'Cover has a clip.', 'Clip locks here.']), [2, 3])
        with tempfile.TemporaryDirectory() as folder:
            preflight_store_script({'quote_id': 'saved-legacy-quote', 'script_rules_revision': '64'}, {}, Path(folder), {'task_0': 'existing'})
            with patch('automation.shutil.which') as codex:
                with self.assertRaisesRegex(RuntimeError, 'DAY_PLAN_PRODUCT_FACTS_REQUIRED'):
                    preflight_store_script({'quote_id': 'saved-legacy-quote', 'script_rules_revision': '64'}, {'effective_rules': {}}, Path(folder), {})
                codex.assert_not_called()

    def test_capacity_repair_is_attempted_once_before_blind_review(self):
        import json
        original = ['这台机器开盖之后滤网可以整块拆下来再用温水慢慢冲洗。'] * 4
        revised = ['早班赶时间。', '暖机滤网可拆。', '拆下冲洗。', '要试就私信暖机。']
        plan = {'quote_id': 'saved-legacy-quote', 'script_rules_revision': '64', 'segments': [
            {'duration_seconds': 6, 'dialogue': [{'speaker': 'staff', 'text': line} for line in original]}]}
        shop = {'featured_service': '暖机', 'viewer_action': '私信暖机',
                'confirmed_facts': {'visible_details': ['滤网可拆']}}
        with tempfile.TemporaryDirectory() as folder, patch('store_editorial.validate_dialogue_v3'), \
             patch('render.assemble.store_script_caption'), patch('automation.inspect_store_dialogue', return_value=[]) as review, \
             patch('automation.codex_dialogue_json', return_value={'lines': revised}) as rewrite:
            directory = Path(folder)
            preflight_store_script(plan, {'effective_rules': {'shop_profile': shop}}, directory, {})
            rewrite.assert_called_once()
            self.assertEqual(review.call_args.args[0], revised)
            self.assertEqual(plan['segments'][0]['subs'], revised)
            self.assertEqual(json.loads((directory / 'script-preflight.json').read_text())['status'], 'ready')

    def test_script_only_preflight_reports_capacity_without_media_or_charging(self):
        import json
        from contextlib import redirect_stdout
        from io import StringIO
        from toolkit import main

        with tempfile.TemporaryDirectory() as folder:
            job = Path(folder) / 'job.json'
            job.write_text(json.dumps({'quote_id': 'saved-legacy-quote', 'script_rules_revision': '64', 'segments': [{'duration_seconds': 6,
                'dialogue': [{'speaker': 'staff', 'text': '台词很长' * 15}] * 4}]}), encoding='utf-8')
            output = StringIO()
            with patch('sys.argv', ['toolkit.py', 'film-preflight', str(job), '--script-only']), \
                 patch('render.preflight.film_preflight') as media, redirect_stdout(output):
                self.assertEqual(main(), 2)
            result = json.loads(output.getvalue())
            self.assertEqual(result['error'], 'FILM_DIALOGUE_CAPACITY')
            self.assertEqual(result['capacity'][0]['direction'], 'shorten')
            self.assertEqual(result['capacity'][0]['segment'], 1)
            self.assertEqual(result['blind_review'], 'not_checked')
            media.assert_not_called()
            repeated = StringIO()
            with patch('sys.argv', ['toolkit.py', 'film-preflight', str(job), '--script-only']), redirect_stdout(repeated):
                self.assertEqual(main(), 2)
            self.assertEqual(json.loads(repeated.getvalue())['diagnostic_events'], result['diagnostic_events'])

    def test_absent_reviewer_does_not_loop_after_legacy_preflight(self):
        plan = {'quote_id': 'saved-legacy-quote', 'script_rules_revision': '64',
                'segments': [{'dialogue': [{'text': '暖机能做什么？'}]}]}
        with tempfile.TemporaryDirectory() as folder, patch('store_editorial.validate_dialogue_v3'), \
             patch('automation.shutil.which', return_value=None) as reviewer:
            for _ in range(2):
                shop = {'featured_service': '暖机', 'viewer_action': '私信暖机',
                        'confirmed_facts': {'visible_details': ['一键排水', '显示余量', '可拆洗']}}
                preflight_store_script(plan, {'effective_rules': {'shop_profile': shop}}, Path(folder), {})
            self.assertEqual(plan['blind_dialogue_review']['status'], 'unavailable')
            self.assertEqual(reviewer.call_count, 1)

    def test_review_timeout_is_advisory_for_revision64(self):
        import subprocess
        shop = {'featured_service': '暖机', 'viewer_action': '私信暖机',
                'confirmed_facts': {'visible_details': ['一键排水', '显示余量', '可拆洗']}}
        plan = {'quote_id': 'saved-legacy-quote', 'script_rules_revision': '64', 'segments': [{'dialogue': [{'text': '暖机能做什么？'}]}]}
        with tempfile.TemporaryDirectory() as folder, patch('store_editorial.validate_dialogue_v3'), \
             patch('automation.shutil.which', return_value='codex'), \
             patch('automation.subprocess.run', side_effect=subprocess.TimeoutExpired('codex', 120)):
            preflight_store_script(plan, {'effective_rules': {'shop_profile': shop}}, Path(folder), {})
            self.assertEqual(plan['blind_dialogue_review']['status'], 'unavailable')
            self.assertTrue(plan['blind_dialogue_review']['advisory_only'])

    def test_revision64_preserves_valid_original_when_editorial_rewrite_fails(self):
        lines = ['我是店员。', '这台机器好洗吗？', '滤网可以拆洗。', '要试用就私信。']
        plan = {'quote_id': 'saved-legacy-quote', 'script_rules_revision': '64', 'segments': [
            {'dialogue': [{'text': line} for line in lines], 'subs': lines[:]}]}
        shop = {'featured_service': '暖机', 'viewer_action': '私信暖机',
                'confirmed_facts': {'visible_details': ['滤网可拆']}}
        with tempfile.TemporaryDirectory() as folder, patch('store_editorial.validate_dialogue_v3'), \
             patch('automation.inspect_store_dialogue', return_value=[{'line': 2, 'reason': 'unclear'}]), \
             patch('automation.codex_dialogue_json', return_value={'lines': []}) as rewrite:
            preflight_store_script(plan, {'effective_rules': {'shop_profile': shop}}, Path(folder), {})
            self.assertEqual(plan['segments'][0]['subs'], lines)
            self.assertEqual(plan['blind_dialogue_review']['status'], 'advisory')
            rewrite.assert_called_once()

    def test_repair_edits_only_marked_line_and_is_replayed_on_resume(self):
        lines = ['我是店员。', '这台机器好洗吗？', '滤网可以拆洗。', '要试用就私信。']
        original = {'quote_id': 'saved-legacy-quote', 'script_rules_revision': '64', 'segments': [
            {'dialogue': [{'text': line} for line in lines], 'subs': lines[:]}]}
        shop = {'featured_service': '暖机', 'viewer_action': '私信暖机',
                'confirmed_facts': {'visible_details': ['一键排水', '显示余量', '可拆洗']}}
        amended = ['我是店员，给你看暖机。', *lines[1:]]
        plan = deepcopy(original)
        with tempfile.TemporaryDirectory() as folder, patch('store_editorial.validate_dialogue_v3'), \
             patch('automation.inspect_store_dialogue', side_effect=[[{'line': 1, 'reason': 'MISSING_PRODUCT'}], []]) as review, \
             patch('automation.codex_dialogue_json', return_value={'lines': amended}) as rewrite:
            directory = Path(folder)
            preflight_store_script(plan, {'effective_rules': {'shop_profile': shop}}, directory, {})
            restored = deepcopy(original)
            preflight_store_script(restored, {}, directory, {'task_0': 'existing'})
            self.assertEqual(plan, restored)
            self.assertEqual(plan['segments'][0]['subs'], amended)
            self.assertEqual(review.call_count, 2)
            rewrite.assert_called_once()

    def test_script_punctuation_and_one_timed_cue_per_line(self):
        lines = ['五台，都能用？', '地址在滨海路十二号靠北门。']
        spoken = [Row(words=[Row(word='舞台都能用', start=1, end=2), Row(word='地址在滨海路十二号靠北门', start=3, end=5)])]
        with patch('speech_review.caption_match', side_effect=lambda a, b: SequenceMatcher(None, a, b)):
            cues = assemble.align_captions(lines, spoken, 0)
        self.assertEqual([cue['text'] for cue in cues], lines)
        self.assertLess(cues[0]['end'], cues[1]['start'])
        with tempfile.TemporaryDirectory() as folder:
            ass = Path(folder) / 'captions.ass'
            assemble.write_ass(ass, {'script_rules_revision': '64', 'film_profile': 'store_v2'}, cues, None, 'Microsoft YaHei')
            rendered = ass.read_text(encoding='utf-8')
            self.assertIn(f'Sub,{assemble.store_caption_font()},57,', rendered)
            self.assertIn(',1,4,1,2,42,42,271,', rendered)
            self.assertEqual(rendered.count('Dialogue: 0,'), 2)
            self.assertNotIn(r'\N', rendered)
            self.assertNotIn(r'\fscx', rendered)
            for cue in cues:
                row = next(line for line in rendered.splitlines() if line.endswith(cue['text']))
                self.assertEqual(row.split(',')[1:3], [assemble.ass_time(cue[k]) for k in ('start', 'end')])
                self.assertIn(r'\fs57\b1', row)
