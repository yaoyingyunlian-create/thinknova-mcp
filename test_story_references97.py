"""Local-only allocation and ordinary video quote boundary."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import quality91
import story95


def rules(count, expanded=True, combos=None):
    return dict(video_reference_capabilities=dict(
        supported_reference_count=count, expanded_board_supported=expanded,
        reference_role_combinations=[] if combos is None else combos))


def draft():
    cast = {'甲': 'asset_a', '乙': 'asset_b'}
    segments = []
    for i, name in enumerate('甲乙甲乙甲'):
        frame = f'asset_frame{i}'
        segments.append(dict(first_frame_asset_id=frame, appearing_cast=[name],
                             dialogue=[dict(speaker=name, text='先试试这双鞋。')],
                             duration_seconds=10, prompt='两人站在店面门口试鞋。', storyboard=[],
                             first_frame_coverage=dict(first_frame_asset_id=frame,
                                 cast={name: cast[name]}, scene='asset_shop',
                                 evidence='首帧左侧可见说话人正脸，后方为已核对的店面。')))
    return dict(story95_references=dict(cast=cast, scene='asset_shop', limit=9),
                continuity_asset_id='asset_shop', segments=segments, film_run_id='a'*32,
                film_form='shop', quality_policy_revision='96', script_rules_revision='96',
                writing_policy_revision='92', writing_checks_revision='93', writing_review_revision='96',
                story95_revision='95', writing_policy_digest='b'*64)


class ReferenceTests(unittest.TestCase):
    def test_documented_cast_and_scopes(self):
        doc = (Path(__file__).parent / 'workflow/story96.md').read_text(encoding='utf-8')
        job = json.loads(doc.split('```json', 1)[1].split('```', 1)[0])
        result = story95.allocate_references(job, rules(4))
        story95.continuity(result)
        shop, park = result['segments']
        self.assertEqual(shop['reference_roles'], ['first_frame', 'customer', 'staff', 'scene'])
        self.assertEqual(park['reference_roles'], ['first_frame', 'staff', 'customer'])
        self.assertNotIn('asset_shop', park['reference_asset_ids'])
        with self.assertRaisesRegex(ValueError, 'REFERENCE_LIMIT'):
            story95.allocate_references(job, rules(1))

    def test_invalid_cast_scope_and_scene_role(self):
        for value in ([], ['甲'], None, '甲', {'乙': 'asset_b'}, {'甲': 'asset_b'}, {'甲': []}):
            job = draft()
            job['segments'][0]['first_frame_coverage']['cast'] = value
            with self.assertRaisesRegex(ValueError, r'first_frame_coverage\.cast.*映射.*not a list'):
                story95.allocate_references(job, rules(9))
        for scope in ('indoor', 'outdoor', 'offsite', None):
            job = draft()
            job['segments'][0]['scene_scope'] = scope
            with self.assertRaisesRegex(ValueError, 'scene_scope.*店内.*外景.*Use store.*offsite'):
                story95.allocate_references(job, rules(9))
        job = story95.allocate_references(draft(), rules(3))
        job['segments'][0]['reference_roles'][-1] = 'subject'
        with self.assertRaisesRegex(ValueError, '场景.*Use scene, not subject'):
            story95.continuity(job)
        job = draft()
        job['segments'][0].pop('first_frame_coverage')
        with self.assertRaisesRegex(ValueError, '模型不支持.*Unsupported'):
            story95.allocate_references(job, rules(3, False, [['first_frame', 'cast', 'subject']]))

    def test_two_speakers_mixed_locations_and_minimum(self):
        job = draft()
        job['story95_references']['cast_roles'] = {'甲':'customer', '乙':'staff'}
        for i, clip in enumerate(job['segments']):
            clip['dialogue'] = [dict(speaker=n) for n in '乙甲']
            clip.update(appearing_cast=['乙','甲'], location='客厅' if i % 2 else '店内',
                        scene_scope='offsite' if i % 2 else 'store')
            clip['first_frame_coverage'].pop('cast')
        config = rules(3, False, [['first_frame','customer','staff']])
        result = story95.allocate_references(job, config)
        story95.continuity(result)
        for clip in result['segments']:
            self.assertEqual(clip['reference_asset_ids'][1:], ['asset_a','asset_b'])
        self.assertEqual(len(story95.allocate_references(job, rules(5))['segments'][1]['reference_asset_ids']), 3)
        expanded = rules(5)
        expanded['video_reference_capabilities']['minimum_reference_count'] = 4
        with self.assertRaises(ValueError):
            story95.allocate_references(job, expanded)

    def test_five_segments_two_people_and_limits(self):
        source = draft()
        before = deepcopy(source)
        for count in (1, 2, 3, 5, 9):
            job = story95.allocate_references(source, rules(count))
            story95.continuity(job)
            self.assertNotIn('limit', job['story95_references'])
            self.assertEqual(job, story95.allocate_references(job, rules(count)))
            for i, clip in enumerate(job['segments']):
                expected = [f'asset_frame{i}', 'asset_' + 'ab'[i % 2], 'asset_shop']
                self.assertEqual(clip['reference_asset_ids'], expected[:count])
                self.assertEqual(clip['reference_roles'], ['first_frame', 'cast', 'scene'][:count])
        self.assertEqual(before, source)

    def test_no_silent_drop(self):
        job = draft()
        clip = job['segments'][0]
        clip.update(appearing_cast=['乙', '甲'], product_photo_asset_id='asset_product')
        with self.assertRaisesRegex(ValueError, 'REFERENCE_LIMIT'):
            story95.allocate_references(job, rules(2))
        result = story95.allocate_references(job, rules(3))
        self.assertEqual(result['segments'][0]['reference_asset_ids'], ['asset_frame0', 'asset_b', 'asset_product'])
        clip.pop('first_frame_coverage')
        with self.assertRaisesRegex(ValueError, 'REFERENCE_LIMIT'):
            story95.allocate_references(job, rules(3))
        self.assertEqual(story95.allocate_references(job, rules(5))['segments'][0]['reference_asset_ids'],
                         ['asset_frame0', 'asset_a', 'asset_b', 'asset_product', 'asset_shop'])
        clip.pop('product_photo_asset_id')
        clip['customer_product'] = True
        with self.assertRaisesRegex(ValueError, '商品'):
            story95.allocate_references(job, rules(9))

    def test_frame_evidence_rechecked(self):
        for change in (dict(evidence=''), dict(first_frame_asset_id='asset_old'),
                       dict(scene='asset_old')):
            job = story95.allocate_references(draft(), rules(1))
            job['segments'][1]['first_frame_coverage'].update(change)
            with self.assertRaisesRegex(ValueError, 'REFERENCE_LIMIT'):
                story95.continuity(job)
        job = draft()
        del job['segments'][0]['first_frame_asset_id']
        with self.assertRaisesRegex(ValueError, 'first_frame'):
            story95.allocate_references(job, rules(9))

    def test_legacy_combinations(self):
        job = draft()
        clip = job['segments'][0]
        clip['product_photo_asset_id'] = 'asset_item'
        job['segments'] = [clip]
        labels = ['first_frame', 'cast', 'product']
        result = story95.allocate_references(job, rules(9, False, [labels]))
        self.assertEqual(result['segments'][0]['reference_roles'], labels)
        story95.continuity(result)
        result = story95.allocate_references(job, rules(9, False))
        self.assertEqual(result['segments'][0]['reference_asset_ids'], ['asset_frame0', 'asset_item'])
        self.assertNotIn('reference_roles', result['segments'][0])
        story95.continuity(result)
        clip['first_frame_coverage']['cast'] = {}
        with self.assertRaisesRegex(ValueError, 'reference_roles'):
            story95.allocate_references(job, rules(9, False))
        clip['first_frame_coverage'].pop('scene')
        with self.assertRaisesRegex(ValueError, 'REFERENCE_LIMIT'):
            story95.allocate_references(job, rules(9, False, [labels]))

    def test_locked_whole_job_and_capabilities(self):
        for marker in (dict(task_no='task_1'), dict(quote_id='quote_1'), dict(task_id=9),
                       dict(file='video.mp4'), dict(generation_quote={'estimated_credits': 4}),
                       dict(quote={'estimated_credits': 4}), dict(client_request_id='film:locked:1')):
            job = draft()
            job['segments'][-1].update(marker)
            with self.assertRaisesRegex(ValueError, 'RECOVERY_ONLY'):
                story95.allocate_references(job, rules(9))
        for bad in ({}, rules(True), rules(0), rules(2, 'true'), rules(2, False, [True])):
            with self.assertRaisesRegex(ValueError, 'REFERENCE_LIMIT'):
                story95.allocate_references(draft(), bad)

    def test_ordinary_quote_outbound(self):
        for count, expanded in ((1, True), (2, True), (3, True), (5, True), (9, True), (2, False)):
            job = draft()
            clip = job['segments'][0]
            if count >= 5:
                clip.update(appearing_cast=['甲','乙'], product_photo_asset_id='asset_item')
            if count == 9:
                clip.update(reference_asset_ids=['asset_frame0', 'asset_p1', 'asset_p2', 'asset_p3', 'asset_p4'],
                            reference_roles=['first_frame', 'prop', 'prop', 'prop', 'prop'])
            job = story95.allocate_references(job, rules(count, expanded))
            clip = job['segments'][0]
            with patch('film_writing.check_ready'), patch('quality91.bind_policy'), \
                    patch('quality91.review_status', return_value={'status':'ready'}):
                fields = quality91.quote_fields(job, job['film_run_id'])[0]
                request = quality91.video_request(job, fields, {})['quote_request']
            self.assertEqual(request['tool'], 'animate_image')
            self.assertEqual(len(request['arguments']['reference_asset_ids']), count)
            for key in ('reference_asset_ids', 'reference_roles'):
                self.assertEqual(request['arguments'].get(key), clip.get(key))
            self.assertNotIn('first_frame_coverage', request['arguments'])
