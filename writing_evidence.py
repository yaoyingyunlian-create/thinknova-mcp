"""Export observations, not private script, customer text or local paths."""
import hashlib
import json
import re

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


def record_summary(root, path, job, draft_digest, materials):
    report = summary(job, draft_digest, materials)
    if not all(re.fullmatch('[0-9a-f]{64}', report[key] or '') for key in ('policy_digest', 'draft_sha256')):
        raise ValueError('FILM_WRITING_DIGEST_MISSING')
    fingerprint = hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()
    record_external_event(root, path, 'writing', 'passed', 'FILM_WRITING_SUMMARY',
                          fingerprint=fingerprint, project_key=job.get('project_key') or 'default',
                          writing_evidence=report)
