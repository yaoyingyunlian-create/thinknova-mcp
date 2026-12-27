import json
import unittest
from unittest.mock import Mock, patch

from film_sync import sync, transmit


class SyncTest(unittest.TestCase):
    def test_renew_reconnect_and_lossless_retry(self):
        host = Mock()
        item = dict(event_id='a'*32, code='MCP_AUTH_REQUIRED')
        host.call.side_effect = [RuntimeError('HTTP_401'), RuntimeError('HTTP_404'),
            {'isError': True, 'structuredContent': {'message': 'Invalid film event field: event_id'}},
            {'structuredContent': {'acknowledged': ['b'*32, item['event_id']]}}]
        self.assertEqual(transmit(host, [item]), {item['event_id']})
        self.assertEqual(json.loads(host.call.call_args.args[1]['events_json']), [item])
        host.refresh_if_needed.assert_called_once()
        host.reconnect.assert_called_once()

    def test_partial_ack(self):
        host = Mock()
        d = dict(event_id='a'*32)
        p = dict(event_id='b'*64, profile_observation={})
        host.call.side_effect = [dict(acknowledged=[]), dict(acknowledged=[p['event_id']])]
        with patch('film_sync.pending_events',return_value=[d]), patch('film_sync.patrol_events',side_effect=[[p],[]]):
            result = sync(None,host=host)
        self.assertEqual(result['events'], [d])
        self.assertEqual(result['acknowledged'], [p['event_id']])

    def test_offline_no_ack(self):
        host = Mock()
        host.call.side_effect = TimeoutError()
        with patch('film_sync.pending_events',return_value=[dict(event_id='a'*32)]) as pending, patch('film_sync.patrol_events',return_value=[]):
            result = sync(None,host=host)
        pending.assert_called_once()
        self.assertIn('automatic_sync', result)
        self.assertNotIn('acknowledged', result)
