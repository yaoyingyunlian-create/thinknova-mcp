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
            return evidence
    raise ValueError('FILM_FIRST_SEGMENT_REVIEW_REQUIRED: verify segment 1 before creating later segments')


def creation_gate(job, path, materials, segment):
    """Local authorization to proceed to budget checks, never permission to charge."""
    if not quality.writing95(job):
        return {}
    receipt = {}
    if quality.writing96(job):
        index = (materials or {}).get('usage_segment')
        asset = (materials or {}).get('usage_asset_id')
        clips = job.get('segments') or job.get('clips') or []
        if (not materials or materials.get('status') != 'ready' or not materials.get('in_use_image')
                or type(index) != int or not 1 <= index <= len(clips) or not asset
                or asset not in (clips[index-1].get('reference_asset_ids') or []) + [clips[index-1].get('first_frame_asset_id')]):
            raise ValueError('FILM_USAGE_EVIDENCE_REQUIRED: 全片至少一处已核验使用图 / bind one reviewed in-use image to the film')
        receipt.update(usage_segment=index, usage_asset_id=asset)
    if segment > 1:
        import hashlib
        sidecar = path.with_name('.' + path.name + '.first-review.json')
        if sidecar.exists():
            try:
                evidence = json.loads(sidecar.read_text(encoding='utf-8-sig'))
            except (ValueError, OSError):
                raise ValueError('FILM_FIRST_SEGMENT_REVIEW_REQUIRED: invalid review file') from None
            job = dict(job, first_segment_review=evidence)
        review = check_first_segment(job, path.parent)
        receipt['first_review'] = dict(task_no=review['task_no'], sha256=review['sha256'],
            observation_sha256=hashlib.sha256(review['observation'].strip().encode('utf-8')).hexdigest())
    return receipt


def audience_context(job):
    """Only disclose what a viewer would see and hear, never the review answers."""
    clips = job.get('segments') or job.get('clips')
    if not isinstance(clips, list) or not clips:
        raise ValueError('FILM_AUDIENCE_STORYBOARD_REQUIRED')
    frames = []
    for number, clip in enumerate(clips, 1):
        def require(condition):
            if not condition:
                raise ValueError(f'FILM_AUDIENCE_STORYBOARD_INVALID: segment={number}')

        require(isinstance(clip, dict))
        shots, lines = clip.get('storyboard'), clip.get('dialogue')
        require(isinstance(shots, list) and shots and isinstance(lines, list))
        used = []
        for shot in shots:
            require(isinstance(shot, dict) and isinstance(shot.get('dialogue_indexes'), list))
            require(all(isinstance(shot.get(k), str) and shot[k].strip() for k in ('framing', 'action')))
            spoken = []
            for index in shot['dialogue_indexes']:
                require(type(index) is int and 1 <= index <= len(lines))
                line = lines[index - 1]
                require(isinstance(line, dict) and all(isinstance(line.get(k), str) and line[k].strip()
                                                       for k in ('speaker', 'text')))
                spoken.append(dict(speaker=line['speaker'], text=line['text']))
                used.append(index)
            frames.append(dict(framing=shot['framing'], action=shot['action'], dialogue=spoken))
        require(used == list(range(1, len(lines) + 1)))
    return dict(shots=frames)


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
               writing_checks_revision='93', writing_review_revision=(
                   '96' if original.get('writing_review_revision') == '96' else '95'))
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
