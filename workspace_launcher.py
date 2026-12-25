# ThinkNova managed workspace launcher
"""Update and dispatch local toolkit commands from the customer workspace."""

import argparse
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile


MIN_VERSION = (3, 1, 95)
UPDATE_HELP = ('TOOLKIT_UPDATE_REQUIRED: 需更新至 3.1.95 或更高并核验最新版本。'
               '若系统请求审批，请批准官方 GitHub/Gitee 网络访问和本地安装后重试 check-update。'
               '仅可查旧单，禁止新建或重发。 / Approve official network and local install access '
               'if prompted, then retry check-update. Existing jobs only; do not resubmit.')


def supported(version):
    match = re.fullmatch(r'(?:thinknova-automation-toolkit-)?v?([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})', str(version))
    return bool(match and tuple(map(int, match.groups())) >= MIN_VERSION)


def existing_job_query(arguments):
    if arguments[:1] != ['film-worklist']:
        return arguments[:1] in (['film-resume'], ['film-cost-report'], ['doctor'], ['verify'])
    # argparse accepts abbreviated options and --intent=value too.
    for i, arg in enumerate(arguments):
        key, sep, value = arg.partition('=')
        if key.startswith('--') and '--intent'.startswith(key):
            if not sep:
                value = arguments[i + 1] if i + 1 < len(arguments) else None
            if value != 'continue':
                return False
    return True


def install(workspace, root):
    target = workspace / '.thinknova-run.py'
    source = root / 'workspace_launcher.py'
    content = source.read_bytes()
    workspace.mkdir(parents=True, exist_ok=True)
    if target.exists():
        previous = target.read_bytes()
        if previous == content:
            return target
        if previous.splitlines()[:1] != [b'# ThinkNova managed workspace launcher']:
            raise RuntimeError('TOOLKIT_LAUNCHER_CONFLICT: preserve the existing .thinknova-run.py')
    with tempfile.NamedTemporaryFile(dir=workspace, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(content)
    try:
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def active_install(workspace):
    pointer = json.loads((workspace / '.thinknova-toolkit.json').read_text(encoding='utf-8'))
    root = Path(pointer['toolkit'])
    if not root.is_absolute() or not (root / 'bootstrap.py').is_file():
        raise RuntimeError('TOOLKIT_ACTIVE_INSTALL_MISSING: rerun bootstrap.py update --workspace')
    return root.resolve()


def dispatch(workspace, arguments, fallback_root=None):
    explicit = arguments in (['check-update'], ['update'], ['recover'])
    command = 'recover' if arguments == ['recover'] else 'update'
    try:
        root = active_install(workspace)
    except (OSError, ValueError, KeyError, RuntimeError):
        if fallback_root is None:
            raise
        root = fallback_root
    report_process = subprocess.run(
        [sys.executable, str(root / 'bootstrap.py'), command, '--workspace', str(workspace), '--json'],
        cwd=workspace, stdout=subprocess.PIPE, encoding='utf-8',
        env=dict(os.environ, PYTHONIOENCODING='utf-8'),
    )
    try:
        report = json.loads(report_process.stdout or '{}')
    except ValueError as exc:
        raise RuntimeError(UPDATE_HELP) from exc
    if not isinstance(report, dict):
        raise RuntimeError(UPDATE_HELP)
    offline = (existing_job_query(arguments) and report_process.returncode == 2 and report.get('status') == 'blocked'
               and report.get('local_ready') is True and report.get('integrity_verified') is True)
    local_recovery = (command == 'recover' and not report_process.returncode and report.get('status') == 'local_only'
                      and report.get('update_status') == 'unknown' and report.get('local_ready') is True)
    if not (offline or local_recovery) and (report_process.returncode or report.get('status') != 'ready'
                        or report.get('version_status') != 'current' or not supported(report.get('active_version'))):
        error = report.get('error') or ('TOOLKIT_UPDATE_REQUIRED' if report.get('version_status') == 'update_available'
                                        else 'TOOLKIT_UPDATE_FAILED')
        if explicit:
            print(json.dumps(report, ensure_ascii=False))
        remedy = report.get('remedy') or ''
        raise RuntimeError(f"{error}: {remedy}" + ('' if UPDATE_HELP in remedy else ' ' + UPDATE_HELP))
    active = Path(report['active_toolkit'])
    python = Path(report['python'])
    if (not report.get('active_version') or not report.get('active_revision') or not report.get('active_commit')
            or report.get('local_ready') is not True or report.get('integrity_verified') is not True
            or (offline and active.resolve() != root.resolve())
            or (not offline and not local_recovery and (report.get('update_status') not in ('updated', 'current')
                or report.get('active_commit') != report.get('latest_commit')))):
        raise RuntimeError('TOOLKIT_ACTIVE_VERSION_UNVERIFIED')
    if not active.is_absolute() or not python.is_absolute() or not python.is_file() or not (active / 'toolkit.py').is_file():
        raise RuntimeError('TOOLKIT_ACTIVE_RUNTIME_INVALID')
    print(f'ThinkNova toolkit: {report.get("active_version", "unknown")} '
          f'{active} ({report.get("version_status", "unknown")})', file=sys.stderr)
    if offline:
        print(UPDATE_HELP, file=sys.stderr)
    if explicit:
        print(json.dumps(report, ensure_ascii=False))
        return 0
    return subprocess.run(
        [str(python), str(active / 'toolkit.py'), *arguments], cwd=workspace,
        env=dict(os.environ, THINKNOVA_DISPATCHED_TOOLKIT=str(active.resolve())),
    ).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__, usage='%(prog)s check-update | TOOLKIT_COMMAND [ARGS ...]')
    if len(sys.argv) == 1 or sys.argv[1] in ('-h', '--help'):
        parser.print_help()
        return 0
    try:
        return dispatch(Path(__file__).resolve().parent, sys.argv[1:])
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
