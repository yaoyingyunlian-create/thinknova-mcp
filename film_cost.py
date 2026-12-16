"""Local, append-only film measurements. Never infer billing from command output."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from local_state import LocalStateBusy, state_lock


COMMANDS = {
    '安装': 'install init verify doctor maintenance update get-toolkit',
    '资料': 'prepare-reference film-inventory film-index film-handoff film-resume get-content-rules get-project list-assets upload-asset',
    '编剧': 'film-writing film-topics write-script',
    '审稿': 'film-preflight film-review-context film-review-template editorial-confirmation validate-week film-rule-check',
    '生成': 'generate create-task submit-task film-replacement daily-film run-day',
    '等待': 'wait poll get-task get-tasks-status get-result task-status film-wait',
    '拼片': 'film assemble render',
    '质检': 'quality-check qc shot-review publication-preflight film-events',
}
STAGES = {cmd: stage for stage, names in COMMANDS.items() for cmd in names.split()}
FIELDS = ('calls', 'polls', 'output_bytes', 'retries', 'elapsed_ms', 'failures',
          'actual_credits', 'codex_requests', 'codex_tokens')
QUOTAS = ('quota_5h_before', 'quota_5h_after', 'quota_week_before', 'quota_week_after')
UNKNOWN = '未知'


def _append(path, event):
    event['timestamp'] = datetime.now(timezone.utc).isoformat()
    line = json.dumps(event, ensure_ascii=False, allow_nan=False) + '\n'
    path.parent.mkdir(parents=True, exist_ok=True)
    with state_lock(path):
        with path.open('a', encoding='utf-8', newline='\n') as stream:
            stream.write(line)


def record(path: Path, command: str, elapsed_ms: int, output_bytes: int, exit_code: int) -> bool:
    """Best effort; a metrics failure must not turn a successful job into a retry."""
    name = command.strip().partition(' ')[0].replace('_', '-')
    if name == 'film-cost-report':
        return False
    stage = STAGES.get(name, '未分类')
    try:
        _append(path, dict(stage=stage, command=name if name in STAGES else 'other',
                           calls=1, polls=int(stage == '等待' and name != 'wait'),
                           elapsed_ms=elapsed_ms, output_bytes=output_bytes,
                           exit_code=exit_code, failures=int(exit_code != 0)))
    except (OSError, LocalStateBusy, ValueError, TypeError):
        return False
    return True


def _valid(key, value):
    if key in QUOTAS:
        return type(value) in (float, int) and 0 <= value <= 100
    return type(value) is int and value >= 0


def report(path):
    rows = {name: {} for name in COMMANDS}
    total = {}
    quota = dict.fromkeys(QUOTAS, UNKNOWN)
    invalid = 0
    if path.exists():
        with state_lock(path), path.open('rb') as stream:
            for line in stream:
                try:
                    event = json.loads(line.decode('utf-8'))
                    stage = event.get('stage')
                    values = {k: event[k] for k in FIELDS if k in event}
                    limits = {k: event[k] for k in QUOTAS if k in event}
                    if (not values and not limits or
                            values and stage not in (*COMMANDS, '未分类') or
                            any(not _valid(k, v) for k, v in {**values, **limits}.items())):
                        raise ValueError
                except (ValueError, AttributeError):
                    invalid += 1
                    continue
                quota.update(limits)
                if values:
                    row = rows.setdefault(stage, {})
                    for key, value in values.items():
                        row[key] = row.get(key, 0) + value
                        total[key] = total.get(key, 0) + value
    for row in [*rows.values(), total]:
        for key in FIELDS:
            row.setdefault(key, UNKNOWN)
    used = {}
    for window in ('5h', 'week'):
        before, after = (quota[f'quota_{window}_{side}'] for side in ('before', 'after'))
        used[window] = (round(before - after, 4) if UNKNOWN not in (before, after)
                        and before >= after else UNKNOWN)
    return dict(stages=rows, total=total, quota_remaining_pct=quota, used_percentage_points=used, invalid_lines=invalid,
                note='仅汇总已记录值，缺项未知；调用不等于 Codex 请求，失败不等于重试。额度为最近手填剩余百分比。')


def main(argv) -> int:
    parser = argparse.ArgumentParser(prog='film-cost-report', description='查看日志或追加实测增量，不重复填已自动记录的调用。')
    parser.add_argument('--log', type=Path, default=Path.cwd() / 'film-cost.jsonl')
    parser.add_argument('--stage', choices=COMMANDS)
    for key in FIELDS:
        parser.add_argument('--' + key.replace('_', '-'), type=int)
    for key in QUOTAS:
        parser.add_argument('--' + key.replace('_', '-'), type=float, help='剩余额度百分比 0-100')
    args = parser.parse_args(argv)
    data = {k: v for k, v in vars(args).items() if k in FIELDS + QUOTAS and v is not None}
    if any(not _valid(k, v) for k, v in data.items()):
        parser.error('指标必须非负，额度为 0-100')
    if bool(args.stage) != bool(data.keys() & set(FIELDS)):
        parser.error('补录必须同时指定 --stage 和至少一项实测指标')
    try:
        if data:
            _append(args.log, dict(data, stage=args.stage, manual=True))
        print(json.dumps(report(args.log), ensure_ascii=False))
    except (OSError, LocalStateBusy) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
