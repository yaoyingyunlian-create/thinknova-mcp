"""Project-local production review and successful delivery history."""
from datetime import date
import hashlib
import json
from pathlib import Path
import unicodedata

from automation import atomic
from local_state import state_lock
from quality_policy import experimental_store, silence91


def normalize(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', value).casefold() if c.isalnum())


def review(job_path, job, version, report=None, delivered=False):
    project = job.get('project_key')
    if not project and job.get('writing_version') == '0.2':
        project = '__workspace_default__'
    if not isinstance(project, str) or not project.strip():
        return {'status': 'project_unknown'}
    workspace = next((p for p in job_path.resolve().parents if (p / '.thinknova-toolkit.json').is_file()), None)
    if workspace is None:
        return {'status': 'workspace_unknown'}
    key = hashlib.sha256(project.encode()).hexdigest()
    path = workspace / '.thinknova' / 'creative-review' / (key + '.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    rule_files = ['AGENTS.md', 'AGENTS.local.md', 'video-content-rules.md']
    extra = job.get('local_rule_files', [])
    if not isinstance(extra, list):
        raise ValueError('FILM_CREATIVE_RULE_PATH_INVALID')
    for name in extra:
        if not isinstance(name, str) or not name.strip():
            raise ValueError('FILM_CREATIVE_RULE_PATH_INVALID')
        file = (workspace / name).resolve()
        if workspace not in file.parents or file.suffix.lower() not in ('.txt', '.md', '.json'):
            raise ValueError('FILM_CREATIVE_RULE_PATH_INVALID')
        relative = file.relative_to(workspace).as_posix()
        if relative not in rule_files:
            rule_files.append(relative)
    hints = []
    patterns = {'scene': ('固定场景', '只能在', '只在店内', 'same location'),
                'cast': ('固定人物', '同一组人物', '固定造型', 'same cast'),
                'shot': ('固定构图', '固定景别', '不露脸', 'fixed framing'),
                'story': ('固定套路', '顾客问', 'same story', '三个剧情节点', '三個劇情節點',
                          '由画面推进', '由畫面推進', 'three story nodes', 'advance through visuals'),
                'brand_or_site': ('no logos', 'mood only', 'not an actual venue')}
    snapshots = {}
    signature = [str(date.today()), version, job.get('rules_version'), project]
    for name in rule_files:
        file = workspace / name
        content = file.read_bytes() if file.is_file() else None
        signature.append(hashlib.sha256(content).hexdigest() if content is not None else None)
        if content:
            snapshots[name] = content.decode('utf-8-sig')
            for number, line in enumerate(snapshots[name].splitlines(), 1):
                for kind, terms in patterns.items():
                    if any(term in line.casefold() for term in terms):
                        hints.append(dict(file=name, line=number, category=kind, original=line,
                                          provenance='unverified'))
    fingerprint = hashlib.sha256(json.dumps(signature, ensure_ascii=False).encode()).hexdigest()
    record = job.get('creative_record')
    if record is not None:
        same_scene = silence91(job) and job.get('film_form') == 'genre'
        counts = range(5, 8) if experimental_store(job) else (3, 4) if job.get('writing_version') == '0.2' else (3,)
        if (not isinstance(record, dict) or not isinstance(record.get('locations'), list)
                or len(record['locations']) not in counts or any(not isinstance(s, str) or not normalize(s)
                for s in [*record['locations'], *(record.get(k) for k in ('work_id', 'customer_type', 'opening_line'))])
                or (job.get('writing_version') != '0.2' and not same_scene and len({normalize(s) for s in record['locations']}) != 3)):
            raise ValueError('FILM_CREATIVE_RECORD_INVALID')
        try:
            date.fromisoformat(record['date'])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError('FILM_CREATIVE_DATE_INVALID') from exc
        record = {k: record[k] for k in ('date','work_id','locations','customer_type','opening_line')}
    with state_lock(path):
        state = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        history = state.get('history', [])
        update_report = False
        if report is not None:
            if (not isinstance(report, dict) or report.get('fingerprint') != fingerprint
                    or not isinstance(report.get('findings'), list)):
                raise ValueError('FILM_CREATIVE_REVIEW_STALE')
            for finding in report['findings']:
                required = ('field', 'original', 'proposed', 'source', 'decision')
                if (not isinstance(finding, dict) or
                        any(not isinstance(finding.get(k), str) or not finding[k].strip() for k in required)
                        or not isinstance(finding.get('evidence'), list)):
                    raise ValueError('FILM_CREATIVE_FINDING_INVALID')
                if finding['decision'] == 'auto_adjust':
                    # Store a proposal only. The assistant verifies both independent records
                    # and performs a version-checked write through the original rule owner.
                    if (finding['field'] not in ('scene', 'cast', 'shot', 'story')
                            or finding['source'] not in ('legacy_default', 'ai_summary')
                            or any(not isinstance(e, str) or not e.strip() for e in finding['evidence'])
                            or len(set(finding['evidence'])) < 2):
                        raise ValueError('FILM_CREATIVE_EVIDENCE_REQUIRED')
            for name, expected in zip(rule_files, signature[4:]):
                file = workspace / name
                current = hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else None
                if current != expected:
                    raise ValueError('FILM_CREATIVE_REVIEW_STALE')
            audit = path.parent / key / (fingerprint + '.json')
            current = state.get('fingerprint') == fingerprint
            encoded = json.dumps(report, sort_keys=True)
            if current and json.dumps(state.get('report'), sort_keys=True) != encoded:
                raise ValueError('FILM_CREATIVE_REPORT_CONFLICT')
            if audit.exists():
                archived = json.loads(audit.read_text(encoding='utf-8'))
                if json.dumps(archived.get('report'), sort_keys=True) != encoded:
                    raise ValueError('FILM_CREATIVE_REPORT_CONFLICT')
            else:
                atomic(audit, dict(project_key=project, signature=signature, before=snapshots, report=report))
            if not current:
                state.update(fingerprint=fingerprint, report=report)
                update_report = True
        repeats = []
        if record and record['work_id'] not in state.get('delivered_ids', []):
            for past in history:
                if past['work_id'] == record['work_id']:
                    continue
                for field in ('locations', 'customer_type', 'opening_line'):
                    old, new = past[field], record[field]
                    if field == 'locations':
                        old, new = old[0], new[0]
                    if normalize(old) == normalize(new):
                        repeats.append({'field':field, 'work_id':past['work_id']})
        if delivered and record and record['work_id'] not in state.get('delivered_ids', []):
            state.setdefault('delivered_ids', []).append(record['work_id'])
            saved = dict(record, status='delivered')
            if job.get('writing_policy_revision') == '92':
                saved['premise'] = (job.get('writing_summary') or {}).get('premise', '')
            if job.get('writing_version') == '0.2':
                choice = job['writing_choice']
                saved.update(card_id=job['selected_card_id'], opening_type=job['opening_type'],
                             story_structure=job['story_structure'], grid=choice['grid'],
                             scene=choice['scene'], opening_image=choice['opening_image'],
                             audience=choice.get('audience'), pain=choice.get('pain'))
            history = sorted([*history, saved], key=lambda row: row['date'])[-7:]
            state['history'] = history
            atomic(path, state)
        elif update_report:
            atomic(path, state)
        return {'status':'checked' if state.get('fingerprint') == fingerprint else 'review_due',
                'fingerprint':fingerprint, 'recent_deliveries':history, 'repeated':repeats,
                'local_candidates': hints if state.get('fingerprint') != fingerprint else [],
                'record_status':'provided' if record else 'unknown',
                'conflicts': [finding for finding in ((state.get('report') or {}).get('findings', [])
                              if state.get('fingerprint') == fingerprint else [])
                              if finding.get('decision') in ('conflict', 'pause_quote')]}
