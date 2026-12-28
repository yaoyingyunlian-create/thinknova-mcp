import copy
import json
import unittest

from film_intake97 import intake


class IntakeTest(unittest.TestCase):
    def setUp(self):
        self.shop = dict(name='小店', featured_service='茶饮', confirmed_facts=dict(visible_details=['整叶']),
                         viewer_action='到店')
        self.rules = dict(project_key='tea', effective_rules=dict(shop_profile=self.shop))
        self.budget = dict(video=180, reference_images=10, first_frames=0, retries=0,
                           authorized_credits=190, authorization_source='owner-private', reason='按三段及参考图核价')
        self.job = dict(project_key='tea', material_refs=[dict(authorized=True, authorization_source='private',
                                                             privacy_checked=True)], privacy_checked=True,
                        image_first_authorized=True, writing_checks=dict(standards=dict(budget=self.budget)))

    def test_one_prompt(self):
        result = intake({}, {})
        self.assertEqual(result['status'], 'needs_input')
        self.assertEqual(len(result['missing_fields']), 14)
        self.assertEqual(result['prompt'].count('请一次补齐'), 1)
        self.assertIsNone(result['estimated_credits'])
        for label in ('店名', '主推', '事实', '观众', '授权', '隐私', '视频', '参考图', '首帧', '重试', '总预算', '先出图'):
            self.assertIn(label, result['prompt'])

    def test_ready_read_only(self):
        before = copy.deepcopy((self.job, self.rules))
        result = intake(self.job, self.rules)
        self.assertEqual(result['missing_fields'], [])
        self.assertEqual(result['estimated_credits'], 190)
        self.assertFalse(result['charge_authorized'])
        self.assertNotIn('private', json.dumps(result))
        self.assertEqual((self.job, self.rules), before)
        self.job['quality91_review'] = dict(writing_checks=self.job.pop('writing_checks'))
        self.assertEqual(result, intake(self.job, self.rules))

    def test_preview(self):
        for mode in ('script_only', 'preview_only'):
            job = {mode: True, 'privacy_checked': True, 'project_key': 'tea'}
            result = intake(job, self.rules)
            self.assertEqual(result['status'], 'ready')
            self.assertFalse(result['charge_authorized'])
            self.assertIsNone(result['estimated_credits'])
            job['material_refs'] = [dict(asset_id='asset_private')]
            self.assertEqual(intake(job, self.rules)['missing_fields'],
                             ['material_refs', 'material_refs.privacy_checked'])

    def test_profile_scope_and_actions(self):
        self.job['project_key'] = 'other'
        self.assertIn('project_key', intake(self.job, self.rules)['missing_fields'])
        self.assertIn('shop_profile.name', intake(self.job, self.rules)['missing_fields'])
        self.job['project_key'] = 'tea'
        self.shop.pop('viewer_action')
        for spec in [dict(mode='visit', location='一楼'), dict(mode='message', channel='dm', keyword='tea')]:
            self.job['shop_profile'] = dict(viewer_action_spec=spec)
            self.assertEqual(intake(self.job, self.rules)['status'], 'ready')
        self.shop['confirmed_facts'] = dict(visible_details=['茶饮', ' '])
        self.job['shop_profile']['viewer_action_spec'] = dict(mode='visit', location=' ')
        self.assertEqual(intake(self.job, self.rules)['missing_fields'],
                         ['shop_profile.confirmed_facts', 'shop_profile.viewer_action'])

    def test_no_consent_inference(self):
        for value in [None, False, 1, 'true']:
            self.job['image_first_authorized'] = value
            self.assertEqual(intake(self.job, self.rules)['missing_fields'], ['image_first_authorized'])
        self.job['image_first_authorized'] = False
        self.budget['reference_images'] = 0
        self.assertEqual(intake(self.job, self.rules)['status'], 'ready')
        self.job['material_refs'][0].update(authorized=1, privacy_checked=False)
        self.job['privacy_requirements'] = dict(version=1, rules=[])
        self.assertEqual(intake(self.job, self.rules)['missing_fields'],
                         ['material_refs', 'material_refs.privacy_checked', 'privacy_requirements'])

    def test_project_privacy_cannot_be_dropped(self):
        rule = dict(role='店员', appearance='围裙', restriction='no_front_face',
                    original='不可拍正脸', source_reference='private')
        self.rules['effective_rules']['privacy_requirements'] = dict(version=1, rules=[rule])
        del self.job['privacy_checked']
        self.assertEqual(intake(self.job, self.rules)['status'], 'ready')
        self.job['privacy_requirements'] = dict(version=1, rules=[dict(rule, role='顾客')])
        self.assertEqual(intake(self.job, self.rules)['missing_fields'], ['privacy_requirements'])

    def test_partial_costs_already_over_limit(self):
        self.budget.update(authorized_credits=100, retries=None)
        result = intake(self.job, self.rules)
        self.assertIsNone(result['estimated_credits'])
        self.assertEqual(result['missing_fields'], ['writing_checks.standards.budget.retries',
                                                    'writing_checks.standards.budget.authorized_credits'])

    def test_budget(self):
        for key, bad in [('video', 0), ('reference_images', True), ('first_frames', -1), ('retries', 1.0),
                         ('authorized_credits', 189), ('authorization_source', ' '), ('reason', '')]:
            with self.subTest(key=key):
                old = self.budget[key]
                self.budget[key] = bad
                self.assertEqual(intake(self.job, self.rules)['missing_fields'], ['writing_checks.standards.budget.' + key])
                self.budget[key] = old
        self.budget.update(authorized_credits=350, retries=111)
        self.assertEqual(intake(self.job, self.rules)['missing_fields'], ['writing_checks.standards.budget'])


if __name__ == '__main__':
    unittest.main()
