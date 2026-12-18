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
            self.local.check('no_in_use_image', True, {})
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
            self.local.check('no_in_use_image', True, inputs)
        for key in ('visual_observation', 'generation_task_no', 'budget_source', 'image_origin'):
            self.local.save(dict(card, **{key: ''}))
            self.local.check('no_in_use_image', True, quote)
        self.local.save(card)
        del self.job['material_refs'][0]['asset_id']
        self.local.check('no_in_use_image', True, quote)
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
            self.local.check(reason, True, quote)
        self.local.save(card)
        result = self.local.check(inputs=quote)
        self.assertNotIn('手正握住', json.dumps(result, ensure_ascii=False))
        (self.local.root / card['source']).write_bytes(b'changed')
        self.local.check('evidence_invalid', True, quote)
