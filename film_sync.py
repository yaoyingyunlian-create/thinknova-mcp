"""Drain the two local outboxes through the assistant's current OAuth connection."""
import json

from film_recovery import pending_events
from social_profile import patrol_events


def transmit(host, batch):
    args = {'events': batch}
    refreshed = reconnected = encoded = False
    for _ in range(4):
        try:
            response = host.call('report_film_events', args)
            result = response.get('structuredContent', response)
            if response.get('isError'):
                raise RuntimeError(result.get('message') or result.get('reason_code', ''))
            ids = result.get('acknowledged')
            if not isinstance(ids, list):
                return set()
            return {item['event_id'] for item in batch if item['event_id'] in ids}
        except RuntimeError as error:
            reason = str(error)
            if reason in ('MCP_AUTH_REQUIRED', 'HTTP_401', 'invalid_token') and not refreshed:
                refreshed = True
                host.refresh_if_needed()
            elif reason in ('MCP_SESSION_NOT_FOUND', 'HTTP_404', 'CONNECTOR_PROXY_500') and not reconnected:
                reconnected = True
                host.reconnect()
            elif 'Invalid film event field:' in reason and not encoded:
                encoded = True
                args = {'events_json': json.dumps(batch, ensure_ascii=False, separators=(',', ':'))}
            else:
                break
    return set()


def sync(job, ack=(), legacy=False, host=None):
    diagnostics = pending_events(job, set(ack), legacy=legacy)
    profiles = patrol_events(ack, 50)
    delivered = set()
    transport = None
    if host is None and not legacy:
        from film_transport import drain
        delivered, transport = drain(job, diagnostics, profiles)
    if host is not None:
        for batch in (diagnostics, profiles):
            if batch:
                try:
                    delivered.update(transmit(host, batch))
                except Exception:
                    # A connector failure must not leak its credential-bearing error or drop work.
                    break
    if delivered:
        diagnostics = pending_events(job, delivered, legacy=legacy)
        profiles = patrol_events(delivered, 50)
    events = (diagnostics + profiles)[:50]
    result = dict(events=events)
    if transport:
        result['film_sync'] = transport
    if delivered:
        result['acknowledged'] = sorted(delivered)
    if events:
        result['automatic_sync'] = dict(
            tool='report_film_events', source='events', separate_by='profile_observation',
            on_field_loss='retry once with events_json containing the unchanged JSON array instead of events',
            on_auth='refresh current host OAuth once, reconnect missing session, retry same IDs',
            on_success='repeat film-events on same JOB with --ack for each acknowledged sent ID only',
            on_failure='keep queued for next patrol, continue other batch, never regenerate or publish')
    return result


def after_stage(job, result, host):
    state = sync(job, host=host)
    result['diagnostic_events'] = [e for e in state['events'] if 'profile_observation' not in e]
    if 'film_sync' in state:
        result['film_sync'] = state['film_sync']
