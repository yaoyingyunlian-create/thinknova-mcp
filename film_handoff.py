"""Local checkpoints only. Never submit, poll, charge or create a film run."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from automation import atomic
from file_integrity import sha256
from film_recovery import PROJECT
from local_state import LocalStateBusy, state_lock

STAGES = ('writing', 'generation', 'assembly')


class Blocked(ValueError):
    pass


def require(ok, code):
    if not ok:
        raise Blocked(code)


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode('utf-8')).hexdigest()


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


def run(args):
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
            old = read(checkpoint)
            require(isinstance(old, dict) and old.pop('checksum', None) == digest(old), 'INVALID_HANDOFF')
        job_hash = sha256(path)
        job = read(path)
        journal = read(journal_path)
        binding = identity(args, job, journal, rules_path)
        if old is not None:
            require(old['binding'] == binding, 'HANDOFF_MISMATCH')
            require(old['stage'] in STAGES and type(old['spent_credits']) is int
                    and old['spent_credits'] >= 0, 'INVALID_HANDOFF')
            if not saving:
                require(old['job_sha256'] == job_hash, 'JOB_CHANGED')

        stage = args.stage if saving else old['stage']
        spent = args.spent_credits if saving else old['spent_credits']
        require(spent >= 0, 'INVALID_CREDITS')
        if saving and old is not None:
            require(STAGES.index(stage) >= STAGES.index(old['stage'])
                    and spent >= old['spent_credits'], 'STALE_HANDOFF')
        script = (path.parent / args.script).absolute() if saving else Path(old['confirmed_script'])
        if saving and script.is_dir():
            script = script / 'DRAFT.txt'
        script_hash = fingerprint(script, 'SCRIPT_MISSING')
        if old is not None:
            require(str(script) == old['confirmed_script'] and script_hash == old['script_sha256'],
                    'SCRIPT_CHANGED')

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
        require(sha256(path) == job_hash and identity(args, job, latest, rules_path) == binding,
                'INPUT_CHANGED')
        tasks = task_numbers(job, latest, old['task_nos'] if old is not None else [],
                             args.task_no if saving else [])
        if saving:
            record = dict(binding=binding, job_sha256=job_hash, stage=stage,
                          confirmed_script=str(script), script_sha256=script_hash,
                          assets=files, task_nos=tasks, spent_credits=spent)
            atomic(checkpoint, dict(record, checksum=digest(record)))
        action = {'writing': 'film-preflight', 'generation': 'verify_submission',
                  'assembly': 'resume_assembly'}[stage]
        return dict(status='saved' if saving else 'resumed', stage=stage,
                    project_key=binding['project_key'], run_id=binding['run_id'],
                    rules_version=binding['rules_version'], confirmed_script=str(script),
                    task_nos=tasks, assets=list(files), spent_credits=spent,
                    next_action=('get_tasks_status' if len(tasks) > 1 else 'get_task') if tasks else action,
                    allow_create=False)


def main(argv=None):
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('film-handoff', 'film-resume'):
        sub = commands.add_parser(name)
        sub.add_argument('job', type=Path)
        sub.add_argument('--project-key')
        sub.add_argument('--run-id')
        sub.add_argument('--rules-version', type=int)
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
        if result['error'] in ('RUN_MISSING', 'HANDOFF_MISSING'):
            result.update(next_action='inspect_project_worklist',
                          warning='No checkpoint: use film-worklist before requesting task IDs. Do not resubmit.')
        if result['error'] == 'SCRIPT_MISSING' and args.command == 'film-handoff':
            target = args.job.resolve().parent / args.script
            result.update(missing_path=str(target / 'DRAFT.txt' if target.is_dir() else target),
                          next_action='Pass --script path/to/DRAFT.txt relative to JOB. 请传入定稿文件路径。')
    print(json.dumps(result, separators=(',', ':')))
    return 2 if result['status'] == 'blocked' else 0


if __name__ == '__main__':
    raise SystemExit(main())
