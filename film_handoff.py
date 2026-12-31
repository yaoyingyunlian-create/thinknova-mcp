"""Local checkpoints only. Never submit, poll, charge or create a film run."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from automation import atomic
from draft_recovery97 import backup, can_resume_edit, editable, editable_checkpoint
from cli_output95 import emit, poll_hint
from file_integrity import sha256
from film_recovery import PROJECT
from local_state import LocalStateBusy, state_lock

STAGES = ('writing', 'generation', 'assembly')
REVIEW_FIELDS = ('film_history', 'source_review93')


class Blocked(ValueError):
    pass


def require(ok, code):
    if not ok:
        raise Blocked(code)


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode('utf-8')).hexdigest()


def core_fields(job):
    # Only root review evidence is mutable. Its validity is checked by source_review93.
    return {key: digest(value) for key, value in job.items() if key not in REVIEW_FIELDS}


REFERENCE_FIELDS = {'reference_asset_ids', 'reference_roles', 'first_frame_asset_id',
                    'first_frame_coverage', 'continuity_asset_id'}
DRAFT_FIELDS = REFERENCE_FIELDS | {'story95_references', 'writing_policy_digest', 'rules_version', 'content_rules',
                                   'writing_rebind97', 'writing_steps', 'writing_summary',
                                   'story_review', 'quality91_review', 'creative_record'}


def draft_core(job):
    body = {k: v for k, v in job.items() if k not in DRAFT_FIELDS}
    for key in ('segments', 'clips'):
        if key in body:
            body[key] = [{k: v for k, v in clip.items() if k not in REFERENCE_FIELDS}
                         for clip in body[key]]
    return core_fields(body)


def unfinished(job, journal):
    return (job.get('writing_version') == '0.2' and not job.get('story_receipt')
            and len(job.get('writing_steps', [])) < 6 and editable(job, journal))


def same_draft(old, job, journal, binding, original):
    if (old.get('handoff_version') != 2 or old['stage'] != 'writing' or old['spent_credits']
            or not isinstance(old.get('core_fields'), dict) or digest(old['core_fields']) != old.get('core_sha256')
            or old['task_nos'] or not unfinished(job, journal) or not editable_checkpoint(old)
            or any(old['binding'][k] != binding[k] for k in ('project_key', 'run_id', 'revisions'))
            or binding['rules_version'] < old['binding']['rules_version']):
        return False
    if 'content_rules' in job:
        rules = job['content_rules']
        if (not isinstance(rules, dict) or rules.get('project_key') != binding['project_key']
                or rules.get('film_run_id') != binding['run_id']):
            return False
    fields = old['core_fields']
    if 'draft_core' in old:
        expected = old['draft_core']
    elif original is not None:
        raw = original.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == old['job_sha256'], 'LEGACY_JOB_UNVERIFIED')
        prior = json.loads(raw.decode('utf-8-sig'))
        expected = draft_core(prior) if unfinished(prior, journal) else None
    else:
        # Earlier v2 checkpoints have only per-field hashes; keep opaque clips exact.
        if 'story_receipt' in fields or fields.get('writing_version') != digest('0.2'):
            return False
        return ({k: v for k, v in fields.items() if k not in DRAFT_FIELDS}
                == {k: v for k, v in core_fields(job).items() if k not in DRAFT_FIELDS})
    return expected is not None and expected == draft_core(job)


EVIDENCE = {'quality91_review', 'story_review', 'story_receipt', 'writing_steps'}
WRITING_EDITS = EVIDENCE | {'writing_story', 'writing_summary', 'segments', 'clips', 'reversals',
                             'creative_record', 'writing_choice', 'opening_type', 'story_structure',
                             'writing_candidates', 'topic_hook_check', 'selected_card_id'}


def draft_binding(job, journal):
    from quality91 import draft_sha256
    return dict(draft_sha256=draft_sha256(job), editable=editable(job, journal),
                core_sha256=digest(core_fields(job)))


def classify_change(old, job, journal, original, fields):
    """Only compare against the recorded core or a byte-exact original, never a review's own claim."""
    from film_writing import completed, story_receipt
    from quality91 import draft_sha256
    proof = old.get('draft_binding')
    if proof and proof['core_sha256'] != old['core_sha256']:
        proof = None  # A later board preparation may have replaced the core.
    if original is not None:
        raw = original.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == old['job_sha256'], 'LEGACY_JOB_UNVERIFIED')
        prior = json.loads(raw.decode('utf-8-sig'))
        require(core_fields(prior) == old['core_fields'], 'INVALID_HANDOFF')
        proof = draft_binding(prior, journal)
    changed = set(fields)
    if changed <= EVIDENCE and 'quality91_review' in changed:
        report = job.get('quality91_review')
        current = draft_sha256(job)
        # Older v2 field hashes prove equality of every non-review field.
        if (isinstance(report, dict) and report.get('draft_sha256') == current
                and (not proof or proof['draft_sha256'] == current)
                and ('writing_steps' not in changed or completed(job) == 6)
                and ('story_receipt' not in changed or job.get('story_receipt') == story_receipt(job))):
            return 'review_evidence'
    if (proof and proof['editable'] is True and changed <= WRITING_EDITS
            and changed - EVIDENCE and not old.get('assets')
            and not old.get('reviewed_materials') and not old.get('boards_prepared')
            and can_resume_edit(old, job, journal)):
        return 'unpaid_draft'
    return None


def legacy_match(job, expected, original=None):
    if original is not None:
        raw = original.read_bytes()
        return (hashlib.sha256(raw).hexdigest() == expected
                and core_fields(json.loads(raw.decode('utf-8-sig'))) == core_fields(job))
    # Reconstruct common exact encodings of the former JOB, never accept a partial hash.
    for removed in [(REVIEW_FIELDS[0],), (REVIEW_FIELDS[1],), REVIEW_FIELDS]:
        if not all(key in job for key in removed):
            continue
        candidate = {key: val for key, val in job.items() if key not in removed}
        for ascii_only in (False, True):
            for options in ({}, {'indent': 2}, {'indent': 4}, {'separators': (',', ':')}):
                value = json.dumps(candidate, ensure_ascii=ascii_only, **options)
                for newline in ('\n', '\r\n'):
                    payload = value.replace('\n', newline).encode('utf-8')
                    for prefix in (b'', b'\xef\xbb\xbf'):
                        h = hashlib.sha256(prefix + payload)
                        if h.hexdigest() == expected:
                            return True
                        h.update(newline.encode())
                        if h.hexdigest() == expected:
                            return True
    return False


def check_job(old, job, raw_hash, original=None, advancing=False):
    if 'handoff_version' not in old:
        if old['job_sha256'] != raw_hash and not legacy_match(job, old['job_sha256'], original):
            raise Blocked('LEGACY_JOB_UNVERIFIED')
        return
    require(old['handoff_version'] == 2 and isinstance(old.get('core_fields'), dict)
            and digest(old['core_fields']) == old.get('core_sha256'), 'INVALID_HANDOFF')
    current = core_fields(job)
    if (old.get('stage')=='writing' and not old.get('task_nos') and not old.get('spent_credits')
            and old.get('prepared_core_sha256')==digest(current)):
        return
    if digest(current) != old['core_sha256']:
        error = Blocked('JOB_CHANGED')
        error.fields = sorted(k for k in old['core_fields'].keys() | current.keys()
                              if old['core_fields'].get(k) != current.get(k))
        # A new stage may collect outputs not present when writing. Never replace existing inputs.
        if advancing and all(k not in old['core_fields'] and k in {
                'clips', 'srt', 'music', 'task_id', 'task_no', 'task_nos'} for k in error.fields):
            return
        raise error


def backup_checkpoint(path, raw):
    backup = path.with_name(path.name + '.' + hashlib.sha256(raw).hexdigest() + '.bak')
    if backup.exists():
        require(backup.read_bytes() == raw, 'INVALID_BACKUP')
    else:
        with backup.open('xb') as stream:
            stream.write(raw)


def identity(args, job, journal, rules_path):
    project = job.get('project_key')
    run_id = journal.get('run_id')
    require(PROJECT.fullmatch(project or '') and args.project_key in (None, project), 'PROJECT_MISMATCH')
    require(re.fullmatch('[a-f0-9]{32}', run_id or '') and args.run_id in (None, run_id)
            and job.get('film_run_id', run_id) == run_id, 'RUN_MISMATCH')
    versions = [args.rules_version] if args.rules_version is not None else []
    if 'rules_version' in job:
        versions.append(job['rules_version'])
    snapshot = None
    if rules_path.exists():
        rules = read(rules_path)
        snapshot = rules['snapshot']
        require(rules['run_id'] == run_id, 'RUN_MISMATCH')
        require(rules['project_key'] == snapshot['project_key'] == project, 'PROJECT_MISMATCH')
        versions.append(snapshot['version'])
    require(versions and all(type(v) is int and v == versions[0] and v >= 0 for v in versions),
            'RULES_VERSION_MISMATCH')
    return dict(project_key=project, run_id=run_id, rules_version=versions[0], snapshot_sha256=digest(snapshot),
                revisions={k: job[k] for k in ('script_rules_revision', 'film_rules_revision',
                                               'quality_policy_revision') if k in job})


def sources(job):
    yield job.get('music')
    yield job.get('srt')
    yield (job.get('event_promo') or {}).get('logo_file')
    for clip in job.get('clips', []):
        yield clip.get('file')
        yield (clip.get('cutaway') or {}).get('file')
        for overlay in clip.get('product_overlays', []):
            yield overlay.get('file')


def task_numbers(job, journal, previous, supplied):
    numbers = list(previous)
    for row in [job, *job.get('clips', []), *job.get('segments', [])]:
        for key in ('task_id', 'task_no'):
            if row.get(key) is not None:
                numbers.append(row[key])
    for event in journal.get('events', []):
        if event.get('task_no'):
            require(event['run_id'] == journal['run_id']
                    and event.get('project_key', job['project_key']) == job['project_key'], 'TASK_MISMATCH')
            numbers.append(event['task_no'])
    numbers.extend(supplied)
    require(all(re.fullmatch('task_[a-f0-9]{12}', n) for n in numbers), 'INVALID_TASK_NO')
    return list(dict.fromkeys(numbers))


def fingerprint(path, error):
    require(path.is_file() and path.stat().st_size > 0, error)
    return sha256(path)


def session_advice(path, binding, stage):
    focus = {
        'writing': '按定稿做预检，核预算、授权与报价；先验首段，不重复建单。',
        'generation': '先查原任务，复用已核原片，缺结果才取件；不自动重拍。',
        'assembly': '复用原片及验收记录，核字幕、隐私与交付；缺证仅预览，不发布。',
    }[stage]
    return dict(suggest_new_session=True, same_session_allowed=True,
                opening=f'续接{binding["project_key"]}，先按 resume_args 核验交接，不符即停。{focus}',
                resume_args=['film-resume', str(path), '--project-key', binding['project_key'],
                             '--run-id', binding['run_id'], '--rules-version', str(binding['rules_version'])])


def reviewed_materials(job, path, data):
    from film_materials import check_job_materials, requires_material_analysis
    from quality91 import draft_sha256
    require(isinstance(data, dict) and set(data) == {'material_root', 'material_refs'}
            and not job.get('material_refs') and job.get('material_root', data['material_root']) == data['material_root']
            and requires_material_analysis(job), 'MATERIAL_BINDING_INVALID')
    refs = data['material_refs']
    required = {'source', 'sha256', 'at_ms', 'asset_id'}
    allowed = required | {'authorized', 'authorization_source', 'privacy_checked', 'segment', 'in_use'}
    require(isinstance(refs, list) and all(isinstance(ref, dict)
            and required <= set(ref) <= allowed and isinstance(ref['asset_id'], str)
            and ref.get('authorized', True) is True and ref.get('privacy_checked', True) is True
            for ref in refs) and len({ref['asset_id'] for ref in refs}) == len(refs),
            'MATERIAL_REFS_INVALID')
    candidate = dict(job, **data)
    require(draft_sha256(candidate) == draft_sha256(job), 'DRAFT_CHANGED')
    report = check_job_materials(candidate, path, repair=True)
    if report['blocks_quote']:
        error = Blocked('FILM_MATERIAL_UNVERIFIED')
        error.material_report = report
        raise error
    require(not report['blocks_quote'] and len(report['evidence']) == len(refs),
            'FILM_MATERIAL_UNVERIFIED')
    return data


def preflight_materials(draft, path, inputs=None):
    from film_materials import check_job_materials
    from types import SimpleNamespace
    path = path.resolve()
    checkpoint = path.with_name('.' + path.name + '.film-handoff.json')
    try:
        old = read(checkpoint) if checkpoint.is_file() else {}
        if 'reviewed_materials' in old:
            args = SimpleNamespace(job=path, command='film-resume', project_key=None,
                                   run_id=draft.get('film_run_id'), rules_version=old['binding']['rules_version'],
                                   expected_draft=draft)
            data = run(args, material_only=True)
            draft = dict(draft, **data)
    except (LocalStateBusy, OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        if isinstance(exc, Blocked) and hasattr(exc, 'material_report'):
            return exc.material_report
        reason = str(exc) if isinstance(exc, Blocked) else 'HANDOFF_UNAVAILABLE'
        return dict(status='blocked', blocks_quote=True, missing_reason=reason,
                    next_action='film-resume', evidence=[], material_types=[], in_use_image=False,
                    usage_segment=None, usage_asset_id=None)
    return check_job_materials(draft, path, inputs, repair=inputs is None)


def run(args, *, material_only=False):
    path = args.job.resolve(strict=True)
    journal_path = path.with_name('.' + path.name + '.film-state.json')
    rules_path = path.with_name('.' + path.name + '.rule-check.json')
    checkpoint = path.with_name('.' + path.name + '.film-handoff.json')
    saving = args.command == 'film-handoff'
    with state_lock(checkpoint):
        require(journal_path.is_file(), 'RUN_MISSING')
        require(saving or checkpoint.is_file(), 'HANDOFF_MISSING')
        old = None
        if checkpoint.exists():
            checkpoint_bytes = checkpoint.read_bytes()
            old = json.loads(checkpoint_bytes.decode('utf-8-sig'))
            require(isinstance(old, dict) and old.pop('checksum', None) == digest(old), 'INVALID_HANDOFF')
        raw = path.read_bytes()
        job_hash = hashlib.sha256(raw).hexdigest()
        job = json.loads(raw.decode('utf-8-sig'))
        require(isinstance(job, dict), 'INVALID_JOB')
        journal = read(journal_path)
        binding = identity(args, job, journal, rules_path)
        revising = False
        recovery = None
        if old is not None:
            require(old['stage'] in STAGES and type(old['spent_credits']) is int
                    and old['spent_credits'] >= 0, 'INVALID_HANDOFF')
            if ((not saving or args.stage == 'writing' and not args.spent_credits and not args.task_no)
                    and (old['binding'] != binding or old.get('core_fields') != core_fields(job))):
                revising = same_draft(old, job, journal, binding, getattr(args, 'original_job', None))
            require(old['binding'] == binding or revising, 'HANDOFF_MISMATCH')

        materials = old.get('reviewed_materials') if old else None
        bind = getattr(args, 'bind_materials', None)
        if materials or bind:
            require(not revising, 'MATERIAL_DRAFT_CHANGED')
        stage = args.stage if saving else old['stage']
        spent = args.spent_credits if saving else old['spent_credits']
        require(spent >= 0, 'INVALID_CREDITS')
        if saving and old is not None:
            require(STAGES.index(stage) >= STAGES.index(old['stage'])
                    and spent >= old['spent_credits'], 'STALE_HANDOFF')
        if old is not None and not revising:
            try:
                check_job(old, job, job_hash, getattr(args, 'original_job', None),
                          advancing=saving and stage != old['stage'])
            except Blocked as error:
                if str(error) != 'JOB_CHANGED':
                    raise
                error.tasks, error.spent = old['task_nos'], old['spent_credits']
                original = getattr(args, 'original_job', None)
                if original is None and not old.get('draft_binding') and getattr(args, 'explicit_resume', False):
                    require(re.fullmatch('[0-9a-f]{64}', old['job_sha256']), 'INVALID_HANDOFF')
                    candidate = path.with_name('.' + path.name + '.before-rebind-' + old['job_sha256'] + '.bak')
                    if candidate.is_file() and not candidate.is_symlink():
                        original = candidate
                recovery = classify_change(old, job, journal, original, error.fields)
                if not recovery or recovery == 'unpaid_draft' and (
                        saving or bind or material_only or not getattr(args, 'explicit_resume', False)):
                    raise
                revising = recovery == 'unpaid_draft'
        script = (path.parent / args.script).absolute() if saving else Path(old['confirmed_script'])
        if saving and script.is_dir():
            script = script / 'DRAFT.txt'
        script_hash = fingerprint(script, 'SCRIPT_MISSING')
        if old is not None:
            require(str(script) == old['confirmed_script'] and script_hash == old['script_sha256'],
                    'SCRIPT_CHANGED')

        if old is not None and 'reviewed_materials' in old:
            reviewed_materials(job, path, materials)
        elif not bind and ('material_analysis' in job or job.get('material_refs')):
            from film_materials import check_job_materials, requires_material_analysis
            if requires_material_analysis(job):
                require(not check_job_materials(job, path, repair=True)['blocks_quote'], 'FILM_MATERIAL_UNVERIFIED')
        if bind:
            require(stage == 'writing' and old.get('handoff_version') == 2, 'WRITING_HANDOFF_REQUIRED')
            data = read(bind)
            require(materials is None or materials == data, 'MATERIAL_BINDING_CONFLICT')
            if materials is None:
                from writing_refs96 import snapshot
                # A paid first-frame task can also have a generation event.
                require(not snapshot(job), 'VIDEO_ALREADY_STARTED')
            materials = reviewed_materials(job, path, data)
        # Retain original receipts and explicit files even when a later stage omits them.
        prior = old['assets'] if old is not None else {}
        files = dict.fromkeys(prior.keys())
        for name in [*sources(job), *(args.asset if saving else [])]:
            if name:
                files[str((path.parent / name).absolute())] = None
        for name in files:
            files[name] = fingerprint(Path(name), 'ASSET_MISSING')
            require(name not in prior or prior[name] == files[name], 'ASSET_CHANGED')
        require(stage != 'assembly' or files, 'ASSET_MISSING')
        latest = read(journal_path)
        require(not revising or editable(job, latest), 'INPUT_CHANGED')
        require(sha256(path) == job_hash and identity(args, job, latest, rules_path) == binding,
                'INPUT_CHANGED')
        tasks = task_numbers(job, latest, old['task_nos'] if old is not None else [],
                             args.task_no if saving else [])
        if material_only:
            require(materials is not None, 'MATERIAL_BINDING_MISSING')
            from quality91 import draft_sha256
            require(args.expected_draft.get('project_key') == binding['project_key']
                    and draft_sha256(args.expected_draft) == draft_sha256(job), 'DRAFT_CHANGED')
            return materials
        if bind and 'reviewed_materials' not in old:
            require(checkpoint.read_bytes() == checkpoint_bytes and read(journal_path) == journal, 'INPUT_CHANGED')
            backup_checkpoint(checkpoint, checkpoint_bytes)
            updated = dict(old, reviewed_materials=materials)
            atomic(checkpoint, dict(updated, checksum=digest(updated)))
        upgrading = old is not None and 'handoff_version' not in old and not saving
        if saving or upgrading or recovery == 'unpaid_draft':
            fields = core_fields(job)
            record = dict(binding=binding, job_sha256=job_hash, stage=stage,
                          handoff_version=2, core_fields=fields, core_sha256=digest(fields),
                          confirmed_script=str(script), script_sha256=script_hash,
                          assets=files, task_nos=tasks, spent_credits=spent)
            if materials:
                record['reviewed_materials'] = materials
            if stage == 'writing':
                record['draft_core'] = draft_core(job) if unfinished(job, latest) else None
            if job.get('writing_version') == '0.2':
                record['draft_binding'] = draft_binding(job, latest)
            if recovery == 'unpaid_draft':
                require(not tasks and latest == journal and not checkpoint.is_symlink(), 'INPUT_CHANGED')
                job_backup = backup(path, job)
            if old is not None:
                require(checkpoint.read_bytes() == checkpoint_bytes, 'INPUT_CHANGED')
                backup_checkpoint(checkpoint, checkpoint_bytes)
            require(sha256(path) == job_hash, 'INPUT_CHANGED')
            if recovery == 'unpaid_draft':
                require(read(journal_path) == latest and sha256(script) == script_hash
                        and identity(args, job, latest, rules_path) == binding
                        and checkpoint.read_bytes() == checkpoint_bytes, 'INPUT_CHANGED')
            atomic(checkpoint, dict(record, checksum=digest(record)))
        action = {'writing': 'film-preflight', 'generation': 'verify_submission',
                  'assembly': 'resume_assembly'}[stage]
        if revising:
            action = 'film-writing'
        result = dict(status='saved' if saving else 'resumed', stage=stage,
                    project_key=binding['project_key'], run_id=binding['run_id'],
                    rules_version=binding['rules_version'], confirmed_script=str(script),
                    task_nos=tasks, assets=list(files), spent_credits=spent,
                    next_action=('get_tasks_status' if len(tasks) > 1 else 'get_task') if tasks else action,
                    allow_create=False)
        if materials:
            result['bound_material_count'] = len(materials['material_refs'])
        if recovery:
            result['recovery'] = recovery
            result['review_verified'] = False
            if recovery == 'unpaid_draft':
                result['job_backup'] = job_backup
                result['checkpoint_backup'] = checkpoint.name + '.' + hashlib.sha256(checkpoint_bytes).hexdigest() + '.bak'
        if stage == 'writing' and not tasks and not spent and editable(job, latest) and job.get('writing_version') == '0.2':
            from draft_recovery97 import retry_state
            from film_writing import completed, review_steps
            count = completed(job)
            if retry_state(path, job) == 'stopped':
                result.update(next_action='stop_this_draft', rejected_count=len(job['writing_rejected_drafts']))
            elif count < 6:
                result.update(next_action='film-writing', step=count + 1)
                if count == 5:
                    result['review'] = review_steps(path, job)
        if saving:
            result['session'] = session_advice(path, binding, stage)
        if tasks:
            result['poll_hint'] = poll_hint()
        return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('film-handoff', 'film-resume'):
        sub = commands.add_parser(name)
        sub.add_argument('job', type=Path)
        sub.add_argument('--project-key')
        sub.add_argument('--run-id')
        sub.add_argument('--rules-version', type=int)
        if name == 'film-resume':
            sub.add_argument('--bind-materials', type=Path, help='Attach reviewed usage cards to the original writing checkpoint / 绑定已核验使用图')
            sub.add_argument('--original-job', type=Path, help='Byte-exact original JOB backup for checkpoint verification')
            sub.set_defaults(explicit_resume=True)
        if name == 'film-handoff':
            sub.add_argument('--stage', choices=STAGES, required=True)
            sub.add_argument('--script', type=Path, required=True, help='Script file or folder containing DRAFT.txt; relative to JOB')
            sub.add_argument('--spent-credits', type=int, required=True)
            sub.add_argument('--task-no', action='append', default=[])
            sub.add_argument('--asset', action='append', default=[])
    args = parser.parse_args(argv)
    try:
        result = run(args)
    except (Blocked, LocalStateBusy, OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        result = dict(status='blocked', error=str(exc) if isinstance(exc, Blocked) else 'HANDOFF_UNAVAILABLE',
                      next_action='verify_original_run', allow_create=False)
        if result['error'] == 'JOB_CHANGED':
            result.update(changed_fields=exc.fields, task_nos=exc.tasks, spent_credits=exc.spent,
                          next_action='compare_core_fields_with_original_job',
                          warning='Restore the original job. Do not overwrite the checkpoint or resubmit.')
        if result['error'] == 'LEGACY_JOB_UNVERIFIED':
            result.update(next_action='verify_original_job_backup',
                          warning='Use film-resume JOB --original-job BACKUP. Do not overwrite the checkpoint or resubmit.')
        if result['error'] in ('RUN_MISSING', 'HANDOFF_MISSING'):
            result.update(next_action='inspect_project_worklist',
                          warning='No checkpoint: use film-worklist before requesting task IDs. Do not resubmit.')
        if result['error'] == 'SCRIPT_MISSING' and args.command == 'film-handoff':
            target = args.job.resolve().parent / args.script
            result.update(missing_path=str(target / 'DRAFT.txt' if target.is_dir() else target),
                          next_action='Pass --script path/to/DRAFT.txt relative to JOB. 请传入定稿文件路径。')
    emit(result)
    return 2 if result['status'] == 'blocked' else 0


if __name__ == '__main__':
    raise SystemExit(main())
