import json
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import film_quotes98 as quotes


class BatchTests(unittest.TestCase):
    def setUp(self):
        run = 'a' * 32
        self.job = dict(film_run_id=run, segments=[{}, {}, {}])
        self.fields = [dict(film_run_id=run, film_segment_number=i, film_segment_count=3,
                            film_form='shop', script_rules_revision='81', quality_policy_revision='91',
                            writing_draft_sha256='b'*64, duration_seconds=15) for i in range(1, 4)]
        self.inputs = {str(i): dict(prompt='展示店内商品', continuity_asset_id='asset_scene',
                                    reference_asset_ids=['asset_frame' + str(i)]) for i in range(1, 4)}
        self.responses = {}
        for i, field in enumerate(self.fields, 1):
            self.responses[str(i)] = dict(field, quote_only=True, creates_task=False,
                                          reserves_credits=False, estimated_credits=i*10,
                                          client_request_id=f'film:{run}:{i}',
                                          specification=dict(ratio='9:16', duration_seconds=15),
                                          applied_reference_asset_ids=['asset_frame' + str(i)],
                                          quote_expires_at='2099-01-01T00:00:00Z')

    def report(self):
        before = deepcopy((self.job, self.fields, self.inputs, self.responses))
        result = quotes.batch(self.job, Path('unused-quotes98.json'), self.fields, self.inputs, self.responses)
        self.assertEqual(before, (self.job, self.fields, self.inputs, self.responses))
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertFalse(result['creates_task'] or result['reserves_credits'] or result['allow_charge'])
        return result

    def test_verified(self):
        self.responses['1'] = dict(structuredContent=dict(generation_quote=self.responses['1']))
        self.responses['2'] = dict(generation_quote=self.responses['2'])
        self.job['spent_credits'] = 11
        result = self.report()
        self.assertEqual((result['status'], result['spent_credits'], result['estimated_remaining_credits']),
                         ('ready', 11, 60))
        self.assertEqual(result['segments'][2]['get_balance']['quote_request']['arguments']
                         ['reference_asset_ids'], ['asset_frame3'])

    def test_no_overrides_or_responses(self):
        self.job['segments'] = list(self.inputs.values())
        self.inputs = self.responses = {}
        result = self.report()
        self.assertEqual(result['status'], 'needs_quote')
        self.assertTrue(all(s['status'] == 'missing' and 'get_balance' in s for s in result['segments']))
        self.assertIsNone(result['estimated_remaining_credits'])

    def test_missing_handoff_lock(self):
        with patch.object(Path, 'is_file', autospec=True, side_effect=lambda p: p.name.endswith('handoff.json')), \
                patch.object(quotes.film_handoff, 'read', return_value={'reviewed_materials': []}), \
                patch.object(quotes.film_handoff, 'state_lock') as lock:
            result = self.report()
        lock.assert_not_called()
        self.assertTrue(all(s['error'] == 'HANDOFF_LOCK_UNAVAILABLE' for s in result['segments']))

    def test_partial(self):
        del self.responses['1']
        self.responses['2']['quote_expires_at'] = '2001-01-01T08:00:00+08:00'
        result = self.report()
        self.assertEqual([s['status'] for s in result['segments']], ['missing', 'expired', 'verified'])
        self.assertTrue(all('get_balance' in s for s in result['segments']))
        self.assertEqual(result['verified_subtotal_credits'], 30)
        self.assertIsNone(result['spent_credits'])
        self.assertIsNone(result['estimated_remaining_credits'])

    def test_bad_binding_and_unknown_expiry(self):
        self.responses['1'] = self.responses['3']
        del self.responses['2']['quote_expires_at']
        result = self.report()
        self.assertEqual([s['status'] for s in result['segments']], ['blocked', 'expiry_unknown', 'verified'])
        self.assertIn('film_segment_number', result['segments'][0]['error'])
        self.assertIsNone(result['estimated_remaining_credits'])

    def test_materials_and_input(self):
        self.inputs['1'] = {}
        def check(job, path, args):
            return dict(blocks_quote=args['reference_asset_ids'] == ['asset_frame2'])
        with patch.object(quotes.film_handoff, 'preflight_materials', side_effect=check) as check_materials:
            result = self.report()
        self.assertEqual(check_materials.call_count, 2)
        first, second, last = result['segments']
        self.assertNotIn('get_balance', first)
        self.assertNotIn('get_balance', second)
        self.assertEqual(second['error'], 'FILM_MATERIAL_UNVERIFIED')
        self.assertEqual(last['estimated_credits'], 30)

    def test_recovery(self):
        self.fields[0] = dict(film_segment_number=1, recovery_only=True)
        self.job['segments'][0].update(file='original.mp4', charged_credits=9)
        result = self.report()
        self.assertEqual(result['spent_credits'], 9)
        self.assertNotIn('get_balance', result['segments'][0])
        self.assertEqual(result['estimated_remaining_credits'], 50)
        self.job['segments'][0]['charged_credits'] = False
        self.assertIsNone(self.report()['spent_credits'])

    def test_invalid_receipts(self):
        for change in (dict(estimated_credits=True), dict(creates_task=True), dict(isError=True),
                       dict(quote_expires_at='2099-01-01'), dict(applied_reference_asset_ids=[])):
            with self.subTest(change=change):
                old = self.responses['2']
                self.responses['2'] = dict(old, **change)
                result = self.report()
                self.assertEqual(result['status'], 'blocked')
                self.assertEqual(result['verified_subtotal_credits'], 40)
                self.responses['2'] = old


if __name__ == '__main__':
    unittest.main()
