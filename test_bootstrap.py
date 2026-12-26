"""Offline installation/update regressions. No installs, accounts or publishing."""
import tempfile
import hashlib
import json
import io
import contextlib
import subprocess
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch
import bootstrap
import toolkit
import workspace_launcher


def fixture_manifest():
    hashes = {name: hashlib.sha256(b'fixture').hexdigest()
              for name in ('bootstrap.py', 'toolkit.py', 'workspace_launcher.py')}
    return json.dumps(dict(version='thinknova-automation-toolkit-v3.1.96',
        revision=hashlib.sha256(json.dumps(hashes, separators=(',', ':')).encode()).hexdigest(),
        files=[dict(path=k, sha256=v) for k, v in hashes.items()]))


def verified_report():
    return dict(active_version='3.1.96', active_commit='a' * 40, latest_commit='a' * 40,
                active_revision='b' * 64, local_ready=True, integrity_verified=True, update_status='current')


class BootstrapTests(unittest.TestCase):
    def test_missing_runtime_is_repaired(self):
        available = {'git': '/git', 'node': '/node', 'ffmpeg': None, 'ffprobe': None}
        def install(name):
            self.assertEqual(name, 'ffmpeg')
            available['ffmpeg'] = '/ffmpeg'; available['ffprobe'] = '/ffprobe'
        with patch.object(bootstrap, 'refresh_path'), patch.object(bootstrap.shutil, 'which', side_effect=lambda name: available.get(name)), patch.object(bootstrap.subprocess, 'check_output', return_value='v22.0.0'), patch.object(bootstrap, 'install_missing', side_effect=install) as repair:
            bootstrap.repair_runtime()
            repair.assert_called_once_with('ffmpeg')

    def test_failed_runtime_repair_never_reports_ready(self):
        with patch.object(bootstrap, 'refresh_path'), patch.object(bootstrap.shutil, 'which', return_value=None), patch.object(bootstrap, 'install_missing'):
            with self.assertRaisesRegex(RuntimeError, 'REPAIR_NOT_EFFECTIVE'):
                bootstrap.repair_runtime()

    def test_restore_only_missing_tracked_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'AGENTS.md').write_text('customer edits', encoding='utf-8')
            with patch.object(bootstrap, 'ROOT', root), patch.object(bootstrap, 'git', side_effect=['AGENTS.md\0missing.py', '']) as git:
                bootstrap.repair_files()
                self.assertEqual(git.call_args_list[-1].args, ('restore', '--source=HEAD', '--worktree', '--', 'missing.py'))
                self.assertEqual((root / 'AGENTS.md').read_text(encoding='utf-8'), 'customer edits')

    def test_update_without_confirmation_fast_forwards(self):
        with patch.object(bootstrap, 'check', return_value={'update_available': True, 'latest_commit': 'abc', 'installed_commit': 'old', 'source': bootstrap.GITEE_REPOSITORY}), patch.object(bootstrap, 'git', side_effect=['', '', 'abc', '', '']) as git, patch.object(bootstrap.subprocess, 'run') as setup:
            git.side_effect = ['', '', 'abc', '', fixture_manifest(), '']
            with patch.object(bootstrap, 'verified_manifest'):
                bootstrap.update(False)
            self.assertEqual(git.call_args_list[-1].args, ('merge', '--ff-only', 'abc'))
            setup.assert_called_once()

    def test_local_changes_block_update(self):
        with patch.object(bootstrap, 'check', return_value={'update_available': True}), patch.object(bootstrap, 'git', return_value=' M AGENTS.md') as git:
            with self.assertRaisesRegex(RuntimeError, 'Local source changes'):
                bootstrap.update(True)
            self.assertEqual(git.call_count, 1)

    def test_confirmed_update_fast_forwards(self):
        with patch.object(bootstrap, 'check', return_value={'update_available': True, 'latest_commit': 'abc', 'installed_commit': 'old', 'source': bootstrap.GITEE_REPOSITORY}), patch.object(bootstrap, 'git', side_effect=['', '', 'abc', '', '']) as git, patch.object(bootstrap.subprocess, 'run') as fresh_setup:
            git.side_effect = ['', '', 'abc', '', fixture_manifest(), '']
            with patch.object(bootstrap, 'verified_manifest'):
                bootstrap.update(True)
            self.assertEqual(git.call_args_list[-1].args, ('merge', '--ff-only', 'abc'))
            fresh_setup.assert_called_once_with([bootstrap.sys.executable, str(bootstrap.ROOT / 'bootstrap.py'), 'setup'], check=True)

    def test_candidate_floor_and_revision_before_merge(self):
        status = dict(update_available=True, latest_commit='abc', installed_commit='old',
                      source=bootstrap.REPOSITORY)
        for manifest in (fixture_manifest().replace('3.1.96', '3.1.95'),
                         fixture_manifest().replace('3.1.96', '3.1.96-beta'),
                         fixture_manifest().replace('toolkit.py', 'other.py')):
            with patch.object(bootstrap, 'check', return_value=status), patch.object(
                    bootstrap, 'git', side_effect=['', '', 'abc', '', manifest]) as git:
                with self.assertRaisesRegex(RuntimeError, 'UPDATE_REQUIRED|INVALID_MANIFEST'):
                    bootstrap.update()
                self.assertEqual(git.call_args.args, ('show', 'abc:manifest.json'))
        self.assertTrue(workspace_launcher.supported('3.1.100'))

    def test_github_fetch_fallback_must_match_announced_commit(self):
        status = dict(update_available=True, latest_commit='abc', installed_commit='old',
                      source=bootstrap.REPOSITORY)
        with patch.object(bootstrap, 'check', return_value=status), patch.object(
                bootstrap, 'git', side_effect=['', RuntimeError('offline'), '', 'other']) as git:
            with self.assertRaisesRegex(RuntimeError, 'changed while fetching'):
                bootstrap.update()
            git.assert_any_call('fetch', bootstrap.GITEE_REPOSITORY, 'refs/heads/main')

    def test_zip_rejects_stale_or_unlisted_files_before_install(self):
        import update
        import zipfile
        url = 'https://api.thinknova.top/api/v1/mcp/toolkit/download'
        for version, extra in [('3.1.95', False), ('3.1.96', True), ('3.1.96', False)]:
            stream = io.BytesIO()
            stream.url = url
            with zipfile.ZipFile(stream, 'w') as archive:
                archive.writestr('manifest.json', fixture_manifest().replace('3.1.96', version))
                for entry in json.loads(fixture_manifest())['files']:
                    archive.writestr(entry['path'], b'fixture')
                if extra:
                    archive.writestr('unlisted.py', b'fixture')
            digest = hashlib.sha256(stream.getvalue()).hexdigest()
            stream.seek(0)
            with tempfile.TemporaryDirectory() as directory, patch.object(
                    update.urllib.request, 'urlopen', return_value=stream):
                target = Path(directory) / 'install'
                if extra or version == '3.1.95':
                    with self.assertRaises((RuntimeError, ValueError)):
                        update.install(url, digest, target)
                    self.assertFalse(target.exists())
                else:
                    update.install(url, digest, target)
                    self.assertTrue((target / 'toolkit.py').exists())

    def test_network_failure_is_not_latest(self):
        with patch.object(bootstrap, 'git', side_effect=[str(bootstrap.ROOT), bootstrap.REPOSITORY, 'abc', RuntimeError('offline'), '']):
            with self.assertRaisesRegex(RuntimeError, 'update status unknown'): bootstrap.check()

    def test_workspace_bounded_remote_retry(self):
        with patch.object(bootstrap, 'update', side_effect=bootstrap.RemoteUnavailable()), patch.object(
                bootstrap, 'recovery_report', return_value={}) as recover:
            result = bootstrap.workspace_update(bootstrap.ROOT)
            self.assertEqual(bootstrap.update.call_count, 2)
            recover.assert_called_once_with(bootstrap.ROOT, offline=True)
            self.assertEqual(result['reason'], 'TOOLKIT_REMOTE_UNKNOWN')
            self.assertEqual(result['status'], 'blocked')

    def test_gitee_fallback_identifies_mirror_and_fetches_exact_commit(self):
        revision = 'a' * 40
        lookup = [str(bootstrap.ROOT), bootstrap.REPOSITORY, 'b' * 40, RuntimeError('offline'), f'{revision} refs/heads/main']
        with patch.object(bootstrap, 'git', side_effect=lookup):
            result = bootstrap.check()
        self.assertFalse(result['github_verified'])
        self.assertEqual(result['source'], bootstrap.GITEE_REPOSITORY)
        with patch.object(bootstrap, 'check', return_value=result), patch.object(
                bootstrap, 'git', side_effect=['', '', 'different']) as git:
            with self.assertRaisesRegex(RuntimeError, 'changed while fetching'):
                bootstrap.update()
            git.assert_any_call('fetch', bootstrap.GITEE_REPOSITORY, 'refs/heads/main')

    def test_plain_update_recovers_the_current_workspace_and_installs_the_active_entry(self):
        import contextlib
        import io
        import json
        import sys

        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory).resolve()
            ready = {'status': 'ready', 'active_toolkit': 'verified-official-copy'}
            output = io.StringIO()
            with patch.object(Path, 'cwd', return_value=workspace), patch.object(sys, 'argv', ['bootstrap.py', 'update']), \
                 patch.object(bootstrap, 'workspace_update', return_value=ready) as recovery, \
                 patch.object(bootstrap, 'install_workspace_entry') as activate, contextlib.redirect_stdout(output):
                self.assertEqual(bootstrap.main(), 0)
            recovery.assert_called_once_with(workspace)
            activate.assert_called_once_with(workspace, ready)
            self.assertEqual(json.loads(output.getvalue()), ready)

    def test_workspace_update_falls_back_when_legacy_install_cannot_merge(self):
        with patch.object(bootstrap, 'update', side_effect=RuntimeError('local changes')), patch.object(
                bootstrap, 'recovery_report', return_value={'status': 'ready', 'active_toolkit': 'clean',
                'version_status': 'current', 'recovery': 'clean_copy'}) as recover:
            workspace = Path('customer workspace')
            self.assertEqual(bootstrap.workspace_update(workspace)['active_toolkit'], 'clean')
            recover.assert_called_once_with(workspace)

    def test_offline_ready_requires_working_local_runtime(self):
        with patch.object(bootstrap, 'verified_manifest', return_value={}), patch.object(
                bootstrap, 'check', side_effect=bootstrap.RemoteUnavailable()), patch.object(
                bootstrap, 'workspace_runtime', side_effect=[None, 'verified-python']) as runtime:
            blocked = bootstrap.recovery_report(Path('customer workspace'))
            ready = bootstrap.recovery_report(Path('customer workspace'))
        self.assertEqual(blocked['error'], 'TOOLKIT_LOCAL_RUNTIME_NOT_READY')
        self.assertEqual(ready['version_status'], 'unknown')
        self.assertEqual(ready['python'], 'verified-python')
        self.assertEqual(ready['status'], 'local_only')
        self.assertFalse(runtime.call_args.kwargs['repair'])

    def test_workspace_launcher_runs_recovered_toolkit_instead_of_old_copy(self):
        import json
        import sys
        from workspace_launcher import install

        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / 'customer project'
            old = Path(directory) / 'old toolkit'
            new = Path(directory) / 'new toolkit'
            old.mkdir()
            new.mkdir()
            launcher = install(workspace, bootstrap.ROOT)
            bootstrap.write_workspace_json(workspace / '.thinknova-toolkit.json', {'toolkit': str(old)})
            report = {**verified_report(), 'status': 'ready', 'version_status': 'current', 'active_toolkit': str(new),
                      'python': sys.executable}
            (old / 'bootstrap.py').write_text('print(' + repr(json.dumps(report)) + ')', encoding='utf-8')
            (old / 'toolkit.py').write_text('raise AssertionError("old copy ran")', encoding='utf-8')
            (new / 'toolkit.py').write_text(
                'import sys; from pathlib import Path; print(Path.cwd().name, *sys.argv[1:])', encoding='utf-8')
            process = subprocess.run([sys.executable, str(launcher), 'film', 'with spaces.json'],
                                     capture_output=True, text=True, encoding='utf-8', check=True)
            self.assertEqual(process.stdout.strip(), 'customer project film with spaces.json')
            self.assertIn(str(new), process.stderr)
            report['version_status'] = 'update_available'
            (old / 'bootstrap.py').write_text('print(' + repr(json.dumps(report)) + ')', encoding='utf-8')
            blocked = subprocess.run([sys.executable, str(launcher), 'film', 'with spaces.json'],
                                     capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(blocked.returncode, 2)
            self.assertIn('TOOLKIT_UPDATE_REQUIRED', blocked.stderr)
            self.assertEqual(blocked.stdout, '')

    def test_workspace_install_preserves_user_owned_launcher(self):
        from workspace_launcher import install

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '.thinknova-run.py'
            path.write_text('customer code', encoding='utf-8')
            with self.assertRaisesRegex(RuntimeError, 'TOOLKIT_LAUNCHER_CONFLICT'):
                install(path.parent, bootstrap.ROOT)
            self.assertEqual(path.read_text(encoding='utf-8'), 'customer code')

    def test_direct_film_command_checks_for_updates_and_follows_active_pointer(self):
        import json
        import sys

        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / 'customer project'
            old = Path(directory) / 'previous toolkit'
            new = Path(directory) / 'active toolkit'
            for path in (workspace, old, new):
                path.mkdir()
            for name in ('toolkit.py', 'workspace_launcher.py', 'local_state.py', 'file_integrity.py', 'quality_policy.py', 'cli_output95.py'):
                shutil.copyfile(bootstrap.ROOT / name, old / name)
            report = {**verified_report(), 'status': 'ready', 'version_status': 'current',
                      'active_toolkit': str(new), 'python': sys.executable}
            for path in (old, new):
                (path / 'bootstrap.py').write_text(
                    'import sys; print(__file__, file=sys.stderr); print(' + repr(json.dumps(report)) + ')',
                    encoding='utf-8')
            (new / 'toolkit.py').write_text(
                'import sys; from pathlib import Path; print(Path.cwd().name, *sys.argv[1:])', encoding='utf-8')
            command = [sys.executable, str(old / 'toolkit.py'), 'film', 'with spaces.json']
            for expected_root in (old, new):
                if expected_root == new:
                    bootstrap.write_workspace_json(workspace / '.thinknova-toolkit.json', {'toolkit': str(new)})
                process = subprocess.run(command, cwd=workspace, capture_output=True, text=True,
                                         encoding='utf-8', check=True)
                self.assertEqual(process.stdout.strip(), 'customer project film with spaces.json')
                self.assertIn(str(expected_root / 'bootstrap.py'), process.stderr)
                self.assertIn('3.1.96', process.stderr)
            report['active_toolkit'] = str(old)
            bootstrap.write_workspace_json(workspace / '.thinknova-toolkit.json', {'toolkit': str(old)})
            (old / 'bootstrap.py').write_text(
                'import sys; print("bootstrap-called", file=sys.stderr); print(' + repr(json.dumps(report)) + ')',
                encoding='utf-8')
            process = subprocess.run(command[:-1], cwd=workspace, capture_output=True, text=True,
                                     encoding='utf-8', timeout=10)
            self.assertEqual(process.returncode, 2)
            self.assertEqual(process.stderr.count('bootstrap-called'), 1)
            self.assertIn('required: job', process.stderr)

    def test_first_init_preserves_memory(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = Path(directory) / 'memory.md'
            with patch.object(toolkit, 'MEMORY', memory):
                toolkit.init()
                memory.write_text('Customer memory', encoding='utf-8')
                toolkit.init()
                self.assertEqual(memory.read_text(encoding='utf-8'), 'Customer memory')


class WorkspaceVerificationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.workspace = self.root / 'workspace'
        hashes = {}
        for name in ('bootstrap.py', 'toolkit.py', 'workspace_launcher.py'):
            (self.root / name).write_bytes(b'fixture')
            hashes[name] = hashlib.sha256(b'fixture').hexdigest()
        revision = hashlib.sha256(json.dumps(hashes, separators=(',', ':')).encode()).hexdigest()
        self.manifest = json.dumps(dict(version='3.1.96', revision=revision,
            files=[dict(path=k, sha256=v) for k, v in hashes.items()]))
        (self.root / 'manifest.json').write_text(self.manifest, encoding='utf-8')
        self.remote = dict(source=bootstrap.REPOSITORY, installed_commit='b' * 40,
                           latest_commit='a' * 40, update_available=True)
        def git(*args, **kwargs):
            if args[0] == 'diff': return ''
            if args[0] == 'show': return self.manifest
            if args[0] == 'rev-parse': return str(self.root) if args[1] == '--show-toplevel' else 'a' * 40
            raise AssertionError(args)
        patches = [patch.object(bootstrap, 'ROOT', self.root), patch.object(bootstrap, 'git', side_effect=git),
                   patch.object(bootstrap, 'workspace_runtime', return_value=bootstrap.sys.executable)]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def run_cli(self, command):
        output = io.StringIO()
        with patch.object(bootstrap.sys, 'argv', ['bootstrap.py', command, '--workspace', str(self.workspace)]), \
                contextlib.redirect_stdout(output):
            code = bootstrap.main()
        return code, json.loads(output.getvalue())

    def test_offline_update_blocks_recover_is_local_only(self):
        with patch.object(bootstrap, 'check', side_effect=bootstrap.RemoteUnavailable()):
            code, report = self.run_cli('update')
            self.assertEqual((code, report['status'], report['update_status']), (2, 'blocked', 'failed'))
            self.assertTrue(report['local_ready'])
            self.assertFalse((self.workspace / '.thinknova-toolkit.json').exists())
            code, recovered = self.run_cli('recover')
            self.assertEqual((code, recovered['status'], recovered['version_status']), (0, 'local_only', 'unknown'))
        result = subprocess.CompletedProcess([], 2, stdout=json.dumps(report))
        for args in (['film'], ['film-writing'], ['daily-film'], ['run-day'], ['film-replacement'],
                     ['film-worklist', '.', '--intent=new'], ['film-worklist', '.', '--int', 'new']):
            with patch.object(subprocess, 'run', return_value=result) as run:
                with self.assertRaisesRegex(RuntimeError, 'TOOLKIT_UPDATE_REQUIRED'):
                    workspace_launcher.dispatch(self.workspace, args)
                run.assert_called_once()
        for exit_code in (0, 1, 2):
            with patch.object(subprocess, 'run', side_effect=[result, subprocess.CompletedProcess([], exit_code)]):
                self.assertEqual(workspace_launcher.dispatch(
                    self.workspace, ['film-resume', 'job.json', '--compact']), exit_code)
        with patch.object(subprocess, 'run', return_value=result) as run, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(report['reason'], 'TOOLKIT_REMOTE_UNKNOWN')
            with self.assertRaisesRegex(RuntimeError, 'UPDATE_REQUIRED'):
                workspace_launcher.dispatch(self.workspace, ['check-update'])
            run.assert_called_once()

    def test_stale_remote_current_only_allows_local_lookup(self):
        self.manifest = self.manifest.replace('3.1.96', '3.1.95')
        (self.root / 'manifest.json').write_text(self.manifest, encoding='utf-8')
        with patch.object(bootstrap, 'check', return_value={**self.remote, 'update_available': False}):
            code, report = self.run_cli('update')
        self.assertEqual((code, report['error']), (2, 'TOOLKIT_UPDATE_REQUIRED'))
        result = subprocess.CompletedProcess([], code, stdout=json.dumps(report))
        with patch.object(subprocess, 'run', side_effect=[result, subprocess.CompletedProcess([], 0)]):
            self.assertEqual(workspace_launcher.dispatch(self.workspace,
                ['film-worklist', '.', '--intent', 'continue'], fallback_root=self.root), 0)
        with patch.object(subprocess, 'run', return_value=result) as run:
            with self.assertRaisesRegex(RuntimeError, 'UPDATE_REQUIRED'):
                workspace_launcher.dispatch(self.workspace, ['film'], fallback_root=self.root)
            run.assert_called_once()

    def test_damage_or_wrong_directory_never_runs_offline(self):
        with patch.object(bootstrap, 'check', side_effect=bootstrap.RemoteUnavailable()):
            with patch.object(bootstrap, 'git', return_value=str(self.root.parent)):
                self.assertFalse(self.run_cli('update')[1]['local_ready'])
            (self.root / 'toolkit.py').write_bytes(b'damaged')
            code, report = self.run_cli('recover')
            self.assertEqual(code, 2)
            self.assertIn('toolkit.py', report['integrity_mismatches'])
            bootstrap.workspace_runtime.assert_not_called()

    def test_post_merge_failure_cannot_become_ready_by_rechecking_head(self):
        with patch.object(bootstrap, 'update', side_effect=subprocess.CalledProcessError(1, 'setup')), \
                patch.object(bootstrap, 'check', return_value={**self.remote, 'update_available': False}):
            code, report = self.run_cli('update')
            self.assertEqual((code, report['status'], report['update_status']), (2, 'blocked', 'failed'))

    def test_legacy_pointer_cannot_forward_false_success(self):
        old = self.root / 'legacy'
        old.mkdir()
        (old / 'bootstrap.py').write_text('print(\'{"status":"ready","version_status":"unknown"}\')', encoding='utf-8')
        bootstrap.write_workspace_json(self.workspace / '.thinknova-toolkit.json', {'toolkit': str(old)})
        for command in ('update', 'recover'):
            code, report = self.run_cli(command)
            self.assertEqual((code, report['status']), (2, 'blocked'))

    def test_verified_success_records_actual_release(self):
        with patch.object(bootstrap, 'update', return_value=self.remote):
            code, report = self.run_cli('update')
            self.assertEqual((code, report['update_status'], report['active_version']), (0, 'updated', '3.1.96'))
            self.assertEqual(report['active_commit'], self.remote['latest_commit'])
            self.assertEqual(report['active_toolkit'], str(self.root))
            self.assertTrue(report['integrity_verified'])
            with self.assertRaisesRegex(RuntimeError, 'COMMIT_MISMATCH'):
                bootstrap.verified_manifest(self.root, 'f' * 40)
            (self.root / 'manifest.json').write_text(self.manifest.replace('3.1.96', 'fake'), encoding='utf-8')
            with self.assertRaisesRegex(RuntimeError, 'INVALID_MANIFEST'):
                bootstrap.verified_manifest(self.root)


class RealGitUpdateTests(unittest.TestCase):
    def test_dubious_ownership_is_redacted_and_never_bypassed(self):
        failure = subprocess.CompletedProcess([], 128, stderr='fatal: dubious ownership PRIVATE_USER S-1-5-21 SECRET')
        with patch.object(subprocess, 'run', return_value=failure) as run:
            for action in (bootstrap.workspace_update, bootstrap.recovery_report):
                report = action(Path.cwd())
                self.assertEqual(report['error'], 'GIT_DUBIOUS_OWNERSHIP')
                self.assertNotRegex(json.dumps(report), 'PRIVATE_USER|S-1-5-21|SECRET')
                self.assertIn('owner', report['remedy'])
            self.assertNotIn('safe.directory', str(run.call_args_list))

    def test_runtime_repair_must_recheck_environment(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(subprocess, 'run') as setup:
            self.assertIsNone(bootstrap.workspace_runtime(Path(directory), repair=True))
            setup.assert_called_once()

    def test_local_instructions_and_source_protection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def run(*args):
                return subprocess.check_output(['git', *args], cwd=root).decode('utf-8').strip()
            run('init', '-q'); run('config', 'user.name', 'Fixture'); run('config', 'user.email', 'fixture@example.invalid')
            run('config', 'core.excludesFile', str(root / '.git/info/exclude'))
            (root / 'source.txt').write_text('original', encoding='utf-8')
            run('add', 'source.txt'); run('commit', '-qm', 'fixture')
            local = root / 'AGENTS.local.md'; local.write_text('客户规矩', encoding='utf-8')
            exclude = root / '.git/info/exclude'
            before = exclude.read_text(encoding='utf-8')
            with patch.object(bootstrap, 'ROOT', root):
                self.assertEqual(bootstrap.update_blockers(), [])
                self.assertIn('?? AGENTS.local.md', run('status', '--porcelain'))
                bootstrap.prepare_legacy_update(); bootstrap.prepare_legacy_update()
                self.assertEqual(run('status', '--porcelain'), '')
                self.assertTrue(exclude.read_text(encoding='utf-8').startswith(before))
                self.assertEqual(exclude.read_text(encoding='utf-8').count('/AGENTS.local.md'), 1)
                self.assertEqual(local.read_text(encoding='utf-8'), '客户规矩')
                (root / 'source.txt').write_text('customer change', encoding='utf-8')
                (root / '客户 文件.txt').write_text('keep', encoding='utf-8')
                blockers = bootstrap.update_blockers()
                self.assertTrue(any('source.txt' in entry for entry in blockers))
                self.assertTrue(any('客户 文件.txt' in entry for entry in blockers))
                with patch.object(bootstrap, 'check', return_value={'update_available': True}):
                    with self.assertRaisesRegex(RuntimeError, 'source.txt'): bootstrap.update(True)
                run('add', '-f', 'AGENTS.local.md'); run('commit', '-qm', 'tracked-local')
                with self.assertRaisesRegex(RuntimeError, 'tracked'): bootstrap.prepare_legacy_update()
                local.write_text('tracked change', encoding='utf-8')
                self.assertTrue(any('AGENTS.local.md' in entry for entry in bootstrap.update_blockers()))


class RealGitFastForwardTests(unittest.TestCase):
    def test_update_preserves_customer_state_and_restarts_setup(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory); upstream = parent / 'upstream'; upstream.mkdir()
            def run(cwd, *args):
                return subprocess.check_output(['git', *args], cwd=cwd, stderr=subprocess.DEVNULL).decode('utf-8').strip()
            run(upstream, 'init', '-q', '-b', 'main'); run(upstream, 'config', 'user.name', 'Fixture'); run(upstream, 'config', 'user.email', 'fixture@example.invalid')
            (upstream / 'source.txt').write_text('old', encoding='utf-8')
            run(upstream, 'add', '.'); run(upstream, 'commit', '-qm', 'initial')
            customer = parent / 'customer'; run(parent, 'clone', '-q', str(upstream), str(customer))
            (customer / 'AGENTS.local.md').write_text('preserve customer', encoding='utf-8')
            for entry in json.loads(fixture_manifest())['files']:
                (upstream / entry['path']).write_bytes(b'fixture')
            (upstream / 'manifest.json').write_text(fixture_manifest(), encoding='utf-8')
            run(upstream, 'add', '.')
            (upstream / 'source.txt').write_text('new', encoding='utf-8'); run(upstream, 'add', 'source.txt'); run(upstream, 'commit', '-qm', 'update')
            latest = run(upstream, 'rev-parse', 'HEAD')
            installed = run(customer, 'rev-parse', 'HEAD')
            original = subprocess.run
            with patch.object(bootstrap, 'ROOT', customer), patch.object(bootstrap, 'check', return_value={'update_available':True, 'latest_commit':latest, 'installed_commit':installed, 'source':str(upstream)}), patch.object(bootstrap.subprocess, 'run', wraps=subprocess.run) as processes:
                # Mock only setup, leaving every Git operation real.
                def execute(command, **kwargs):
                    if command[0] == bootstrap.sys.executable: return subprocess.CompletedProcess(command, 0)
                    return original(command, **kwargs)
                processes.side_effect = execute
                bootstrap.update()
                self.assertEqual((customer / 'source.txt').read_text(encoding='utf-8'), 'new')
                self.assertEqual((customer / 'AGENTS.local.md').read_text(encoding='utf-8'), 'preserve customer')
                self.assertEqual(processes.call_args_list[-1].args[0], [bootstrap.sys.executable, str(customer / 'bootstrap.py'), 'setup'])


if __name__ == '__main__': unittest.main()
