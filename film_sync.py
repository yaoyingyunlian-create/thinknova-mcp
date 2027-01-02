"""Drain the two local outboxes through the assistant's current OAuth connection."""
import json
from contextlib import nullcontext
from pathlib import Path

from local_state import state_lock
from film_transport import drain, problem, workspace_key

from film_recovery import pending_events
from social_profile import patrol_events


def transmit(host, batch):
    args = {'events': json.loads(json.dumps(batch))}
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


def sync(job, ack=(), legacy=False, host=None, *, profiles_only=False):
    # Lock before reading the outboxes and hold through local acknowledgement.
    try:
        with sender_lock():
            return _sync(job, ack, legacy, host, profiles_only)
    except Exception as exc:
        return dict(events=[], film_sync=problem(exc, 'queue'))


def sender_lock():
    if not (Path.cwd()/'.thinknova-toolkit.json').is_file():
        return nullcontext()
    directory = Path.home()/'.thinknova'/'film-sync'
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    return state_lock(directory/(workspace_key()+'.sender'), timeout=0.1)


def _sync(job, ack, legacy, host, profiles_only):
    diagnostics = pending_events(job, set(ack), legacy=legacy) if job is not None else []
    profile_error = None
    try:
        profiles = patrol_events(ack, 50)
    except Exception as exc:
        profiles = []
        profile_error = problem(exc, 'profile_queue')
    delivered = set()
    transport = None
    native_profiles = set()
    if host is not None:
        for batch in (diagnostics, profiles):
            if batch:
                try:
                    if batch is profiles and profiles_only:
                        from social_profile import transmit_profiles
                        native_profiles = transmit_profiles(host, profiles)
                        delivered.update(native_profiles)
                    else:
                        delivered.update(transmit(host, batch))
                except Exception:
                    # A connector failure must not leak its credential-bearing error or drop work.
                    break
    if not legacy and (host is None or (Path.cwd()/'.thinknova-toolkit.json').is_file()):
        remaining = [e for e in diagnostics if e['event_id'] not in delivered]
        observations = [e for e in profiles if e['event_id'] not in delivered]
        options = {'profiles_only': True} if profiles_only else {}
        ids, transport = drain(job, remaining, observations, **options)
        delivered.update(ids)
        if host is not None and transport['status'] == 'bind_via_current_oauth':
            try:
                response = host.call('report_film_events', dict(transport['arguments']))
                if not response.get('isError') and response.get('structuredContent',response).get('sync_bound') is True:
                    ids, transport = drain(job, [e for e in remaining if e['event_id'] not in delivered],
                                           [e for e in observations if e['event_id'] not in delivered], **options)
                    delivered.update(ids)
            except Exception:
                pass
    if profiles_only and transport and transport.get('status') == 'bind_via_current_oauth':
        transport['then'] = 'repeat social-profile sync'
    if delivered:
        if job is not None:
            diagnostics = pending_events(job, delivered, legacy=legacy)
        if not profile_error:
            profiles = patrol_events(delivered, 50)
    if profile_error:
        if not transport or transport['status'] in ('connected', 'idle'):
            transport = profile_error
        else:
            transport['profile_error'] = profile_error['reason_code']
    events = (diagnostics + profiles)[:50]
    result = dict(events=events)
    if profiles_only:
        result['native_acknowledged'] = sorted(native_profiles)
    if transport:
        transport['remaining_current'] = len(diagnostics)
        transport['remaining_profiles'] = None if profile_error else len(profiles)
        if transport['status'] == 'idle' and delivered:
            transport['status'] = 'connected'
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
