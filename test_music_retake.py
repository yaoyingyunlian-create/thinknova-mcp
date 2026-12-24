import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from music_brand import creation_route


class MusicRetakeTest(unittest.TestCase):
    def setUp(self):
        self.advice = dict(attempt_number=3, previous_tasks=2, charged_credits=43,
                           refunded_credits=17, pending_credits=60, private='secret')
        self.quote = dict(film_form='music_brand', quote_id='secret', client_request_id='secret',
                          estimated_credits=60, music_retake_advice=self.advice)

    def check_route(self, route):
        before = deepcopy(self.quote)
        with redirect_stderr(io.StringIO()) as err, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(creation_route(self.quote), route)
        self.assertEqual(self.quote, before)
        self.assertEqual(out.getvalue(), '')
        self.assertNotIn('secret', err.getvalue())
        self.assertNotIn('thinknova-quoted-video:', err.getvalue())
        return err.getvalue()

    def test_routes(self):
        notice = self.check_route('quote_id_only')
        for text in ('第3次', '先换拍法', 'Change the shot first', 'charged 43', 'refunded 17', 'pending 60'):
            self.assertIn(text, notice)
        self.quote.pop('quote_id')
        self.assertEqual(self.check_route('requote_same_request'), notice)
        self.quote['legacy_creation'] = dict(tool='animate_image', maximum_credits=60,
            expires_at='2099-01-01T00:00:00Z', arguments=dict(client_request_id='secret',
            prompt='thinknova-quoted-video:' + 'b' * 48))
        self.assertEqual(self.check_route('legacy_creation.arguments'), notice)

    def test_silent(self):
        for bad in (None, [], {}, dict(self.advice, charged_credits=True),
                    dict(self.advice, previous_tasks=1), dict(self.advice, pending_credits=-1),
                    dict(self.advice, refunded_credits='secret'), dict(self.advice, attempt_number=2, previous_tasks=1)):
            self.quote['music_retake_advice'] = bad
            self.assertEqual(self.check_route('quote_id_only'), '')
        self.quote.update(film_form='shop', music_retake_advice=self.advice)
        self.assertEqual(self.check_route('quote_id_only'), '')


if __name__ == '__main__':
    unittest.main()
