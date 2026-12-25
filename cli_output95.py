"""Console encoding only; never serialize persisted data or hash inputs here."""
import json
import sys


def utf8_stdout():
    if hasattr(sys.stdout, 'reconfigure') and sys.stdout.encoding != 'utf-8':
        sys.stdout.reconfigure(encoding='utf-8')


def emit(value):
    utf8_stdout()
    print(json.dumps(value, ensure_ascii=False, separators=(',', ':')))


def poll_hint():
    return ('仅查未完成任务，每批1–10个；按 poll_after_seconds 等待，0停止。'
            '成功且缺结果才 get_result，已有已核原片不重复取；发布前仍须实时核验。')
