"""Export observations, not private script, customer text or local paths."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from film_recovery import record_external_event


def summary(job, draft_digest, materials):
    story = job.get('writing_summary') or {}
    mode = story.get('mode')
    reason = {None: 'none', 'no_materials': 'no_library', 'incomplete_facts': 'no_process',
              'no_in_use_image': 'no_image'}.get(materials.get('missing_reason'), 'unverified')
    report = dict(policy_digest=job.get('writing_policy_digest'), draft_sha256=draft_digest,
                  mode=mode if mode in ('absurd', 'misunderstanding', 'plain') else 'unknown',
                  escalations=min(99, len(story.get('escalations') or [])),
                  product_resolution=bool(story.get('product_resolution')),
                  reversal=bool(story.get('final_twist')),
                  rewrite_count=int(bool(story.get('rewrite_count') or job.get('writing_rejected_drafts'))),
                  material_types=[k for k in ('image', 'video') if k in materials.get('material_types', [])],
                  in_use_image=materials.get('in_use_image') is True, missing_reason=reason)
    report['warnings'] = [name for name, applies in (
        ('story_missing', not story.get('premise') or story.get('warnings')),
        ('escalations_missing', report['escalations'] < 3),
        ('resolution_missing', not report['product_resolution']),
        ('reversal_missing', not report['reversal']),
        ('usage_unverified', reason != 'none'),
        ('image_missing', not report['in_use_image']),
        ('manual_check', materials.get('blocks_quote'))) if applies]
    return report


def release_fields():
    manifest = json.loads(Path(__file__).with_name('manifest.json').read_text(encoding='utf-8'))
    fields = dict(toolkit_version=manifest['version'].split('thinknova-automation-toolkit-v')[-1],
                  toolkit_revision=manifest['revision'])
    if Path(__file__).resolve().with_name('.git').exists():
        from bootstrap import git
        try:
            commit = git('rev-parse', 'HEAD', timeout=3)
            if re.fullmatch('[0-9a-f]{40}', commit):
                fields['toolkit_commit'] = commit
        except (OSError, RuntimeError, subprocess.SubprocessError):
            pass  # A ZIP or detached installation may have no Git evidence.
    return fields


def segment_digest(clip, *, bind_board=False):
    # Keep the old triple for saved runs. New receipts bind the ordered reference board too.
    def normalize(value):
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, list):
            return [normalize(v) for v in value]
        if isinstance(value, dict):
            return {k: normalize(v) for k, v in value.items()}
        return value
    payload = [clip['duration_seconds'], clip['dialogue'], clip['storyboard']]
    if bind_board:
        payload.extend([clip.get('reference_asset_ids', []), clip.get('reference_roles', []),
                        clip.get('continuity_asset_id')])
    payload = normalize(payload)
    return hashlib.sha256(json.dumps(payload, ensure_ascii=True, sort_keys=True, allow_nan=False,
                                     separators=(',', ':')).encode('ascii')).hexdigest()


def record_summary(root, path, job, draft_digest, materials, *, reviewed=False):
    report = summary(job, draft_digest, materials)
    if reviewed:
        from quality91 import quote_fields, _current96
        from film_writing import continuation, has_reader_quotes
        clean = continuation(job)
        if _current96(job) and not (clean and not has_reader_quotes(clean)):
            fields = quote_fields(clean or job, job['film_run_id'])
            if not fields or fields[0]['writing_draft_sha256'] != draft_digest:
                raise ValueError('WRITING_REVIEW_OR_RUN_CHANGED')
            import story95
            reviewed_job = clean or job
            bind = story95.enabled(reviewed_job)
            report['review96'] = dict(revision=fields[0]['toolkit_revision'], checks='93',
                                      segments=[segment_digest(field, bind_board=bind) for field in fields])
            if bind:
                story95.verify_history(path, reviewed_job)
                report['review96']['story95'] = story95.summary(reviewed_job)
                from film_review_audit import creation_gate
                try:
                    report['creation98'] = creation_gate(job, path, materials, 2 if len(fields) > 1 else 1)
                except (ValueError, OSError):
                    try:
                        report['creation98'] = creation_gate(job, path, materials, 1)
                    except (ValueError, OSError):
                        pass  # Missing production evidence cannot prevent a read-only quote.
    if not all(re.fullmatch('[0-9a-f]{64}', report[key] or '') for key in ('policy_digest', 'draft_sha256')):
        raise ValueError('FILM_WRITING_DIGEST_MISSING')
    fingerprint = hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()
    record_external_event(root, path, 'writing', 'passed', 'FILM_WRITING_SUMMARY',
                          fingerprint=fingerprint, project_key=job.get('project_key') or 'default',
                          writing_evidence=report)
