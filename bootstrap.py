"""First installation and safe fast-forward toolkit updates are automatic."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import os
import subprocess
import sys
import venv
import platform
import shutil
from pathlib import Path
from workspace_launcher import supported, UPDATE_HELP

ROOT = Path(__file__).resolve().parent
REPOSITORY = 'https://github.com/yaoyingyunlian-create/thinknova-mcp.git'
GITEE_REPOSITORY = 'https://gitee.com/zhongjianghua_admin/thinknova-mcp.git'
TRUSTED_ORIGINS = (REPOSITORY, 'git@github.com:yaoyingyunlian-create/thinknova-mcp.git', GITEE_REPOSITORY)
SETUP_PHASE = 'not_started'


class GitOwnershipError(RuntimeError):
    def __init__(self):
        super().__init__('GIT_DUBIOUS_OWNERSHIP: Verify the toolkit directory owner and run as that owner, '
                         'or reinstall under your account. 请核对工具包目录归属，使用目录所有者账号运行或在本人目录重新安装。')


class RemoteUnavailable(RuntimeError):
    pass


def refresh_path():
    if os.name == 'nt':
        import winreg
        paths = [str(Path(os.environ['LOCALAPPDATA']) / 'ThinkNova/runtime/ffmpeg-bin'),
                 str(Path(os.environ['LOCALAPPDATA']) / 'ThinkNova/runtime/mingit/cmd'), os.environ.get('PATH', '')]
        for hive, key in ((winreg.HKEY_CURRENT_USER, 'Environment'), (winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment')):
            try:
                with winreg.OpenKey(hive, key) as handle:
                    paths.append(os.path.expandvars(winreg.QueryValueEx(handle, 'Path')[0]))
            except OSError: pass
        paths.append(str(Path(os.environ.get('LOCALAPPDATA', '')) / 'Microsoft/WinGet/Links'))
        os.environ['PATH'] = os.pathsep.join(paths)


def install_missing(name):
    """Use the host's existing package manager; never download an unofficial installer."""
    system = platform.system()
    if system == 'Windows' and name in ('ffmpeg', 'git'):
        command = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(ROOT / 'install.ps1'),
                   '-PrepareFFmpeg' if name == 'ffmpeg' else '-PrepareGit']
    elif system == 'Windows' and name == 'node':
        raise RuntimeError('OPTIONAL_DEPENDENCY_PENDING: node')
    elif system == 'Darwin' and shutil.which('brew'):
        command = ['brew', 'install', {'git': 'git', 'node': 'node', 'ffmpeg': 'ffmpeg'}[name]]
    elif system == 'Linux' and shutil.which('apt-get'):
        prefix = [] if os.geteuid() == 0 else ['sudo', '-n']
        subprocess.run(prefix + ['apt-get', 'update'], check=True, timeout=300)
        command = prefix + ['apt-get', 'install', '-y', {'git': 'git', 'node': 'nodejs', 'ffmpeg': 'ffmpeg'}[name]]
    elif system == 'Linux' and shutil.which('dnf'):
        command = ([] if os.geteuid() == 0 else ['sudo', '-n']) + ['dnf', 'install', '-y', name if name != 'node' else 'nodejs']
    elif system == 'Darwin':
        raise RuntimeError('DEPENDENCY_REPAIR_UNAVAILABLE: missing %s; first install Homebrew from https://brew.sh, then rerun python3 bootstrap.py setup / 请先按 Homebrew 官网说明安装，再重新运行 setup。' % name)
    else:
        raise RuntimeError('DEPENDENCY_REPAIR_UNAVAILABLE: missing %s; no supported package manager (winget, brew, apt-get, dnf). Install a package manager or grant installation permission, then rerun setup.' % name)
    result = subprocess.run(command, capture_output=True, text=True, errors='replace', timeout=600)
    refresh_path()
    if result.returncode:
        raise RuntimeError('DEPENDENCY_REPAIR_FAILED: %s; command=%s; exit=%s; details=%s' % (name, command, result.returncode, (result.stderr or result.stdout)[-2000:]))


def repair_runtime():
    refresh_path()
    for name in ('git', 'node', 'ffmpeg'):
        missing = shutil.which(name) is None
        if name == 'ffmpeg': missing = missing or shutil.which('ffprobe') is None
        if name == 'node' and not missing:
            version = subprocess.check_output(['node', '--version'], text=True).strip()
            missing = int(version.lstrip('v').split('.')[0]) < 18
        if missing:
            print('Repairing missing or outdated dependency: ' + name)
            try: install_missing(name)
            except (RuntimeError, OSError, subprocess.SubprocessError):
                if name != 'node': raise
                print('OPTIONAL_DEPENDENCY_PENDING: node; core media workflows do not require Node.js. Install it before workflows that do.', file=sys.stderr)
                continue
        if shutil.which(name) is None or (name == 'ffmpeg' and shutil.which('ffprobe') is None):
            raise RuntimeError('DEPENDENCY_REPAIR_NOT_EFFECTIVE: %s still unavailable after installation; check package-manager output and PATH.' % name)


def repair_files():
    """Restore only missing tracked files at the INSTALLED commit; preserve edits and user data."""
    paths = git('ls-files', '-z').split('\0')
    missing = [name for name in paths if name and not (ROOT / name).exists()]
    if missing:
        git('restore', '--source=HEAD', '--worktree', '--', *missing)
        print('Restored missing toolkit files: ' + ', '.join(missing))


def git(*args, timeout=60, root=None):
    root = root or ROOT
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0')
    result = subprocess.run(['git', '-c', 'core.autocrlf=false', *args], cwd=root,
                            env=env, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout)
    if (result.returncode and os.name == 'nt' and args and args[0] in ('ls-remote', 'fetch')
            and re.search(r'SEC_E_NO_CREDENTIALS|schannel', result.stderr, re.I)):
        result = subprocess.run(['git', '-c', 'core.autocrlf=false', '-c', 'http.sslBackend=openssl',
                                 '-c', 'http.sslVerify=true', *args], cwd=root, env=env, capture_output=True,
                                text=True, encoding='utf-8', errors='replace', timeout=timeout)
    if result.returncode:
        if re.search(r'dubious ownership|safe\.directory|可疑的所有权', result.stderr, re.I):
            raise GitOwnershipError()
        raise RuntimeError('Git command failed; update status unknown.')
    return result.stdout.rstrip('\r\n')


def check():
    if Path(git('rev-parse', '--show-toplevel')).resolve() != ROOT.resolve():
        raise RuntimeError('TOOLKIT_DIRECTORY_MISMATCH')
    origin = git('remote', 'get-url', 'origin')
    if origin not in TRUSTED_ORIGINS:
        raise RuntimeError('Unexpected toolkit remote; no update was applied.')
    current = git('rev-parse', 'HEAD')
    for repository in (REPOSITORY, GITEE_REPOSITORY):
        try:
            remote = git('ls-remote', '--exit-code', repository, 'refs/heads/main', timeout=12).split()
        except GitOwnershipError:
            raise
        except (RuntimeError, subprocess.TimeoutExpired):
            continue
        if len(remote) != 2 or remote[1] != 'refs/heads/main' or not re.fullmatch(r'[0-9a-f]{40}', remote[0]):
            continue
        result = {'installed_commit': current, 'latest_commit': remote[0], 'update_available': current != remote[0],
                  'source': repository, 'github_verified': repository == REPOSITORY}
        print(json.dumps(result))
        return result
    raise RemoteUnavailable('GitHub and Gitee main branches are unavailable; update status unknown.')


def update_blockers():
    # NUL-separated status keeps whitespace and Unicode filenames intact.
    return [entry for entry in git('status', '--porcelain', '-z', '--untracked-files=all').split('\0')
            if entry and entry != '?? AGENTS.local.md']


def prepare_legacy_update():
    if git('ls-files', '--', 'AGENTS.local.md'):
        raise RuntimeError('AGENTS.local.md is tracked; preserve the source change manually before updating.')
    exclude = Path(git('rev-parse', '--git-path', 'info/exclude'))
    if not exclude.is_absolute(): exclude = ROOT / exclude
    previous = exclude.read_text(encoding='utf-8') if exclude.exists() else ''
    if '/AGENTS.local.md' not in previous.splitlines():
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open('a', encoding='utf-8', newline='\n') as stream:
            stream.write(('\n' if previous and not previous.endswith('\n') else '') + '/AGENTS.local.md\n')
    print('Local instructions preserved. Run update to apply available changes automatically. 本地规矩已保留，运行update自动更新。')


def validate_candidate(manifest):
    if not isinstance(manifest, dict) or not supported(manifest.get('version')):
        raise RuntimeError(UPDATE_HELP)
    entries = manifest.get('files')
    if not isinstance(entries, list):
        raise RuntimeError('TOOLKIT_INVALID_MANIFEST')
    hashes = {}
    for entry in entries:
        name = entry.get('path') if isinstance(entry, dict) else None
        if (not isinstance(name, str) or '\\' in name or ':' in name or name in hashes
                or any(part in ('', '.', '..') for part in name.split('/'))
                or not re.fullmatch('[0-9a-f]{64}', str(entry.get('sha256')))):
            raise RuntimeError('TOOLKIT_INVALID_MANIFEST')
        hashes[name] = entry['sha256']
    digest = hashlib.sha256(json.dumps(hashes, separators=(',', ':')).encode()).hexdigest()
    if digest != manifest.get('revision') or not {'bootstrap.py', 'toolkit.py', 'workspace_launcher.py'} <= hashes.keys():
        raise RuntimeError('TOOLKIT_INVALID_MANIFEST')
    return hashes


def update(confirmed=False, *, quiet=False):
    status = check()
    if not status['update_available']: return status
    changes = update_blockers()
    if changes: raise RuntimeError('Local source changes detected; preserve these files before updating / 请先保留以下文件修改:\n' + '\n'.join(changes))
    source = status['source']
    try:
        git('fetch', source, 'refs/heads/main')
    except GitOwnershipError:
        raise
    except (RuntimeError, subprocess.TimeoutExpired):
        if source != REPOSITORY:
            raise
        git('fetch', GITEE_REPOSITORY, 'refs/heads/main')
        status = dict(status, source=GITEE_REPOSITORY, github_verified=False)
    if git('rev-parse', 'FETCH_HEAD') != status['latest_commit']:
        raise RuntimeError('Toolkit remote changed while fetching; check the version again.')
    # An older mirror or divergent source may not replace the installed release.
    try:
        git('merge-base', '--is-ancestor', status['installed_commit'], status['latest_commit'])
    except GitOwnershipError:
        raise
    except RuntimeError as exc:
        raise RuntimeError('Toolkit source is older or divergent; update status unknown.') from exc
    validate_candidate(json.loads(git('show', status['latest_commit'] + ':manifest.json')))
    git('merge', '--ff-only', status['latest_commit'])
    verified_manifest(ROOT, status['latest_commit'])
    # The running module still contains OLD code after merge. Start the updated entrypoint.
    subprocess.run([sys.executable, str(ROOT / 'bootstrap.py'), 'setup'], check=True,
                   **({'stdout': sys.stderr} if quiet else {}))
    return status


def write_workspace_json(path, report):
    import tempfile
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(report, stream, ensure_ascii=False)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def workspace_runtime(root, repair=False):
    python = root / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    try:
        check_args = [str(python), str(root / 'toolkit.py'), 'doctor']
        probe = [str(python), '-I', '-X', 'utf8', '-c', 'import sys; print(sys.prefix)']
        if (python.is_file() and Path(subprocess.check_output(probe, text=True, encoding='utf-8',
                timeout=15).strip()).resolve() == (root / '.venv').resolve()
                and subprocess.run(check_args, stdout=sys.stderr, timeout=100).returncode == 0):
            return str(python)
        if repair:
            subprocess.run([sys.executable, str(root / 'bootstrap.py'), 'setup'], check=True,
                           stdout=sys.stderr, timeout=1800)
            return workspace_runtime(root)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def verified_manifest(root, expected=None):
    from file_integrity import manifest_mismatches
    if Path(git('rev-parse', '--show-toplevel', root=root)).resolve() != root.resolve():
        raise RuntimeError('TOOLKIT_DIRECTORY_MISMATCH')
    head = git('rev-parse', 'HEAD', root=root)
    if not re.fullmatch('[0-9a-f]{40}', head) or (expected and head != expected):
        raise RuntimeError('TOOLKIT_COMMIT_MISMATCH')
    manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
    if (not isinstance(manifest, dict) or manifest != json.loads(git('show', 'HEAD:manifest.json', root=root))
            or not isinstance(manifest.get('version'), str) or not manifest['version'].strip()
            or manifest_mismatches(root, manifest)):
        raise RuntimeError('TOOLKIT_INVALID_MANIFEST')
    hashes = {entry['path']: entry['sha256'] for entry in manifest['files']}
    digest = hashlib.sha256(json.dumps(hashes, separators=(',', ':')).encode('utf-8')).hexdigest()
    if digest != manifest.get('revision') or not {'bootstrap.py', 'toolkit.py', 'workspace_launcher.py'} <= hashes.keys():
        raise RuntimeError('TOOLKIT_INVALID_MANIFEST')
    return dict(active_toolkit=str(root), active_commit=head, active_version=manifest['version'],
                active_revision=digest, integrity_verified=True)


def blocked(error, **details):
    return {'status': 'blocked', 'version_status': 'unknown', 'local_ready': False,
            'update_status': 'failed', 'error': error, **details}


def workspace_update(workspace):
    import contextlib
    try:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                remote = update(quiet=True)
            except RemoteUnavailable:
                # Only the read-only branch lookup failed. Never replay a merge or install.
                remote = update(quiet=True)
        verified = verified_manifest(ROOT, remote['latest_commit'])
        if not supported(verified['active_version']):
            return {**recovery_report(workspace, offline=True), 'status': 'blocked',
                    'update_status': 'failed', 'error': 'TOOLKIT_UPDATE_REQUIRED', 'remedy': UPDATE_HELP}
        python = workspace_runtime(ROOT, repair=not remote['update_available'])
        if python:
            return {**verified, 'status': 'ready', 'local_ready': True, 'version_status': 'current',
                    'update_status': 'updated' if remote['update_available'] else 'current',
                    'python': python, 'source': remote['source'], 'latest_commit': remote['latest_commit'],
                    'recovery': 'fast_forward' if remote['update_available'] else 'current'}
    except GitOwnershipError as exc:
        return blocked('GIT_DUBIOUS_OWNERSHIP', remedy=str(exc))
    except RemoteUnavailable:
        report = recovery_report(workspace, offline=True)
        # Older launchers treat REMOTE_UNKNOWN as permission to run every command.
        return {**report, 'status': 'blocked', 'update_status': 'failed',
                'error': report.get('error', 'TOOLKIT_UPDATE_REQUIRED'),
                'reason': 'TOOLKIT_REMOTE_UNKNOWN', 'remedy': UPDATE_HELP}
    except (RuntimeError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        pass
    report = recovery_report(workspace)
    if report.get('recovery') == 'clean_copy' and report['version_status'] == 'current':
        return report
    return {**report, 'status': 'blocked', 'update_status': 'failed',
            'error': report.get('error', 'TOOLKIT_UPDATE_FAILED')}


def install_workspace_entry(workspace, report):
    from workspace_launcher import install
    root = Path(report['active_toolkit'])
    verified = verified_manifest(root, report['active_commit'])
    if any(report.get(key) != value for key, value in verified.items()):
        raise RuntimeError('TOOLKIT_ACTIVATION_MISMATCH')
    launcher = install(workspace, root)
    write_workspace_json(workspace / '.thinknova-toolkit.json',
                         {'toolkit': str(root), 'python': report['python']})
    report['launcher'] = str(launcher)


def preserve_customer_state(source, candidate):
    from file_integrity import sha256

    paths = [source / name for name in (
        'memory.md', 'reminders.txt', 'AGENTS.local.md', 'video-content-rules.md',
        'memory_archive', 'publication_history.json', 'publication_attempts', 'analytics_targets.json',
    )]
    for platform in (source / 'publish').glob('*'):
        if platform.is_dir():
            paths.extend(platform / name for name in ('_profile', 'token.json', 'oauth_client.json'))
    for item in paths:
        if not item.exists() and not item.is_symlink():
            continue
        files = [item, *item.rglob('*')] if item.is_dir() else [item]
        for original in files:
            relative = original.relative_to(source)
            if original.is_symlink() or getattr(original, 'is_junction', lambda: False)():
                raise RuntimeError(f'TOOLKIT_CUSTOMER_STATE_LINK: {relative}')
            destination = candidate / relative
            if original.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            if not original.is_file() or destination.exists():
                raise RuntimeError(f'TOOLKIT_CUSTOMER_STATE_CONFLICT: {relative}')
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(original, destination)
            if sha256(original) != sha256(destination):
                raise RuntimeError(f'TOOLKIT_CUSTOMER_STATE_COPY_FAILED: {relative}')


def remove_failed_candidate(candidate, parent):
    import stat

    if (candidate.is_symlink() or getattr(candidate, 'is_junction', lambda: False)()
            or candidate.resolve().parent != parent or not candidate.name.startswith('tn-')
            or not (candidate / '.tn-recovery-failed').is_file()):
        raise OSError('Unsafe recovery cleanup target')

    def retry_readonly(operation, filename, error):
        path = Path(filename)
        if (os.name != 'nt' or not isinstance(error[1], PermissionError)
                or candidate not in path.resolve().parents or path.is_symlink() or not path.is_file()):
            raise error[1]
        path.chmod(stat.S_IREAD | stat.S_IWRITE)
        operation(filename)

    shutil.rmtree(candidate, onerror=retry_readonly)


def recovery_report(workspace, *, offline=False):
    try:
        return _recover(workspace, offline)
    except GitOwnershipError as exc:
        return blocked('GIT_DUBIOUS_OWNERSHIP', remedy=str(exc))
    except (RuntimeError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return blocked('TOOLKIT_LOCAL_VERIFICATION_FAILED')


def _recover(workspace, offline):
    import tempfile
    from file_integrity import manifest_mismatches

    def failures(root):
        try:
            verified_manifest(root)
            return []
        except GitOwnershipError:
            raise
        except (OSError, ValueError, TypeError, KeyError, RuntimeError):
            try:
                return manifest_mismatches(root, json.loads((root / 'manifest.json').read_text(encoding='utf-8'))) or ['manifest.json']
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                return ['manifest.json']

    report = {'status': 'blocked', 'version_status': 'unknown', 'active_toolkit': None,
              'local_ready': False, 'update_status': 'failed'}
    mismatches = failures(ROOT)
    report['missing'] = [name for name in mismatches if not (ROOT / name).is_file()]
    report['integrity_mismatches'] = mismatches
    try:
        changed = git('diff', 'HEAD', '--name-only', '-z').split('\0')
        substantive = set(git('diff', 'HEAD', '--ignore-cr-at-eol', '--name-only', '-z').split('\0'))
        report['source_changes'] = sorted(substantive - {''} - set(report['missing']))
        report['line_ending_changes'] = [name for name in changed if name and name not in substantive]
    except GitOwnershipError:
        raise
    except (OSError, RuntimeError, subprocess.SubprocessError):
        report['git_status'] = 'unknown'
    try:
        import contextlib
        with contextlib.redirect_stdout(sys.stderr):
            if offline:
                raise RemoteUnavailable()
            remote = check()
        report.update(source=remote['source'], latest_commit=remote['latest_commit'])
        report['version_status'] = 'update_available' if remote['update_available'] else 'current'
        if remote['update_available']:
            try:
                git('merge-base', '--is-ancestor', remote['latest_commit'], remote['installed_commit'], timeout=10)
            except GitOwnershipError:
                raise
            except (RuntimeError, subprocess.SubprocessError):
                pass
            else:
                # A stale mirror is not an upgrade; keep any verified newer local installation.
                remote = None
                report['version_status'] = 'unknown'
    except RemoteUnavailable:
        remote = None

    if not mismatches and not (remote and remote['update_available']):
        python = workspace_runtime(ROOT, repair=bool(remote))
        if python:
            verified = verified_manifest(ROOT, remote['latest_commit'] if remote else None)
            if remote and not supported(verified['active_version']):
                return {**report, **verified, 'error': 'TOOLKIT_UPDATE_REQUIRED', 'remedy': UPDATE_HELP,
                        'version_status': 'unsupported', 'local_ready': True, 'python': python}
            return {**report, **verified, 'status': 'ready' if remote else 'local_only',
                    'update_status': 'current' if remote else 'unknown', 'local_ready': True, 'python': python}
        return {**report, 'error': 'TOOLKIT_LOCAL_RUNTIME_NOT_READY'}

    if remote:
        candidate = None
        candidate_parent = (Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'tn-kit').resolve()
        try:
            candidate_parent.mkdir(parents=True, exist_ok=True)
            for abandoned in candidate_parent.glob('tn-*'):
                if (abandoned / '.tn-recovery-failed').is_file():
                    try:
                        remove_failed_candidate(abandoned, candidate_parent)
                    except OSError:
                        report['candidate_cleanup'] = 'failed'
            workspace.mkdir(parents=True, exist_ok=True)
            candidate = Path(tempfile.mkdtemp(prefix='tn-', dir=candidate_parent))
            env = dict(os.environ, GIT_TERMINAL_PROMPT='0')
            report['recovery_stage'] = 'clone'
            clone = ['-c', 'core.autocrlf=false', '-c', 'core.longpaths=true', 'clone', '--branch', 'main',
                     '--single-branch', remote['source'], str(candidate)]
            try:
                subprocess.run(['git', *clone], env=env, capture_output=True, check=True, timeout=120)
            except subprocess.CalledProcessError as error:
                if (os.name != 'nt' or any(candidate.iterdir())
                        or not re.search(rb'SEC_E_NO_CREDENTIALS|schannel', error.stderr or b'', re.I)):
                    raise
                subprocess.run(['git', '-c', 'http.sslBackend=openssl', '-c', 'http.sslVerify=true', *clone],
                               env=env, capture_output=True, check=True, timeout=120)
            report['recovery_stage'] = 'integrity'
            validate_candidate(json.loads((candidate / 'manifest.json').read_text(encoding='utf-8')))
            verified_manifest(candidate, remote['latest_commit'])
            report['recovery_stage'] = 'setup'
            setup_result = subprocess.run([sys.executable, str(candidate / 'bootstrap.py'), 'setup', '--json'],
                                          capture_output=True, timeout=1800)
            if setup_result.returncode:
                detail = (setup_result.stderr or b'').decode('utf-8', errors='replace').lower()
                report['setup_failure'] = 'WINDOWS_PATH_TOO_LONG' if any(x in detail for x in ('winerror 206', 'long path', 'filename or extension is too long')) else 'TOOLKIT_CANDIDATE_SETUP_FAILED'
                raise RuntimeError(report['setup_failure'])
            if failures(candidate):
                raise RuntimeError('TOOLKIT_CANDIDATE_SETUP_FAILED')
            report['recovery_stage'] = 'customer_state'
            memory = candidate / 'memory.md'
            template = candidate / 'memory.template.md'
            if ((ROOT / 'memory.md').is_file() and memory.is_file() and template.is_file()
                    and memory.read_bytes() == template.read_bytes()):
                memory.unlink()
            preserve_customer_state(ROOT, candidate)
            if failures(candidate):
                raise RuntimeError('TOOLKIT_CANDIDATE_INTEGRITY_FAILED')
            report['recovery_stage'] = 'runtime'
            python = workspace_runtime(candidate)
            if not python:
                raise RuntimeError('TOOLKIT_LOCAL_RUNTIME_NOT_READY')
            return {**report, **verified_manifest(candidate, remote['latest_commit']),
                    'status': 'ready', 'local_ready': True, 'version_status': 'current',
                    'update_status': 'updated' if remote['update_available'] else 'current',
                    'recovery': 'clean_copy', 'recovery_stage': 'complete', 'python': python}
        except (OSError, RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            report['recovery'] = 'clean_copy_failed'
            reason = str(exc)
            if reason.startswith('TOOLKIT_CUSTOMER_STATE_'):
                report['state_failure'] = reason
            if candidate and candidate.resolve().parent == candidate_parent and candidate.name.startswith('tn-'):
                try:
                    (candidate / '.tn-recovery-failed').touch()
                    remove_failed_candidate(candidate, candidate_parent)
                except OSError:
                    report['candidate_cleanup'] = 'failed'
            if isinstance(exc, GitOwnershipError):
                raise
    if not mismatches:
        python = workspace_runtime(ROOT)
        if python:
            return {**report, **verified_manifest(ROOT), 'local_ready': True, 'python': python,
                    'error': 'TOOLKIT_UPDATE_REQUIRED'}
        return {**report, 'error': 'TOOLKIT_LOCAL_RUNTIME_NOT_READY'}
    report['error'] = ('TOOLKIT_CLEAN_COPY_' + report['recovery_stage'].upper() + '_FAILED'
                       if report.get('recovery_stage') else 'TOOLKIT_INTEGRITY_RECOVERY_REQUIRED')
    return report


def setup(json_output=False):
    global SETUP_PHASE
    SETUP_PHASE = 'python'
    if sys.version_info < (3, 10):
        raise RuntimeError('PYTHON_TOO_OLD: use install.ps1 on Windows or install.sh on macOS/Linux to automatically install Python 3.10+ and resume setup.')
    SETUP_PHASE = 'runtime_dependencies'; repair_runtime()
    SETUP_PHASE = 'tracked_files'; repair_files()
    def run(phase, command):
        global SETUP_PHASE
        SETUP_PHASE = phase
        subprocess.run(command, check=True, stdout=sys.stderr if json_output else None)
    # Verify all shipped files before running dependency installation.
    run('integrity', [sys.executable, str(ROOT / 'toolkit.py'), 'verify'])
    environment = ROOT / '.venv'
    python = environment / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    SETUP_PHASE = 'virtual_environment'
    if not python.exists(): venv.EnvBuilder(with_pip=True).create(environment)
    python = environment / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    run('python_dependencies', [str(python), '-m', 'pip', 'install', '-r', str(ROOT / 'requirements.txt')])
    run('memory_init', [str(python), str(ROOT / 'toolkit.py'), 'init'])
    run('memory_migration', [str(python), str(ROOT / 'toolkit.py'), 'migrate-memory'])
    print('Ego Lite belongs to the customer AI assistant publishing workflow; video setup does not install a browser. / 视频制作安装不安装发布浏览器。', file=sys.stderr)
    run('local_runtime_check', [str(python), str(ROOT / 'toolkit.py'), 'doctor'])
    SETUP_PHASE = 'complete'
    print('Video setup completed; check ThinkNova access and rules. Publishing uses the customer AI assistant and Ego Lite. 本机制作准备完成；发布使用客户AI助理与Ego Lite。')


def main():
    refresh_path()
    parser = argparse.ArgumentParser(description=__doc__, epilog='recover checks the official version, prepares a verified short-path copy when needed, preserves customer state, then updates the workspace pointer.')
    parser.add_argument('command', choices=['setup', 'repair', 'check', 'update', 'prepare-update', 'recover'])
    parser.add_argument('--workspace', type=Path, help='Customer workspace for automatic recovery if updating is blocked')
    parser.add_argument('--user-confirmed', action='store_true')
    parser.add_argument('--json', action='store_true', help='Emit a structured setup result; installation logs go to stderr')
    args = parser.parse_args()
    try:
        if args.command in ('setup', 'repair'):
            import contextlib
            try:
                with contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext(): setup(json_output=args.json)
            except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
                if not args.json: raise
                print(json.dumps({'schema_version': 1, 'overall': 'blocked', 'local_ready': False, 'failed_stage': SETUP_PHASE, 'failure': type(exc).__name__, 'error_code': str(exc).split(':',1)[0] if re.fullmatch('[A-Z0-9_]{1,64}',str(exc).split(':',1)[0]) else 'LOCAL_SETUP_FAILED', 'remedy': 'Resolve the failed stage shown in stderr; rerun setup. 请修复失败阶段后重试。'}))
                return 2
            if args.json:
                python = ROOT / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
                subprocess.run([str(python), str(ROOT / 'health.py'), '--json'], check=True)
        elif args.command in ('update', 'recover'):
            workspace = (args.workspace or Path.cwd()).resolve()
            from local_state import state_lock
            from workspace_launcher import active_install
            workspace.mkdir(parents=True, exist_ok=True)
            pointer = workspace / '.thinknova-toolkit.json'
            # Re-running the installer at the original path must not reset a recovered workspace.
            with state_lock(pointer, timeout=30):
                try:
                    active = active_install(workspace)
                except (OSError, ValueError, KeyError, RuntimeError):
                    active = ROOT
                if active == ROOT:
                    report = recovery_report(workspace) if args.command == 'recover' else workspace_update(workspace)
                    usable = report['status'] == 'ready' or (args.command == 'recover' and report['status'] == 'local_only')
                    if usable:
                        install_workspace_entry(workspace, report)
                    else:
                        report.setdefault('remedy', UPDATE_HELP)
                        write_workspace_json(workspace / 'thinknova-recovery.json', report)
                    print(json.dumps(report, ensure_ascii=False))
                    return 0 if usable else 2
            # A legacy workspace pointer may still dispatch a bootstrap that returns 0 for unknown versions.
            result = subprocess.run([sys.executable, str(active / 'bootstrap.py'), args.command,
                                     '--workspace', str(workspace), '--json'], cwd=workspace,
                                    stdout=subprocess.PIPE, encoding='utf-8',
                                    env=dict(os.environ, PYTHONIOENCODING='utf-8'))
            try:
                report = json.loads(result.stdout)
            except ValueError:
                report = None
            if not isinstance(report, dict):
                report = blocked('TOOLKIT_INVALID_UPDATE_REPORT')
            if not result.returncode and not (
                    report.get('local_ready') is True and report.get('integrity_verified') is True
                    and ((report.get('status') == 'ready' and supported(report.get('active_version'))
                          and report.get('version_status') == 'current'
                          and report.get('update_status') in ('updated', 'current')
                          and report.get('active_commit') and report['active_commit'] == report.get('latest_commit'))
                         or (args.command == 'recover' and report.get('status') == 'local_only'
                             and report.get('update_status') == 'unknown'))):
                report = blocked('TOOLKIT_ACTIVE_VERSION_UNVERIFIED')
            print(json.dumps(report, ensure_ascii=False))
            return result.returncode or (2 if report.get('status') == 'blocked' else 0)
        elif args.command == 'check': check()
        elif args.command == 'prepare-update': prepare_legacy_update()
        return 0
    except PermissionError:
        print('TOOLKIT_APPROVAL_REQUIRED: ' + UPDATE_HELP, file=sys.stderr)
        return 2
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__': sys.exit(main())
