"""Read an old store draft without changing its identity, quote or review receipts."""
import argparse
import copy
import json
from pathlib import Path

import quality91 as quality
from file_integrity import sha256


def check_first_segment(job, base):
    if not quality.writing95(job):
        return
    evidence = job.get('first_segment_review')
    if (isinstance(evidence, dict) and evidence.get('film_run_id') == job.get('film_run_id')
            and evidence.get('draft_sha256') == quality.draft_sha256(job)
            and type(evidence.get('segment')) is int and evidence['segment'] == 1 and evidence.get('status') == 'pass'
            and all(isinstance(evidence.get(k), str) and evidence[k].strip()
                    for k in ('film_run_id', 'task_no', 'file', 'observation'))):
        path = base / evidence['file']
        clips = job.get('clips') or job.get('segments') or []
        clip = clips[0] if isinstance(clips, list) and clips and isinstance(clips[0], dict) else {}
        if (all(clip.get(key, evidence['task_no']) == evidence['task_no'] for key in ('task_no', 'task_id'))
                and (not clip.get('file') or (base / clip['file']).resolve() == path.resolve())
                and path.is_file() and path.stat().st_size and sha256(path) == evidence.get('sha256')):
            return
    raise ValueError('FILM_FIRST_SEGMENT_REVIEW_REQUIRED: verify segment 1 before requesting another quote')


def audit(original, review=None):
    job = copy.deepcopy(original)
    versions = ('quality_policy_revision', 'writing_policy_revision', 'writing_checks_revision',
                'writing_review_revision')
    result = dict(original={key: job.get(key) for key in versions}, read_only=True,
                  creates_task=False, reserves_credits=False, allow_publish=False, allow_quote=False)
    try:
        state = quality.review_status(copy.deepcopy(job))
        result['original_check'] = {k: state[k] for k in ('status', 'error', 'missing_fields', 'writing_fixes') if k in state}
    except (ValueError, TypeError, IndexError, KeyError, AttributeError) as exc:
        result['original_check'] = dict(status='unverified', reason=str(exc))
    job.update(quality_policy_revision='91', writing_policy_revision='92',
               writing_checks_revision='93', writing_review_revision='95')
    if not quality.writing95(job):
        return dict(result, status='not_applicable', next_action='use_original_special_format')
    result.update(target={key: job[key] for key in versions}, draft_sha256=quality.draft_sha256(job))
    issues = []
    # Never bless a legacy attestation by replacing its digest with the new one.
    old = job.pop('quality91_review', {})
    if review is None and isinstance(old, dict) and old.get('draft_sha256') == result['draft_sha256']:
        review = old
    try:
        template = quality.review_template(job)
        result['review_template'] = template
        if not isinstance(review, dict) or review.get('draft_sha256') != result['draft_sha256']:
            issues.append('Independent review required for this draft digest.')
            review = template
        job['quality91_review'] = review
        try:
            state = quality.review_status(job)
            for key in ('missing_fields', 'writing_fixes'):
                issues.extend(state.get(key, []))
            if state['status'] != 'ready':
                issues.append(state.get('error') or state['status'])
        except ValueError as exc:
            issues.append(str(exc))
        quality.check_writing_evidence(job, review, issues)
    except (ValueError, TypeError, IndexError, KeyError, AttributeError) as exc:
        issues.append('Incomplete draft or evidence: ' + str(exc))
    return dict(result, status='review_required' if issues else 'audit_passed',
                issues=list(dict.fromkeys(map(str, issues))), semantic_understanding_verified=False)


def main(argv):
    parser = argparse.ArgumentParser(prog='film-review-audit')
    parser.add_argument('job', type=Path)
    parser.add_argument('--review', type=Path)
    args = parser.parse_args(argv)
    def read(path):
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        if not isinstance(data, dict):
            raise ValueError('FILM_AUDIT_OBJECT_REQUIRED')
        return data
    result = audit(read(args.job), read(args.review) if args.review else None)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['status'] == 'audit_passed' else 2
