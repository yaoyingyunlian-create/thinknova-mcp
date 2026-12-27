import copy
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from quality90 import CHECKS, draft_sha256, preflight, review_template
from story_plan import validate_story_plan

ROOT = Path(__file__).resolve().parent


def draft(story=True):
    plan = json.loads((ROOT / 'render/templates/store-film-v90.story-plan.json').read_text(encoding='utf-8'))
    plan['segments'][-1]['dialogue'][-1]['text'] = '榆木修鞋店，带旧鞋到店看看。'
    clips = copy.deepcopy(plan['segments'])
    for clip in clips:
        clip['planned_seconds'] = 15
        clip['storyboard'] = [
            dict(start_seconds=0, end_seconds=7, framing='wide', action='顾客举起旧鞋',
                 sound='店内环境声', dialogue_indexes=[1]),
            dict(start_seconds=7, end_seconds=15, framing='close', action='修鞋师检查鞋底',
                 sound='鞋底摩擦声', dialogue_indexes=[2, 3])]
    shop = dict(name='榆木修鞋店', featured_service='旧鞋修补', viewer_action='到店',
                confirmed_facts=dict(methods_and_reasons=['清理旧胶层'],
                                     visible_details=['保留原鞋底'], customer_situations=['鞋底开胶可送检']),
                background_sources=['已确认资料.md'])
    job = dict(quality_policy_revision='90', script_rules_revision='65' if story else '81',
               speech_language='zh', shop_profile=shop, segments=clips,
               closing_overlay=[plan['segments'][-1]['dialogue'][-1]['text']],
               reversals=[dict(shot=1, result='鞋底松开'), dict(shot=3, result='鞋底没有坏')])
    if story:
        job.update(story_narrative=True, story_plan=plan)
    job['confirmed_closing_lines'] = job['closing_overlay'][:]
    return bind(job)


def bind(job):
    report = review_template(job)
    report['reviewer'] = 'synthetic-fixture-not-a-real-reviewer'
    report['checks'] = {key: dict(status='pass', evidence=['合成稿 segments[0..2] 人工声明']) for key in CHECKS}
    report['fact_evidence'] = [dict(group=group, index=0, text=values[0], source='background_sources[0]#' + group,
                                    confirmed=True, public=True)
                               for group, values in job['shop_profile']['confirmed_facts'].items()]
    report['action_evidence'] = dict(text=job['shop_profile'].get('viewer_action'),
                                     closing_lines=job['closing_overlay'][:], source='客户已确认收尾记录#1', confirmed=True)
    job['quality90_review'] = report
    return job


class Quality90Tests(unittest.TestCase):
    def test_malformed_profile_and_nonobject_cli_root_are_structured(self):
        import toolkit
        for value in (['invalid'], 'invalid', 1, True):
            job = draft()
            job['shop_profile'] = value
            del job['quality90_review']
            self.assertEqual(preflight(job)['status'], 'blocked')
            self.assertIn('shop_profile.featured_service', preflight(job)['missing_fields'])
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            path = Path(directory) / 'job.json'
            for root in ([], 'invalid', None, 1):
                path.write_text(json.dumps(root), encoding='utf-8')
                for command in ('film-review-template', 'film-preflight'):
                    output = io.StringIO()
                    args = ['toolkit.py', command, str(path)] + (['--script-only'] if command == 'film-preflight' else [])
                    with patch('sys.argv', args), redirect_stdout(output):
                        self.assertEqual(toolkit.main(), 2)
                    result = json.loads(output.getvalue())
                    self.assertEqual(result['status'], 'blocked')
                    self.assertTrue(result['missing_fields'])

    def test_both_routes_and_three_roles(self):
        for story in (True, False):
            job = draft(story)
            self.assertEqual(preflight(job)['status'], 'ready')
            self.assertFalse(preflight(job)['semantic_understanding_verified'])
        self.assertEqual(len({line['speaker'] for s in draft()['segments'] for line in s['dialogue']}), 3)

    def test_missing_only_is_legacy(self):
        self.assertIsNone(preflight({}))
        for value in (None, 90, '81', '', False, [], {}):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'POLICY_REVISION_INVALID'):
                preflight(dict(quality_policy_revision=value))

    def test_digest_exact_projection_and_escaping(self):
        job = {'quality_policy_revision': '90', 'shop_name': '店😀/e\u0301', 'clips': [], 'ignored': True}
        encoded = b'{"clips":[],"quality_policy_revision":"90","shop_name":"\\u5e97\\ud83d\\ude00/e\\u0301"}'
        self.assertEqual(draft_sha256(job), hashlib.sha256(encoded).hexdigest())
        self.assertEqual(draft_sha256(job), draft_sha256(dict(reversed(list(job.items())))))
        self.assertEqual(draft_sha256(job), draft_sha256(dict(job, quality90_review={'fake': 1})))
        self.assertNotEqual(draft_sha256(job), draft_sha256(dict(job, shop_name='店😀/é')))
        with self.assertRaises(ValueError):
            draft_sha256(dict(clips=[float('nan')]))

    def test_stale_report_and_each_missing_fact_or_action(self):
        for field in ('featured_service', 'confirmed_facts', 'viewer_action'):
            job = draft()
            del job['shop_profile'][field]
            self.assertEqual(preflight(job)['status'], 'blocked')
        job = draft()
        job['segments'][0]['dialogue'][0]['text'] += '新'
        self.assertIn('quality90_review.binding_or_header', preflight(job)['missing_fields'])
        for field, value in (('public', False), ('confirmed', False), ('source', ''), ('index', True), ('text', '编造')):
            job = draft()
            job['quality90_review']['fact_evidence'][0][field] = value
            self.assertEqual(preflight(job)['status'], 'blocked')

    def test_distinct_facts_not_just_three_references(self):
        job = draft()
        job['quality90_review']['fact_evidence'] = [job['quality90_review']['fact_evidence'][0]] * 3
        self.assertEqual(preflight(job)['status'], 'blocked')

    def test_review_fail_unknown_and_provenance_are_declarations(self):
        for provenance in ('self_reported', 'independent'):
            job = draft()
            job['quality90_review']['provenance'] = provenance
            self.assertFalse(preflight(job)['semantic_understanding_verified'])
        for status, attempt, action in (('fail', 0, 'revise_once'), ('fail', 1, 'stop_quote'),
                                        ('unknown', 0, 'review_required')):
            job = draft()
            job['quality90_review']['checks']['spoken_instructions']['status'] = status
            job['quality90_review']['attempt'] = attempt
            self.assertEqual(preflight(job)['next_action'], action)
        job = draft()
        del job['quality90_review']['checks']['reversal']
        self.assertEqual(preflight(job)['status'], 'blocked')

    def test_full_closing_action_spec_and_snapshot(self):
        job = draft()
        del job['shop_profile']['viewer_action']
        job['shop_profile']['viewer_action_spec'] = dict(mode='visit', location='榆木修鞋店')
        bind(job)
        job['quality90_review']['action_evidence']['spec'] = job['shop_profile']['viewer_action_spec']
        self.assertEqual(preflight(job)['status'], 'ready')
        job['confirmed_closing_lines'] = ['陈旧收尾']
        bind(job)
        self.assertEqual(preflight(job)['status'], 'blocked')
        job = draft()
        job['quality90_review']['action_evidence']['closing_lines'] = ['到店']
        self.assertEqual(preflight(job)['status'], 'blocked')

    def test_dialogue_and_board_strict_coverage(self):
        for mutation, code in (
            (lambda j: j['segments'][0]['dialogue'].pop(), 'INVALID'),
            (lambda j: j['segments'][0]['dialogue'][1].update(text='。。。'), 'INVALID'),
            (lambda j: j['segments'][0]['dialogue'][1].update(text=j['segments'][0]['dialogue'][0]['text']), 'INVALID'),
            (lambda j: j['segments'][0]['storyboard'][1].update(start_seconds=8), 'INVALID'),
            (lambda j: j['segments'][0]['storyboard'][1].update(framing='wide', action='顾客举起旧鞋'), 'SHOTS_INVALID')):
            job = draft(False)
            mutation(job)
            bind(job)
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, code):
                preflight(job)

    def test_v2_variable_duration_and_optional_beats(self):
        for duration in range(10, 16):
            job = draft()
            for clip, segment in zip(job['segments'], job['story_plan']['segments']):
                clip.update(duration_seconds=duration, planned_seconds=duration)
                clip['storyboard'][-1]['end_seconds'] = duration
                segment['duration_seconds'] = duration
            job['story_plan']['beats'] = [b for b in job['story_plan']['beats'] if b['type'] != 'process']
            bind(job)
            self.assertEqual(preflight(job)['status'], 'ready')

    def test_v2_speakers_beats_and_final_action(self):
        for value in ('', 'a:b', 'a：b', 'a\nb', 'x' * 51):
            plan = draft()['story_plan']
            plan['segments'][0]['dialogue'][0]['speaker'] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'INVALID'):
                validate_story_plan(plan)
        for change in ('duplicate', 'missing', 'order', 'early_action'):
            plan = draft()['story_plan']
            if change == 'duplicate':
                plan['beats'].append(plan['beats'][-1])
            elif change == 'missing':
                plan['beats'].pop(0)
            elif change == 'order':
                plan['beats'].reverse()
            else:
                plan['beats'][-1]['line'] = 2
            if change in ('duplicate', 'missing', 'early_action'):
                validate_story_plan(plan)
            else:
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'INVALID'):
                    validate_story_plan(plan)

    def test_cli_blocked_stays_blocked_no_media_or_network(self):
        import toolkit
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            path = Path(directory) / 'job.json'
            job = draft(False)
            job['quote_id'] = 'existing-quote'
            job['quality90_review']['checks']['reversal']['status'] = 'fail'
            job['blind_dialogue_review'] = dict(status='passed', issues=[])
            path.write_text(json.dumps(job, ensure_ascii=False), encoding='utf-8')
            output = io.StringIO()
            with patch('sys.argv', ['toolkit.py', 'film-preflight', str(path), '--script-only']), \
                    patch('render.preflight.film_preflight', side_effect=AssertionError('no media')), redirect_stdout(output):
                self.assertEqual(toolkit.main(), 2)
            result = json.loads(output.getvalue())
            self.assertEqual(result['status'], 'blocked')
            self.assertEqual(result['next_action'], 'revise_once')
            output = io.StringIO()
            with patch('sys.argv', ['toolkit.py', 'film-review-template', str(path)]), redirect_stdout(output):
                self.assertEqual(toolkit.main(), 0)
            self.assertEqual(json.loads(output.getvalue())['draft_sha256'], draft_sha256(job))


if __name__ == '__main__':
    unittest.main()
