"""Local closing-card contracts; no generation or remote review."""
import unittest

import quality91 as q
from test_quality91 import draft


class Closing94Tests(unittest.TestCase):
    def setUp(self):
        self.job = dict(draft(), writing_version='0.2', writing_policy_revision='92',
                        writing_checks_revision='93', writing_review_revision='96')
        self.shop = self.job['shop_profile']
        self.report = self.job['quality91_review']
        self.tail = self.report['action_evidence']['closing_lines']
        self.name = self.shop['name']
        self.service = self.shop['featured_service']
        self.card = [self.name, self.service, '淡滨尼']

    def missing(self, overlay):
        self.job['closing_overlay'] = overlay
        issues = []
        q.check_materials(self.job, self.report, issues)
        return issues

    def omit_spoken_name(self):
        self.tail[-1] = '下班后来淡滨尼修鞋。'
        self.job['segments'][-1]['dialogue'][-1]['text'] = self.tail[-1]

    def test_card_sources(self):
        self.omit_spoken_name()
        for field in ('city', 'location', 'viewer_action_spec'):
            with self.subTest(field=field):
                self.shop[field] = (dict(mode='visit', location=self.card[-1])
                                    if field == 'viewer_action_spec' else self.card[-1])
                self.assertEqual(self.missing(self.card), [])
                self.assertTrue(q._name_overlay(self.job, self.name))
                del self.shop[field]

    def test_no_inference_or_substitution(self):
        self.omit_spoken_name()
        self.shop['viewer_action_spec'] = dict(mode='message', location=self.card[-1])
        self.job['segments'][-1]['location'] = self.card[-1]
        self.assertIn('closing_overlay:', self.missing(self.card)[0])
        self.shop['city'] = self.card[-1]
        for card in (['另一家', *self.card[1:]], [self.name, '免费换鞋', self.card[2]],
                     [self.name, self.service, '淡滨尼 123 号'], self.card[::-1],
                     self.card[:2], [self.name, self.service, ''], [self.name, self.service, None]):
            with self.subTest(card=card):
                self.assertIn('closing_overlay:', self.missing(card)[0])
        self.shop['city'] = '淡滨尼\n私信预订'
        self.assertIn('closing_overlay:', self.missing([self.name, self.service, self.shop['city']])[0])

    def test_legacy_and_dialogue(self):
        for overlay in ([], self.tail[:], [self.name]):
            self.assertEqual(self.missing(overlay), [])
        self.shop['city'] = self.card[-1]
        self.assertIn('closing_overlay:', self.missing([self.name, '虚构', self.card[-1]])[0])
        self.job['writing_review_revision'] = '95'
        self.assertTrue(self.missing(self.card))
        self.job['writing_review_revision'] = '96'
        self.omit_spoken_name()
        self.assertTrue(self.missing([]))
        self.assertEqual(self.missing([self.name]), [])
        self.job['confirmed_closing_lines'] = self.card
        self.assertIn('confirmed_closing_lines', str(self.missing(self.card)))
        del self.job['confirmed_closing_lines']
        self.tail[-1] = '不是实际对白'
        self.assertIn('exact final dialogue', str(self.missing(self.card)))

    def test_context_binding(self):
        self.job['closing_overlay'] = [self.name]
        # Captured before the card extension with the original 96 writing rules.
        previous = '4054f257d908e45eadd48a527866216be69dbde98cfa63a808e7980bea931e89'
        self.assertTrue(q._context_matches(self.job, previous))
        self.shop['city'] = self.card[-1]
        digest = q.draft_sha256(self.job)
        self.job['closing_overlay'] = self.card
        self.assertNotEqual(q.draft_sha256(self.job), digest)
        self.assertFalse(q._context_matches(self.job, previous))


if __name__ == '__main__':
    unittest.main()
