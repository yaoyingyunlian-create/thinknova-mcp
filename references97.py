"""Use the same scoped capability snapshot for planning and independent review."""
from draft_recovery97 import read, recoverable
from story95 import allocate_references


def plan_for_writing(path, job):
    file = path.with_name('.' + path.name + '.rule-check.json')
    project = job.get('project_key') or 'default'
    source = read(file) if file.is_file() else job.get('content_rules') or {}
    if 'video_reference_capabilities' not in source:
        return job  # Historical, already bound boards retain their original validator.
    rules = source.get('snapshot', source)
    if ((rules.get('project_key') or 'default') != project
            or source.get('run_id', source.get('film_run_id')) != job.get('film_run_id')
            or rules.get('writing_policy_digest') != job.get('writing_policy_digest')):
        raise ValueError('WRITING_POLICY_SNAPSHOT_MISMATCH')
    if not recoverable(path, job):
        raise ValueError('FILM_SNAPSHOT_RECOVERY_ONLY: verify the original run and receipts')
    from film_boards import discover
    return allocate_references(discover(job)[0], source)


def summary(job):
    refs = job.get('story95_references') or {}
    caps = refs.get('video_reference_capabilities') or {}
    return dict(supported_reference_count=caps.get('supported_reference_count'),
                final_quote_required=True,
                segments=[dict(segment=i, count=len(c.get('reference_asset_ids') or []),
                               roles=c.get('reference_roles') or [])
                          for i, c in enumerate(job.get('segments') or job.get('clips') or [], 1)])
