"""Offline fixtures only; no server eligibility or semantic review is attested."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

import automation
import film_writing as writing
import privacy91
import quality91 as quality
import toolkit
from quality_policy import check_playback_receipt, silence91
from store_storyboard import resolve_film_profile, validate_film
from test_quality91 import bind, draft


def fixture(count=5):
    job = draft('genre')
    job.pop('quality91_review')
    job.update(script_rules_revision='81-exp1', quality_policy_revision='91-exp1',
               store_film_experiment={'eligible': True}, project_key='fixture', writing_sources=['menu.txt'],
               topic_hook_check=dict(source='local', used=False, reason='none'),
               writing_story=dict(synopsis='Three challenges then product solution'),
               writing_candidates=[dict(grid=i, audience='客人', scene='路上', pain='开胶',
                                        opening_image='掉鞋', reason='能看见') for i in (1, 2, 3)],
               reversals=[dict(shot=i, result=result) for i, result in
                          zip((2, 4, 6, 8), ('加码一', '加码二', '加码三', '产品破局'))])
    job['shop_profile']['location'] = '南街'
    for card in job['knowledge_cards']:
        card['pain'] = '开胶'
    job['segments'] = [deepcopy(job['segments'][0]) for _ in range(count)]
    for i, clip in enumerate(job['segments']):
        clip.update(duration_seconds=10, planned_seconds=10, dialogue=clip['dialogue'][:2])
        clip['storyboard'] = clip['storyboard'][:2 + i % 2]
        for n, shot in enumerate(clip['storyboard']):
            shot.update(start_seconds=n * 4, end_seconds=10 if n == len(clip['storyboard']) - 1 else (n+1)*4,
                        dialogue_indexes=[n+1] if n < 2 else [])
    job['segments'][-1]['dialogue'][-1]['text'] = '南街榆木修鞋店，带旧鞋来。'
    return job


def reviewed(job):
    report = bind(job)['quality91_review']
    report['checks'] = {k: dict(status='pass', evidence=['synthetic']) for k in quality.checks(job)}
    report['action_evidence'].update(location='南街', location_source='menu.txt#1')
    return job


class ExperimentTests(unittest.TestCase):
    def test_structure_and_escalation_order(self):
        for count in (5, 6, 7):
            job = fixture(count)
            quality.check_structure(job)
            validate_film(job['segments'], 'zh', job['reversals'], experimental=True)
            with self.assertRaises(ValueError):
                validate_film(job['segments'], 'zh', job['reversals'])
        for count in (4, 8):
            with self.assertRaises(ValueError):
                quality.check_structure(fixture(count))
        for shots in ((1, 2), (1, 2, 3), (1, 3, 2, 4), (1, 2, 2, 4), (1, 2, 3, 12), (1, 2, 3, 4, 5)):
            with self.subTest(shots=shots), self.assertRaisesRegex(ValueError, 'REVERSALS'):
                quality.check_structure(dict(fixture(), reversals=[dict(shot=i, result='turn') for i in shots]))

    def test_strict_timing_and_density(self):
        for change in (lambda c: c.update(duration_seconds=15), lambda c: c.update(planned_seconds=15),
                       lambda c: c['dialogue'].pop(), lambda c: c['storyboard'].pop(),
                       lambda c: c['storyboard'][1].update(start_seconds=4.0001),
                       lambda c: c['storyboard'][1].update(end_seconds=9.9999),
                       lambda c: c['storyboard'][1].update(dialogue_indexes=[1]),
                       lambda c: c['dialogue'][0].update(start_seconds=1, end_seconds=5),
                       lambda c: c['dialogue'][1].update(start_seconds=6),
                       lambda c: c['storyboard'][1].update(framing='frame0', action='可见动作0'),
                       lambda c: c['dialogue'][1].update(text=c['dialogue'][0]['text'])):
            job = fixture()
            change(job['segments'][0])
            with self.assertRaises(ValueError):
                quality.check_structure(job)
        job = fixture()
        clip = job['segments'][0]
        clip['dialogue'].append(dict(speaker='顾客', text='行。'))
        clip['storyboard'][1]['dialogue_indexes'].append(3)
        clip['dialogue'][1].update(start_seconds=4, end_seconds=6)
        clip['dialogue'][2].update(start_seconds=6, end_seconds=8)
        quality.check_structure(job)
        clip['dialogue'][2]['start_seconds'] = 5
        with self.assertRaisesRegex(ValueError, 'TIMING'):
            quality.check_structure(job)

    def test_explicit_versions_only(self):
        job = fixture()
        for change in (dict(script_rules_revision='81'), dict(quality_policy_revision='91'),
                       dict(film_form='music_brand'), dict(film_form='event_promo'), dict(story_plan={}),
                       dict(automation_run_id='run'), dict(film_rules_revision='2.4')):
            with self.assertRaises(ValueError):
                writing.route(dict(job, **change))
        for eligible in (None, False, 1, 'true'):
            with self.assertRaisesRegex(ValueError, 'NOT_AUTHORIZED'):
                writing.require_experiment_rules(dict(job, store_film_experiment=dict(eligible=eligible)))
        with self.assertRaisesRegex(ValueError, 'MANUAL'):
            automation.preflight_store_script(job, {}, None, {})
        job['segments'][0]['generation_quote'] = dict(script_rules_revision='81', quality_policy_revision='91')
        with self.assertRaises(ValueError):
            resolve_film_profile(job)
        job['segments'][0]['generation_quote'] = dict(script_rules_revision='81-exp1', quality_policy_revision='91-exp1')
        resolve_film_profile(job)
        self.assertEqual(job['film_profile'], 'store_v2')
        old = draft('genre')
        old['store_film_experiment'] = {'eligible': True}
        quality.check_structure(old)
        self.assertIn('selling_point_once_in_reply', quality.checks(old))

    def test_privacy_rate_and_review(self):
        job = fixture()
        self.assertTrue(silence91(job))
        self.assertEqual(privacy91.validate(dict(job, privacy_review_required=True))['status'], 'blocked')
        proof = dict(script_rules_revision='81-exp1', final_playback_rate=1.25, source_edit_seconds=50, duration_seconds=40)
        check_playback_receipt('81-exp1', proof)
        for change in (dict(final_playback_rate=1), dict(duration_seconds=50), dict(script_rules_revision='81')):
            with self.assertRaises(ValueError):
                check_playback_receipt('81-exp1', dict(proof, **change))
        with self.assertRaises(ValueError):
            check_playback_receipt('81', proof)
        self.assertNotIn('selling_point_once_in_reply', quality.checks(job))
        self.assertNotIn('opponent_and_two_reversals', quality.checks(job))
        self.assertIn('three_escalations_product_resolution', quality.checks(job))
        self.assertEqual(quality.review_status(reviewed(job))['status'], 'ready')
        for change in (dict(location='北街'), dict(location_source='')):
            reviewed(job)['quality91_review']['action_evidence'].update(change)
            self.assertEqual(quality.review_status(job)['status'], 'blocked')

    def test_guided_cli_and_quote(self):
        def cli(*extra):
            output = io.StringIO()
            with patch.object(sys, 'argv', ['toolkit.py', 'film-preflight', str(path), '--script-only', *extra]), redirect_stdout(output):
                self.assertEqual(toolkit.main(), 0, output.getvalue())
            return json.loads(output.getvalue())

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'job.json'
            initial = fixture(7)
            for clip in initial['segments']:
                clip.pop('planned_seconds')
            path.write_text(json.dumps(initial), encoding='utf-8')
            self.assertEqual(writing.prepare(path)['step'], 6)
            job = writing.read(path)
            self.assertIn('三轮', str(quality.review_context(job)['writing_rules']))
            path.write_text(json.dumps(reviewed(job)), encoding='utf-8')
            result = cli()
            job = writing.read(path)
            fields = result['video_quote_fields']
            self.assertEqual(len(fields), 7)
            inputs = dict(prompt='Show the shoe.', reference_asset_ids=['asset_frame'], continuity_asset_id='asset_cast')
            src = Path(folder)/'input.json'
            src.write_text(json.dumps(inputs), encoding='utf-8')
            options = ['--quote-segment', '7', '--quote-input', str(src)]
            request = cli(*options)['get_balance']['quote_request']
            args = request['arguments']
            self.assertEqual(request['tool'], 'animate_image')
            self.assertNotIn('store_film_experiment', args)
            self.assertEqual((args['script_rules_revision'], args['quality_policy_revision'], args['duration_seconds']),
                             ('81-exp1', '91-exp1', 10))
            quote = {key: args[key] for key in ('script_rules_revision', 'quality_policy_revision', 'film_run_id',
                     'film_form', 'film_segment_number', 'client_request_id', 'writing_draft_sha256')}
            quote.update(estimated_credits=12, quote_only=True, creates_task=False, reserves_credits=False,
                         configured_video_specification=dict(duration_seconds=10, ratio='9:16'),
                         quote_fingerprint='b'*64, applied_reference_asset_ids=['asset_frame'])
            reply = Path(folder)/'response.json'
            reply.write_text(json.dumps(dict(generation_quote=quote)), encoding='utf-8')
            checked = cli(*options, '--quote-response', str(reply))['quote_check']
            self.assertEqual(checked['quote_fingerprint'], quote['quote_fingerprint'])
            client = Mock()
            for tool, extra in (('generate_video', {}), ('animate_image', {'automation_run_id':'x'})):
                with self.assertRaises(ValueError):
                    automation.quoted_generation_args(client, tool, dict(args, **extra), {'quote_mode_supported':True})
            client.tool.assert_not_called()
            for change in (dict(script_rules_revision='81'), dict(quality_policy_revision='91'), dict(project_key='other'),
                           dict(film_segment_number=6), dict(quote_fingerprint=''), dict(writing_draft_sha256='a'*64),
                           dict(configured_video_specification=dict(duration_seconds=15, ratio='9:16'))):
                with self.assertRaises(RuntimeError):
                    automation.verify_generation_quote('animate_image', args, dict(quote, **change))
            with self.assertRaises(ValueError):
                quality.video_request(job, dict(fields[0], duration_seconds=15), inputs)
