"""Local review of a single bounded gap. Never persist inferred words as ASR."""
import json
import math
import sys
from pathlib import Path


def gap(report, clip):
    rows = report.get('lines', [])
    if (report.get('status') != 'reported' or report.get('out_of_order')
            or not report.get('task_id') or not report.get('source_sha256') or not report.get('script_sha256')):
        return None
    missing = [i for i, row in enumerate(rows) if row.get('status') != 'located']
    if len(missing) != 1 or not 0 < missing[0] < len(rows) - 1:
        return None
    index = missing[0]
    if rows[index]['status'] != 'unmatched':
        return None
    start, end = report['applied_cut']
    cursor = start
    for i, row in enumerate(rows):
        if row.get('line') != i + 1 or row.get('issues'):
            return None
        if i == index:
            continue
        a, b = row.get('source_start'), row.get('source_end')
        if (not all(type(v) in (int, float) and math.isfinite(v) for v in (a, b))
                or not cursor <= a < b <= end):
            return None
        cursor = b
    left, right = rows[index - 1]['source_end'], rows[index + 1]['source_start']
    if right - left < 0.25:
        return None
    return dict(clip=clip, line=index + 1, task_no=report['task_id'], text=rows[index]['text'],
                source_sha256=report['source_sha256'], script_sha256=report['script_sha256'],
                candidate_source_seconds=[left, right])


def confirmed_cue(item, review):
    if not isinstance(review, dict) or review.get('gap') != item or review.get('confirmed') is not True:
        raise ValueError('FILM_DIALOGUE_REVIEW_MISMATCH')
    left, right = item['candidate_source_seconds']
    a, b = review.get('source_start'), review.get('source_end')
    if (not all(type(v) in (int, float) and math.isfinite(v) for v in (a, b))
            or not left <= a < b <= right):
        raise ValueError('FILM_DIALOGUE_REVIEW_TIME_INVALID')
    return a, b


def main(receipt):
    from render.assemble import pending_media
    from automation import atomic
    record, _, _ = pending_media(str(receipt))
    item = record['result'].get('dialogue_review')
    if not item or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit('Interactive human review required')
    print(json.dumps(item, ensure_ascii=False, indent=2))
    if input('Listen to the ORIGINAL clip. Type YES only if the exact line is spoken: ') != 'YES':
        raise SystemExit('Not confirmed')
    review = dict(gap=item, confirmed=True, source_start=float(input('Original start (s): ')),
                  source_end=float(input('Original end (s): ')))
    confirmed_cue(item, review)
    atomic(receipt.with_name('dialogue-review.json'), review)
    print('Run film --recheck on the original job.')


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
