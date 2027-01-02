"""Resolve the original production schedule without mutating the reviewed JOB."""
from datetime import date
from pathlib import Path
import re

from automation import atomic
from local_state import state_lock


def scoped(row, project, run, external=False):
    if external and ('project_key' not in row or not run or not ('film_run_id' in row or 'run_id' in row)):
        return False
    return (row.get('project_key',project)==project and row.get('film_run_id',run)==run
            and row.get('run_id',run)==run)


def sources(job, relative, journal, folder=None):
    project = job.get('project_key') or 'default'
    run = job.get('film_run_id') or journal.get('run_id')
    fields = ('plan_date','usage_date','production_date','scheduled_date')
    values = {}

    def collect(row, prefix, keys):
        if not isinstance(row, dict):
            return
        for key in keys:
            raw = row.get(key)
            if raw is None or raw == '':
                continue
            if not scoped(row,project,run):
                raise ValueError('FILM_SCHEDULE_SCOPE_MISMATCH')
            try:
                day = date.fromisoformat(raw)
                if raw not in (day.isoformat(),day.strftime('%Y%m%d')):
                    raise ValueError()
            except (ValueError,TypeError):
                raise ValueError('FILM_SCHEDULE_INVALID') from None
            values[prefix+key] = day

    for label,record in (('job.',job),('journal.',journal)):
        collect(record,label,fields)
        for key in ('day_plan','production_schedule','schedule'):
            row = record.get(key)
            if key=='schedule' and isinstance(row,dict) and row.get('stage','production') not in ('production','creation','writing'):
                continue
            collect(row,label+key+'.',fields+('date',))
    if folder and run:
        from film_worklist import read
        for name in ('schedule.json','production.json','day-plan.json'):
            file = folder/name
            if not file.is_file() or file.is_symlink():
                continue
            try:
                row = read(file)[0]
            except (OSError, ValueError):
                continue
            if scoped(row,project,run,True) and row.get('stage','production') in ('production','creation','writing'):
                collect(row,name+'.',fields+('date',))
    # Only a fallback. Workspace names, publication dates, timestamps and today's
    # server business_date are not evidence of the original production slot.
    if not any(k in ('job.plan_date','job.usage_date') for k in values):
        for raw in set(re.findall(r'(?<!\d)\d{4}-\d\d-\d\d(?!\d)',relative)):
            collect({'date':raw},'path.'+raw+'.',('date',))
        for part in Path(relative).parent.parts:
            if re.fullmatch(r'20[0-9]{6}',part):
                collect({'date':part},'path.'+part+'.',('date',))
    saved = journal.get('production_day_binding')
    if 'production_day_binding' in journal:
        if not isinstance(saved,dict) or not scoped(saved,project,run,True) or not saved.get('date'):
            raise ValueError('FILM_SCHEDULE_SCOPE_MISMATCH')
        collect(saved,'bound.',('date',))
    if len(set(values.values())) > 1:
        raise ValueError('FILM_SCHEDULE_CONFLICT')
    if not values:
        return None,'FILM_SCHEDULE_MISSING'
    return next(iter(values.values())), 'bound' if saved else next(iter(values))


def resolve(path, job, *, bind=False):
    from film_worklist import read
    path = Path(path).absolute()
    root = Path.cwd().resolve()
    relative = path.relative_to(root) if path.is_relative_to(root) else path
    state = path.with_name('.'+path.name+'.film-state.json')

    def inspect():
        if state.is_symlink():
            return None,'FILM_SCHEDULE_SCOPE_MISMATCH'
        journal = read(state)[0] if state.exists() else {}
        run = job.get('film_run_id') or journal.get('run_id')
        project = job.get('project_key') or 'default'
        if not scoped(journal,project,run):
            return None,'FILM_SCHEDULE_SCOPE_MISMATCH'
        day,source = sources(job,str(relative),journal,path.parent)
        if bind and day and source!='bound' and not (
                job.get('paused') or job.get('automation_paused') or job.get('writing_stopped') or job.get('draft_status')=='stopped'):
            if (not isinstance(run,str) or not re.fullmatch('[a-f0-9]{32}',run)
                    or journal.get('run_id')!=run or read(path)[0]!=job):
                return None,'FILM_SCHEDULE_SCOPE_MISMATCH'
            binding = dict(run_id=run,project_key=project,date=day.isoformat(),source=source)
            atomic(state,dict(journal,production_day_binding=binding))
        return day,source

    try:
        if not bind:
            return inspect()
        with state_lock(state):
            return inspect()
    except (ValueError,OSError,RuntimeError) as exc:
        code = str(exc)
        return None,code if re.fullmatch('FILM_SCHEDULE_[A-Z_]+',code) else 'FILM_SCHEDULE_UNAVAILABLE'
