import json
import unittest

import film_index
import test_film_materials
from film_materials import FIELDS, MaterialError


def analysis(kind='product'):
    return dict(kind=kind, facts={k: 'verified ' + k for k in FIELDS[kind]},
                fact_sources={k: dict(type='own', source='说明.md#section=0') for k in FIELDS[kind]})


class Materials93(unittest.TestCase):
    def setUp(self):
        self.local = test_film_materials.MaterialTest()
        self.addCleanup(self.local.doCleanups)
        self.local.setUp()
        self.job = self.local.draft
        self.job.update(writing_policy_revision='92', writing_checks_revision='93',
                        material_analysis=analysis())

    def test_scope(self):
        for override in [dict(writing_checks_revision=None), dict(writing_checks_revision=93),
                         dict(writing_policy_revision='91'), dict(film_form='shop'),
                         dict(film_form='music_brand'), dict(film_form='event_promo'),
                         dict(shop_profile=dict(category='event_promo')), dict(story_narrative=True),
                         dict(script_rules_revision='81-exp1', quality_policy_revision='91-exp1')]:
            job = dict(self.job, material_analysis=None, **override)
            film_index.check_material_analysis(job)
            result = film_index.check_job_materials(job, self.local.job, {})
            self.assertEqual(result['missing_reason'], 'no_materials')
            self.assertFalse(result['blocks_quote'])

    def test_analysis_without_picture(self):
        (self.local.root / '说明.md').write_text('产品：演示', encoding='utf-8')
        item = film_index.run(self.local.root, query='演示')['items'][0]
        self.assertEqual(item['locator'], '说明.md#section=0')
        for kind in FIELDS:
            self.job['material_analysis'] = analysis(kind)
            film_index.check_material_analysis(self.job)
            self.local.check('no_in_use_image')
            self.local.check('no_in_use_image', False, {})
            for group in ('facts', 'fact_sources'):
                for field in FIELDS[kind]:
                    data = analysis(kind)
                    self.job['material_analysis'] = data
                    del data[group][field]
                    with self.assertRaises(MaterialError):
                        film_index.check_material_analysis(self.job)
                    result = self.local.check('incomplete_facts', True)
                    self.assertIn(group + '.' + field, result['missing_fields'])

    def test_peer_is_limited_to_generic_steps(self):
        peer = dict(type='public_peer', source='https://example.org/guide', own_gap='missing steps')
        for kind in FIELDS:
            for key in FIELDS[kind]:
                data = analysis(kind)
                self.job['material_analysis'] = data
                data['fact_sources'][key] = peer
                if key != 'steps':
                    self.local.check('incomplete_facts', True)
                    continue
                self.local.check('no_in_use_image')
                for invalid in (dict(peer, own_gap=''), dict(peer, source='file:///private'),
                                dict(peer, type='generated')):
                    data['fact_sources'][key] = invalid
                    self.local.check('incomplete_facts', True)

    def image(self):
        self.local.make('使用.png')
        card = self.local.preview()[0]['card']
        card.update(image_origin='ai_generated', visual_observation='手正握住把手',
                    generation_task_no='task_fixture', budget_source='fixture budget',
                    authorized=True, privacy_checked=True, authorization_source='fixture rights',
                    asset_id='asset_demo', in_use=True, facts={})
        self.local.select(card)
        self.job['material_refs'][0]['asset_id'] = card['asset_id']
        self.local.save(card)
        return card

    def test_generated_first_frame(self):
        card = self.image()
        quote = dict(reference_asset_ids=['asset_demo', 'asset_other'])
        self.local.check(inputs=quote)
        self.local.check(inputs=dict(first_frame_asset_id='asset_demo'))
        for inputs in ({}, dict(continuity_asset_id='asset_demo'),
                       dict(reference_asset_ids=['asset_other', 'asset_demo']),
                       dict(first_frame_asset_id='asset_other')):
            self.local.check('usage_binding_mismatch', True, inputs)
        for key in ('visual_observation', 'generation_task_no', 'budget_source', 'image_origin'):
            self.local.save(dict(card, **{key: ''}))
            self.local.check('evidence_invalid', True, quote)
        self.local.save(card)
        del self.job['material_refs'][0]['asset_id']
        self.local.check('evidence_invalid', True, quote)
        self.job['material_refs'][0]['asset_id'] = 'asset_wrong'
        self.local.check('evidence_invalid', True, quote)

    def test_own_usage_and_safety(self):
        card = self.image()
        card.update(image_origin='own', kind='service')
        self.job['material_analysis'] = analysis('service')
        quote = dict(reference_asset_ids=['asset_other', 'asset_demo'])
        for key, reason in [('authorized', 'authorization_missing'), ('privacy_checked', 'privacy_unverified'),
                            ('in_use', 'no_in_use_image')]:
            self.local.save(dict(card, **{key: False}))
            self.local.check(reason, key != 'in_use', quote)
        self.local.save(card)
        result = self.local.check(inputs=quote)
        self.assertNotIn('手正握住', json.dumps(result, ensure_ascii=False))
        (self.local.root / card['source']).write_bytes(b'changed')
        self.local.check('evidence_invalid', True, quote)

    def test_own_requires_actual_segment_reference(self):
        card = self.image()
        card.update(image_origin='own')
        self.local.save(card)
        self.job['clips'] = [dict(reference_asset_ids=['asset_home']),
                             dict(reference_asset_ids=['asset_shop', 'asset_demo'])]
        self.assertEqual(self.local.check()['usage_segment'], 2)
        self.local.check('usage_binding_mismatch', True, dict(film_segment_number=2,
                                                      reference_asset_ids=['asset_shop']))
        self.job['clips'][1]['reference_asset_ids'].pop()
        self.local.check('usage_binding_mismatch', True)
        self.local.save(dict(card, in_use=False))
        self.local.check('no_in_use_image', False, dict(film_segment_number=1))

    def test_home_to_store_five_segments(self):
        from film_boards import index_frames
        from film_review_audit import creation_gate
        from quality91 import draft_sha256
        from film_handoff import preflight_materials
        from film_materials import digest
        job = self.job
        job.pop('material_root')
        job.update(film_run_id='b' * 32, film_form='shop', writing_review_revision='96',
                   material_analysis=analysis('service'), segments=[])
        root = self.local.job.parent / ('boards-' + job['film_run_id'])
        root.mkdir()
        ledger, observations = {}, {}
        for i, action in enumerate(('在家看手机', '在家穿鞋', '到店咨询', '店员操作设备', '离店'), 1):
            asset = f'asset_frame{i}'
            path = self.local.make(asset + '.png').rename(root / (asset + '.png'))
            job['segments'].append(dict(first_frame_asset_id=asset, scene_scope='offsite' if i < 3 else 'store'))
            ledger[f'frame:{i}'] = dict(asset_id=asset, task_id=f'task_order{i}', sha256=digest(path))
            observations[str(i)] = dict(first_frame_asset_id=asset, sha256=digest(path),
                                        privacy_checked=True, in_use=i == 4, visual_observation=action)
        pending = []
        index_frames(self.local.job, job, ledger, observations, pending)
        self.assertFalse(pending)
        for i in range(1, 6):
            args = dict(film_segment_number=i, reference_asset_ids=[f'asset_frame{i}'])
            report = preflight_materials(job, self.local.job, args)
            self.assertEqual(report['status'], 'ready', report)
            self.assertEqual((report['usage_segment'], report['usage_asset_id']), (4, 'asset_frame4'))
            self.assertEqual([e['in_use'] for e in report['evidence']], [False, False, False, True, False])
        self.assertEqual(creation_gate(job,self.local.job,report,1)['usage_segment'], 4)
        with self.assertRaisesRegex(ValueError, 'FIRST_SEGMENT_REVIEW_REQUIRED'):
            creation_gate(job,self.local.job,report,2)
        clip = self.local.job.with_name('source.mp4')
        clip.write_bytes(b'fixture for hash binding only')
        review = dict(status='pass', segment=1, film_run_id=job['film_run_id'], task_no='task_abc',
                      draft_sha256=draft_sha256(job), file=clip.name, sha256=digest(clip), observation='first clip reviewed')
        sidecar = self.local.job.with_name('.' + self.local.job.name + '.first-review.json')
        sidecar.write_text(json.dumps(review), encoding='utf-8')
        self.assertEqual(creation_gate(job,self.local.job,report,2)['first_review']['sha256'],digest(clip))
        clip.write_bytes(b'different')
        with self.assertRaisesRegex(ValueError, 'FIRST_SEGMENT_REVIEW_REQUIRED'):
            creation_gate(job,self.local.job,report,2)
        self.local.check('usage_binding_mismatch', True, dict(film_segment_number=1, reference_asset_ids=['asset_frame4']))
        job['segments'][0], job['segments'][3] = job['segments'][3], job['segments'][0]
        self.local.check('usage_binding_mismatch', True)
        job['segments'][0], job['segments'][3] = job['segments'][3], job['segments'][0]
        observations['4'].update(in_use=False, visual_observation='听店员讲解')
        job.pop('material_root')
        job.pop('material_refs')
        index_frames(self.local.job, job, ledger, observations, pending)
        report = self.local.check('no_in_use_image', False, args)
        self.assertEqual((report['usage_segment'], report['usage_asset_id']), (None, None))
        with self.assertRaisesRegex(ValueError,'USAGE_EVIDENCE_REQUIRED'):
            creation_gate(job,self.local.job,report,1)
        (root / 'asset_frame1.png').write_bytes(b'tampered')
        self.local.check('evidence_invalid', True, args)
