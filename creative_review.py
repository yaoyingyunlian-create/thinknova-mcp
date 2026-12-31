"""Project-local production review and successful delivery history."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import hashlib
import json
from pathlib import Path
import re
import unicodedata

from automation import atomic
from local_state import state_lock
from quality_policy import experimental_store, silence91, ordinary_fiction


def normalize(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', value).casefold() if c.isalnum())


STORY_FIELDS = ('role', 'trouble', 'place', 'resolution', 'ending')


def _story_file(job_path, project):
    if not isinstance(project, str) or not project.strip() or project != project.strip():
        raise ValueError('STORY_PROJECT_REQUIRED')
    root = next((p for p in job_path.resolve().parents if (p/'.thinknova-toolkit.json').is_file()),
                job_path.resolve().parent)
    directory = root/'.thinknova'/'creative-review'
    directory.mkdir(parents=True, exist_ok=True)
    return directory/(hashlib.sha256(project.encode()).hexdigest()+'.json')


def _story_state(path, project):
    from quality91 import sha256
    state = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    if state.setdefault('story_project', project) != project:
        raise ValueError('STORY_PROJECT_MISMATCH')
    state.setdefault('stories', [])
    for record in state['stories']:
        if record.get('project_key') != project:
            raise ValueError('STORY_PROJECT_MISMATCH')
        if record.get('record_sha256') != sha256({k:v for k,v in record.items() if k != 'record_sha256'}):
            raise ValueError('STORY_HISTORY_CHANGED')
    return state


def _meaning(value):
    return isinstance(value, str) and normalize(value) not in ('', 'none', 'unknown', '无', '未知')


def _cells(values):
    if not isinstance(values, dict) or not all(_meaning(values.get(k)) for k in STORY_FIELDS):
        raise ValueError('STORY_FIVE_FIELDS_REQUIRED: ' + ','.join(STORY_FIELDS))
    return {k: values[k] for k in STORY_FIELDS}


def shop_day(job):
    profile = job.get('shop_profile') or {}
    name = profile.get('timezone') if isinstance(profile, dict) else None
    if isinstance(name, str) and name:
        try:
            return datetime.now(ZoneInfo(name)).date()
        except (ZoneInfoNotFoundError, ValueError):
            # Windows may not have an IANA database.
            if name in ('Asia/Singapore', 'Asia/Kuala_Lumpur', 'Asia/Shanghai'):
                return datetime.now(timezone(timedelta(hours=8))).date()
    return date.today()


def _recent(rows, today=None):
    """Local calendar days, not a rolling 120 hours. Undated archives retain input order."""
    today = today or date.today()
    start = today - timedelta(days=4)
    dated, undated = [], []
    for row in rows:
        if not row.get('date'):
            undated.append(row)
            continue
        day = date.fromisoformat(row['date'])
        if day <= today:
            dated.append((day, row))
    dated.sort(key=lambda pair: pair[0])
    size = max(5, sum(day >= start for day, _ in dated))
    return (undated + [row for _, row in dated])[-size:]


def import_story_history(job_path, project, rows, *, authorization):
    """Explicit local import only. Caller verifies permission and supplies oldest first."""
    from quality91 import sha256
    if not _meaning(authorization) or not isinstance(rows, list) or not rows:
        raise ValueError('STORY_IMPORT_AUTHORIZATION_REQUIRED')
    path = _story_file(job_path, project)
    with state_lock(path):
        state = _story_state(path, project)
        known = {r['work_id']: r for r in state['stories']}
        added = []
        for row in rows:
            if (not isinstance(row, dict) or row.get('project_key') != project
                    or not _meaning(row.get('work_id')) or not _meaning(row.get('source'))):
                raise ValueError('STORY_IMPORT_SOURCE_OR_PROJECT_INVALID')
            entry = dict(work_id=row['work_id'], cells=_cells(row.get('cells')), source=row['source'],
                         authorization=authorization, status='imported', project_key=project)
            if 'date' in row:
                try:
                    entry['date'] = date.fromisoformat(row['date']).isoformat()
                except (ValueError, TypeError) as exc:
                    raise ValueError('STORY_IMPORT_DATE_INVALID') from exc
            entry['record_sha256'] = sha256(entry)
            if entry['work_id'] in known:
                if known[entry['work_id']] != entry:
                    raise ValueError('STORY_IMPORT_CONFLICT')
                continue
            added.append(entry)
            known[entry['work_id']] = entry
        state['stories'] = added + state['stories']
        atomic(path, state)
        return len(added)


def story_gate(job_path, job, *, finalize=False, verify=False):
    """Separate semantic comparison from the blind draft review. Never infer synonyms locally."""
    from quality91 import draft_sha256, sha256
    project = job.get('project_key') or '__workspace_default__'
    work = job['film_run_id']
    from quality91 import writing96
    advisory = writing96(job)
    choice, story = job['writing_choice'], job['writing_story']
    cells = dict(role=choice.get('audience'), trouble=choice.get('pain'), place=choice.get('scene'),
                 resolution=story.get('product_resolution'), ending=story.get('final_twist'))
    if advisory:
        cells = {k: v if isinstance(v, str) else '' for k, v in cells.items()}
    else:
        cells = _cells(cells)
    path = _story_file(job_path, project)
    digest = draft_sha256(job)
    with state_lock(path):
        state = _story_state(path, project)
        records = state['stories']
        existing = next((r for r in records if r['work_id'] == work), None)
        if existing and existing['status'] == 'imported':
            raise ValueError('STORY_IMPORT_CONFLICT')
        if existing and existing['draft_sha256'] == digest:
            if (existing['cells'] != cells or existing['report'] != job.get('story_review')
                    or existing['quality_sha256'] != sha256(job.get('quality91_review'))
                    or sha256(existing['context']) != existing['context_sha256']):
                raise ValueError('STORY_REPORT_CHANGED')
            return dict(status=existing['status'], history_status=existing['history_status'],
                        warnings=existing.get('warnings', []))
        if verify:
            raise ValueError('STORY_FINALIZATION_REQUIRED')
        from story95 import enabled
        candidates = [r for r in records if r['work_id'] != work]
        deliveries = [r for r in state.get('history', []) if r['work_id'] != work]
        if advisory:
            today = shop_day(job)
            candidates = _recent(candidates, today)
            deliveries = _recent(deliveries, today)
        else:
            candidates = candidates[-7:]
        past = [dict(work_id=r['work_id'], cells=r['cells']) for r in candidates]
        unknown = [r['work_id'] for r in deliveries
                   if not any(s['work_id'] == r['work_id'] for s in records)]
        status = 'unverified' if unknown or not past else 'recorded'
        context = dict(project_key=project, work_id=work, draft_sha256=digest, cells=cells, recent=past)
        binding = sha256(context)
        template = dict(context_sha256=binding, provenance='independent', reviewer='', isolated=False,
                        comparisons={r['work_id']:{k:dict(same=None, reason='') for k in STORY_FIELDS} for r in past})
        if not finalize:
            return dict(history_status=status, unverified_work_ids=unknown, context=context,
                        report_template=template if past else None)
        report = job.get('story_review')
        warnings = []
        if enabled(job):
            from story95 import _compare
            quality = job['quality91_review']
            compared, _ = _compare(job, quality, warnings)
            if quality['story95_history']['recent'] != past:
                raise ValueError('STORY95_HISTORY_CHANGED')
            if compared < len(past):
                status = 'unverified'
            if status == 'unverified':
                warnings.append(dict(code='history_unverified', work_ids=unknown))
        if past and advisory and report is None:
            warnings.append(dict(code='story_comparison_unverified'))
        elif past:
            if (not isinstance(report, dict) or report.get('context_sha256') != binding
                    or report.get('provenance') != 'independent' or report.get('isolated') is not True
                    or not _meaning(report.get('reviewer')) or not isinstance(report.get('comparisons'), dict)
                    or report['comparisons'].keys() != template['comparisons'].keys()):
                raise ValueError('STORY_INDEPENDENT_REVIEW_REQUIRED: 用最新 story_history.context 独立逐格比对')
            for old in past:
                verdict = report['comparisons'][old['work_id']]
                if not isinstance(verdict, dict) or set(verdict) != set(STORY_FIELDS):
                    raise ValueError('STORY_FIVE_VERDICTS_REQUIRED')
                matches = []
                for key, item in verdict.items():
                    if (not isinstance(item, dict) or type(item.get('same')) is not bool
                            or not _meaning(item.get('reason'))):
                        raise ValueError('STORY_VERDICT_EVIDENCE_REQUIRED: ' + key)
                    if item['same'] or (_meaning(cells[key]) and normalize(cells[key]) == normalize(old['cells'][key])):
                        matches.append(key)
                if len(matches) >= 3 or advisory and 'trouble' in matches:
                    if advisory:
                        warnings.append(dict(work_id=old['work_id'], matches=matches))
                        continue
                    rejected = state.setdefault('story_rejections', {})
                    rejected.setdefault(digest, dict(context=context, report=report, matches=matches))
                    atomic(path, state)
                    raise ValueError('STORY_REWRITE_REQUIRED: ' + old['work_id'] + ' ' + ','.join(matches))
        elif report is not None:
            raise ValueError('STORY_REVIEW_STALE')
        if not advisory and any(r['context']['work_id'] == work and r['context']['cells'] == cells
               for r in state.get('story_rejections', {}).values()):
            raise ValueError('STORY_REWRITE_REQUIRED: 已拒稿，不得仅修改审查报告')
        if existing:
            records.remove(existing)
            state.setdefault('story_archive', []).append(existing)
        records.append(dict(work_id=work, date=shop_day(job).isoformat(), status='finalized', cells=cells, draft_sha256=digest, project_key=project,
                            context=context, context_sha256=binding, history_status=status, report=report,
                            quality_sha256=sha256(job['quality91_review'])))
        if advisory:
            records[-1]['warnings'] = warnings
        records[-1]['story_receipt'] = sha256([digest, report, job['quality91_review']])
        records[-1]['record_sha256'] = sha256(records[-1])
        atomic(path, state)
        return dict(status='finalized', history_status=status, warnings=warnings)


def update_story_status(job_path, job, event):
    """Project a recorded local event onto its original finalized draft, not a later rewrite."""
    from quality91 import sha256
    if (not isinstance(job, dict) or job.get('writing_checks_revision') != '93'
            or job.get('writing_policy_revision') != '92' or not job.get('story_receipt')
            or event['run_id'] != job.get('film_run_id')
            or event.get('project_key', job.get('project_key')) != job.get('project_key')):
        return False
    stage, outcome = event['stage'], event['outcome']
    if stage == 'generation' and outcome in ('started', 'passed') and event.get('task_no'):
        target = 'generating'
    elif (stage, outcome) == ('assembly', 'failed'):
        target = 'assembly_failed'
    elif (stage, outcome, event['code']) == ('delivery', 'passed', 'FILM_DELIVERED') and event.get('film_sha256'):
        target = 'delivered'
    elif (stage, outcome, event['code']) == ('publication', 'passed', 'FILM_PUBLISHED'):
        target = 'published'
    else:
        return False
    project = job.get('project_key') or '__workspace_default__'
    path = _story_file(job_path, project)
    if not path.is_file():
        return False
    with state_lock(path):
        state = _story_state(path, project)
        record = next((r for r in state['stories'] if r['work_id'] == event['run_id']), None)
        if not record or record.get('story_receipt') != job['story_receipt']:
            return False
        order = ('finalized', 'generating', 'assembly_failed', 'delivered', 'published')
        if (record['status'] not in order or order.index(record['status']) >= order.index(target)
                or target == 'published' and record['status'] != 'delivered'):
            return False
        record['status'] = target
        record.setdefault('status_events', []).append(dict(status=target, **{
            key:event[key] for key in ('event_id', 'occurred_at', 'code', 'task_no', 'film_sha256') if key in event}))
        record['record_sha256'] = sha256({k:v for k,v in record.items() if k != 'record_sha256'})
        atomic(path, state)
        return True


def _continuing_entry(job_path, job, run_id, project, record, state):
    """Exclude one proven delivery, never the whole run's comparison window."""
    from film_writing import continuation
    from quality91 import draft_sha256, sha256
    work = job.get('film_run_id')
    if (not isinstance(work, str) or not re.fullmatch('[0-9a-f]{32}', work)
            or record['work_id'] != work or run_id not in (None, work)):
        return None
    rows = [r for r in state.get('history', []) if r.get('work_id') == work]
    if len(rows) != 1 or any(rows[0].get(k) != v for k, v in record.items()):
        return None
    clean = continuation(job)
    if not clean or state.get('story_project') != project:
        return None
    sidecar = job_path.with_name('.' + job_path.name + '.film-state.json')
    if not sidecar.is_file() or json.loads(sidecar.read_text(encoding='utf-8')).get('run_id') != work:
        return None
    stories = [r for r in state.get('stories', []) if r.get('work_id') == work]
    if len(stories) != 1:
        return None
    story, past = stories[0], rows[0]
    digest = draft_sha256(clean)
    first = job.get('segments', job.get('clips'))[0]
    quote = first.get('generation_quote', {})
    if (not isinstance(quote, dict) or quote.get('film_run_id', work) != work
            or quote.get('project_key', project) != project
            or quote.get('writing_draft_sha256', digest) != digest
            or quote.get('film_segment_number', 1) != 1):
        return None
    if 'first_segment_review' in job:
        from film_review_audit import check_first_segment
        try:
            check_first_segment(job, job_path.parent)
        except (ValueError, OSError):
            return None
    # Legacy delivery rows have no digest. Require the signed-off story for this run.
    if (story.get('status') not in ('finalized', 'generating', 'assembly_failed', 'delivered', 'published')
            or story.get('record_sha256') != sha256({k:v for k,v in story.items() if k != 'record_sha256'})
            or story.get('project_key') != project or story.get('draft_sha256') != digest
            or story.get('story_receipt') != clean['story_receipt']
            or clean['quality91_review'].get('draft_sha256') != digest
            or past.get('project_key', project) != project or past.get('film_run_id', work) != work
            or past.get('draft_sha256', digest) != digest):
        return None
    return past


def review(job_path, job, version, report=None, delivered=False, *, run_id=None):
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
    fiction = ordinary_fiction(job)
    record = job.get('creative_record')
    if record is not None:
        same_scene = silence91(job) and job.get('film_form') == 'genre'
        from quality91 import writing96
        counts = range(5, 8) if experimental_store(job) else (3, 4) if job.get('writing_version') == '0.2' else (3,)
        if writing96(job):
            counts = range(3, 13)
        fields = ('work_id', 'opening_line') if writing96(job) else ('work_id', 'customer_type', 'opening_line')
        if fiction and isinstance(record, dict):
            record = {'customer_type':'', 'opening_line':'', **record}
            fields = ('work_id',) if 'work_id' in record else ()
        if (not isinstance(record, dict) or not isinstance(record.get('locations'), list)
                or (fiction and not isinstance(record.get('opening_line'), str))
                or not isinstance(record.get('customer_type'), str)
                or not record['locations'] or (not fiction and len(record['locations']) not in counts)
                or any(not isinstance(s, str) or not normalize(s)
                for s in [*record['locations'], *(record.get(k) for k in fields)])
                or (not fiction and job.get('writing_version') != '0.2' and not same_scene and len({normalize(s) for s in record['locations']}) != 3)):
            raise ValueError('FILM_CREATIVE_RECORD_INVALID')
        if fiction and not all(key in record for key in ('work_id', 'date')):
            record = None  # No stable identity to append to history.
        else:
            try:
                date.fromisoformat(record['date'])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError('FILM_CREATIVE_DATE_INVALID') from exc
            record = {k: record[k] for k in ('date','work_id','locations','customer_type','opening_line')}
    with state_lock(path):
        state = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        from story95 import enabled
        advisory = enabled(job)
        archive = state.get('history', [])
        own = _continuing_entry(job_path, job, run_id, project, record, state) if record and not delivered else None
        candidates = [r for r in archive if r is not own] if own is not None else archive
        history = _recent(candidates, shop_day(job)) if advisory else candidates[-7:]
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
        if record:
            for past in history:
                for field in ('locations', 'customer_type', 'opening_line'):
                    old, new = past[field], record[field]
                    if field == 'locations':
                        old, new = old[0], new[0]
                    if normalize(new) and normalize(old) == normalize(new):
                        repeats.append({'field':field, 'work_id':past['work_id']})
        if delivered and record and record['work_id'] not in state.get('delivered_ids', []):
            state.setdefault('delivered_ids', []).append(record['work_id'])
            saved = dict(record, status='delivered')
            if job.get('writing_policy_revision') == '92':
                saved['premise'] = (job.get('writing_summary') or {}).get('premise', '')
            if not fiction and job.get('writing_version') == '0.2':
                choice = job['writing_choice']
                saved.update(card_id=job['selected_card_id'], opening_type=job['opening_type'],
                             story_structure=job['story_structure'], grid=choice.get('grid'),
                             scene=choice.get('scene', ''), opening_image=choice.get('opening_image', ''),
                             audience=choice.get('audience', ''), pain=choice.get('pain', ''))
            archive = sorted([*archive, saved], key=lambda row: row['date'])
            window = _recent(archive, shop_day(job))
            keep = {r['work_id'] for r in window}
            state['history'] = [r for r in archive[:-7] if r['work_id'] in keep] + archive[-7:]
            history = window if advisory else archive[-7:]
            atomic(path, state)
        elif update_report:
            atomic(path, state)
        return {'status':'checked' if state.get('fingerprint') == fingerprint else 'review_due',
                'fingerprint':fingerprint, 'recent_deliveries':history, 'repeated':repeats,
                'local_candidates': hints if state.get('fingerprint') != fingerprint else [],
                'record_status':'provided' if record else (
                    'untracked_missing_identity' if fiction and job.get('creative_record') else 'unknown'),
                'conflicts': [finding for finding in ((state.get('report') or {}).get('findings', [])
                              if state.get('fingerprint') == fingerprint else [])
                              if finding.get('decision') in ('conflict', 'pause_quote')]}
