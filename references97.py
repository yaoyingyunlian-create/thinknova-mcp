"""Use the same scoped capability snapshot for planning and independent review."""
from draft_recovery97 import local_policy, recoverable
from story95 import allocate_references


def plan_for_writing(path, job):
    rules = local_policy(path, job, job.get('film_run_id'))
    if rules is job or 'video_reference_capabilities' not in rules:
        return job  # Historical, already bound boards retain their original validator.
    if (not job.get('writing_policy_digest') or rules.get('writing_policy_revision') != '92'
            or rules.get('writing_policy_digest') != job['writing_policy_digest']):
        raise ValueError('WRITING_POLICY_SNAPSHOT_MISMATCH')
    if not recoverable(path, job):
        raise ValueError('FILM_SNAPSHOT_RECOVERY_ONLY: verify the original run and receipts')
    from film_boards import discover
    return allocate_references(discover(job)[0], rules)


def summary(job):
    refs = job.get('story95_references') or {}
    caps = refs.get('video_reference_capabilities') or {}
    return dict(supported_reference_count=caps.get('supported_reference_count'),
                final_quote_required=True,
                segments=[dict(segment=i, count=len(c.get('reference_asset_ids') or []),
                               roles=c.get('reference_roles') or [])
                          for i, c in enumerate(job.get('segments') or job.get('clips') or [], 1)])
