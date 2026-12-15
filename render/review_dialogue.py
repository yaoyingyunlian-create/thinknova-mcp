"""Local review of isolated gaps. Never persist inferred words as ASR."""
import json
import math
import sys
from pathlib import Path


def gaps(report, clip):
    rows = report.get('lines', [])
    if (report.get('status') != 'reported' or report.get('out_of_order')
            or not report.get('task_id') or not report.get('source_sha256') or not report.get('script_sha256')):
        return []
    missing = [i for i, row in enumerate(rows) if row.get('status') != 'located']
    if not missing or any(not 0 < i < len(rows) - 1 or i + 1 in missing
                          or rows[i]['status'] != 'unmatched' for i in missing):
        return []
    start, end = report['applied_cut']
    cursor = start
    for i, row in enumerate(rows):
        if row.get('line') != i + 1 or row.get('issues'):
            return []
        if i in missing:
            continue
        a, b = row.get('source_start'), row.get('source_end')
        if (not all(type(v) in (int, float) and math.isfinite(v) for v in (a, b))
                or not cursor <= a < b <= end):
            return []
        cursor = b
    result = []
    for index in missing:
        left, right = rows[index - 1]['source_end'], rows[index + 1]['source_start']
        if right - left < 0.25:
            return []
        result.append(dict(clip=clip, line=index + 1, task_no=report['task_id'], text=rows[index]['text'],
                           source_sha256=report['source_sha256'], script_sha256=report['script_sha256'],
                           candidate_source_seconds=[left, right]))
    return result


def gap(report, clip):
    items = gaps(report, clip)
    return items[0] if len(items) == 1 else None


def pending_items(result):
    if 'dialogue_reviews' in result:
        return result['dialogue_reviews']
    return [result['dialogue_review']] if result.get('dialogue_review') else []


def read_reviews(path, items):
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding='utf-8'))
    reviews = data if isinstance(data, list) else [data]
    seen = []
    for review in reviews:
        item = review.get('gap') if isinstance(review, dict) else None
        if item not in items or item in seen:
            raise ValueError('FILM_DIALOGUE_REVIEW_MISMATCH')
        confirmed_cue(item, review)
        seen.append(item)
    return reviews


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
    items = pending_items(record['result'])
    if not items or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit('Interactive human review required')
    path = receipt.with_name('dialogue-review.json')
    reviews = read_reviews(path, items)
    for item in items:
        if any(r['gap'] == item for r in reviews):
            continue
        print(json.dumps(item, ensure_ascii=False, indent=2))
        if input('Listen to the ORIGINAL clip. Type YES only if the exact line is spoken: ') != 'YES':
            print('Not confirmed. Resume with this same receipt.')
            continue
        review = dict(gap=item, confirmed=True, source_start=float(input('Original start (s): ')),
                      source_end=float(input('Original end (s): ')))
        confirmed_cue(item, review)
        reviews.append(review)
        atomic(path, reviews if len(items) > 1 else review)
    if len(reviews) < len(items):
        raise SystemExit('Review incomplete. The preview is not deliverable.')
    print('Run film --recheck on the original job.')


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
