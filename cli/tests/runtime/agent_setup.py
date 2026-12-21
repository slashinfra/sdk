import fcntl
import json
import os
import pathlib
import pty
import re
import select
import subprocess
import tempfile
import termios
import time
import urllib.parse
import struct

from .fixture import BINARY, HOME, ID, error_body, frame, spawn


def claude_folder(path):
    return ''.join(character if character.isascii() and character.isalnum() else '-' for character in path)


def git(directory, *args):
    subprocess.run(['git', '-C', str(directory), *args], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def make_repo(directory):
    directory = pathlib.Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    git(directory, 'init', '-q')
    git(directory, 'config', 'user.email', 'fixture@example.com')
    git(directory, 'config', 'user.name', 'Fixture')
    (directory / 'README.md').write_text(f'fixture {directory}\n')
    git(directory, 'add', 'README.md')
    git(directory, 'commit', '-q', '-m', 'initial')
    return pathlib.Path(os.path.realpath(directory))


FAKE_CLAUDE = """#!/bin/sh
if [ "${1:-} ${2:-}" = "auth status" ]; then
    if [ -f "$HOME/.claude/.credentials.json" ]; then
        printf '{"loggedIn": true}\\n'
        exit 0
    fi
    printf '{"loggedIn": false}\\n'
    exit 1
fi
if [ "${1:-} ${2:-}" = "auth login" ]; then
    mkdir -p "$HOME/.claude"
    : > "$HOME/.claude/.credentials.json"
    exit 0
fi
exit 1
"""

FAKE_CODEX = """#!/bin/sh
case "${1:-} ${2:-}" in
    "login status")
        if [ -f "$HOME/.codex/auth.json" ] || [ -f "$HOME/.codex/.with-api-key" ]; then
            exit 0
        fi
        exit 1
        ;;
    "login --with-api-key")
        cat >/dev/null
        if [ -f "$HOME/.codex/.reject-key" ]; then
            exit 3
        fi
        mkdir -p "$HOME/.codex"
        : > "$HOME/.codex/.with-api-key"
        exit 0
        ;;
    "login --device-auth")
        mkdir -p "$HOME/.codex"
        : > "$HOME/.codex/auth.json"
        exit 0
        ;;
esac
exit 1
"""

FAKE_OPENCODE = """#!/bin/sh
case "${1:-} ${2:-}" in
    "auth list")
        if [ -f "$HOME/.local/share/opencode/auth.json" ]; then
            printf 'OpenCode  Default  stored\\n'
        else
            printf 'No authenticated integrations\\n'
        fi
        exit 0
        ;;
    "auth login")
        mkdir -p "$HOME/.local/share/opencode"
        printf '{}' > "$HOME/.local/share/opencode/auth.json"
        exit 0
        ;;
esac
exit 1
"""


class SetupFakeSvm:
    """A fake SVM that runs its jobs locally against a temporary remote home and serves the control API."""

    def __init__(self, test, remote_home, installed=('claude', 'codex', 'opencode')):
        self.test = test
        self.remote_home = pathlib.Path(os.path.realpath(remote_home))
        self.remote_home.mkdir(parents=True, exist_ok=True)
        bin_directory = pathlib.Path(test.temporary_dir('bin'))
        scripts = {'claude': FAKE_CLAUDE, 'codex': FAKE_CODEX, 'opencode': FAKE_OPENCODE}
        for agent in installed:
            script = bin_directory / agent
            script.write_text(scripts[agent])
            script.chmod(0o755)
        self.bin_directory = bin_directory
        self.requests = []
        self.terminals = []
        self.jobs = {}
        self.job_results = {}
        self.job_outputs = {}
        self.next_job = 12
        self.secrets = {}
        self.secret_values = {}
        self.svm_record = {
            'id': ID,
            'name': 'web',
            'state': 'running',
            'created_ms': 0,
            'env': {},
            'secret_injections': [],
        }

    def install(self):
        self.test.server.route = self.route
        self.test.server.on_websocket = self.terminal
        self.test.addCleanup(setattr, self.test.server, 'on_websocket', None)
        return self

    def terminal(self, path, connection):
        """The node's agent terminal: `/bin/<agent>?arg=...` runs that agent with the arguments, then closes as the program exits."""
        split = urllib.parse.urlsplit(path)
        self.terminals.append((split.path, urllib.parse.parse_qs(split.query).get('arg', [])))
        program = split.path.removeprefix('/bin/')
        arguments = urllib.parse.parse_qs(split.query).get('arg', [])
        if program in ('claude', 'codex', 'opencode'):
            subprocess.run([str(self.bin_directory / program), *arguments], env=self.remote_environment(),
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        connection.sendall(frame(2, b'LOGIN-SCREEN'))
        connection.sendall(frame(8, struct.pack('!H', 1000)))

    def remote_environment(self):
        environment = dict(os.environ)
        environment.update({
            'HOME': str(self.remote_home),
            'XDG_DATA_HOME': str(self.remote_home / '.local/share'),
            'PATH': f'{self.bin_directory}:/usr/bin:/bin:/usr/sbin:/sbin',
            'LC_ALL': 'C',
        })
        for name in ['SI_API_KEY', 'SI_PROJECT', 'SI_JSON', 'SI_TEST_SVM_ORIGIN', 'SI_CONFIG_DIR',
                     'ANTHROPIC_API_KEY', 'OPENAI_API_KEY']:
            environment.pop(name, None)
        return environment

    def run_script(self, script):
        translated = script.replace(HOME, str(self.remote_home))
        try:
            result = subprocess.run(['/bin/bash', '-c', translated], stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, env=self.remote_environment(), timeout=15)
        except subprocess.TimeoutExpired as error:
            return 124, error.stdout or b''
        return result.returncode, result.stdout

    def route(self, method, path, body):
        self.requests.append((method, path, body))
        split = urllib.parse.urlsplit(path)
        resource = split.path
        query = urllib.parse.parse_qs(split.query)
        if resource == '/svms' and method == 'GET':
            return 200, {}, {'svms': [{'id': ID, 'name': 'web', 'state': 'running'}], 'next_cursor': None}
        if resource.startswith('/svms/') and method == 'GET':
            return 200, {}, json.loads(json.dumps(self.svm_record))
        if resource.startswith('/svms/') and method == 'PATCH':
            patch = json.loads(body)
            for key in ['secret_injections', 'env']:
                if key in patch:
                    self.svm_record[key] = patch[key]
            return 200, {}, json.loads(json.dumps(self.svm_record))
        if resource == '/secrets' and method == 'GET':
            return 200, {}, [json.loads(json.dumps(value)) for value in self.secrets.values()]
        if resource == '/secrets' and method == 'POST':
            payload = json.loads(body)
            name = payload['name']
            number = len(self.secrets) + 1
            metadata = {
                'id': f'sec_{number:010d}',
                'name': name,
                'description': None,
                'version': 1,
                'created_ms': 0,
                'updated_ms': 0,
            }
            self.secrets[name] = metadata
            self.secret_values[name] = payload['value']
            return 201, {}, json.loads(json.dumps(metadata))
        if resource.startswith('/secrets/') and method == 'PUT':
            name = urllib.parse.unquote(resource[len('/secrets/'):])
            payload = json.loads(body)
            if name not in self.secrets:
                return 404, {}, error_body('not_found')
            self.secrets[name]['version'] += 1
            self.secret_values[name] = payload['value']
            return 200, {}, json.loads(json.dumps(self.secrets[name]))
        if resource == '/secret-injection-presets' and method == 'GET':
            return 200, {}, [
                {'id': 'openai', 'service': 'OpenAI', 'rules': [
                    {'domain': 'api.openai.com', 'header': 'authorization',
                     'value_prefix': 'Bearer ', 'value_format': 'raw'}]},
                {'id': 'anthropic', 'service': 'Anthropic', 'rules': [
                    {'domain': 'api.anthropic.com', 'header': 'x-api-key',
                     'value_prefix': '', 'value_format': 'raw'}]},
            ]
        if resource == '/usr/bin/job' and method == 'POST':
            args = query.get('arg', [])
            if args == ['-q']:
                number = self.next_job
                self.next_job += 1
                self.jobs[number] = body.decode()
                return 200, {}, f'{number}\n'.encode()
            if args[:1] == ['wait'] and len(args) >= 2:
                number = int(args[1])
                if number not in self.job_results:
                    code, output = self.run_script(self.jobs.get(number, ''))
                    self.job_results[number] = code
                    self.job_outputs[number] = output
                code = self.job_results[number]
                return 200, {'X-Exit-Code': str(code)}, f'job {number} exited: code {code}, 0.0s\n'.encode()
            return 404, {}, error_body('not_found')
        if method == 'GET' and resource.startswith('/var/log/jobs/') and resource.endswith('.log'):
            number = resource[len('/var/log/jobs/'):-len('.log')]
            if number.isdigit() and int(number) in self.job_outputs:
                return 200, {'Content-Type': 'text/plain; charset=utf-8', 'Accept-Ranges': 'bytes'}, self.job_outputs[int(number)]
            return 404, {}, error_body('not_found')
        if resource == '/bin/bash' and method == 'POST':
            args = query.get('arg', [])
            if args[:1] == ['-c'] and len(args) >= 2:
                code, output = self.run_script(args[1])
                return 200, {'X-Exit-Code': str(code)}, output
            return 200, {'X-Exit-Code': '1'}, b'missing command\n'
        decoded = urllib.parse.unquote(resource)
        if decoded.startswith(HOME + '/'):
            remote = self.remote_home / decoded[len(HOME) + 1:]
            if method == 'PUT':
                remote.parent.mkdir(parents=True, exist_ok=True)
                remote.write_bytes(body)
                return 201, {}, b''
            if method == 'GET':
                if remote.is_file():
                    return 200, {'Content-Type': 'application/octet-stream', 'Accept-Ranges': 'bytes'}, remote.read_bytes()
        return 404, {}, error_body('not_found')


class AgentSetupMixin:
    def temporary_dir(self, label):
        directory = tempfile.TemporaryDirectory(prefix=f'si-setup-{label}-')
        self.addCleanup(directory.cleanup)
        return pathlib.Path(os.path.realpath(directory.name))

    def setup_cli(self, *args, cwd=None, **options):
        """Runs si svm agent setup from an empty directory unless a test names one: the project memory depends on the directory."""
        return self.run_cli('svm', 'agent', 'setup', *args, cwd=cwd or str(self.temporary_dir('cwd')), **options)

    def local_home(self):
        return self.temporary_dir('home')

    def remote_home(self):
        return self.temporary_dir('remote')

    def setup_env(self, home, **extra):
        return {
            'HOME': str(home),
            'ANTHROPIC_API_KEY': '',
            'OPENAI_API_KEY': '',
            **extra,
        }

    def test_setup_copies_files_and_keeps_svm_only_files(self):
        home = self.local_home()
        claude = home / '.claude'
        (claude / 'skills/alpha').mkdir(parents=True)
        (claude / 'skills/alpha/SKILL.md').write_text('alpha skill\n')
        target = home / 'skill-store/linked'
        target.mkdir(parents=True)
        (target / 'note.md').write_text('linked skill\n')
        (claude / 'skills/linked').symlink_to(target, target_is_directory=True)
        (claude / 'CLAUDE.md').write_text('local claude\n')
        (claude / 'rules').mkdir()
        (claude / 'rules/rule.md').write_text('rule text\n')
        codex = home / '.codex'
        codex.mkdir(parents=True)
        (codex / 'AGENTS.md').write_text('local codex\n')
        (home / '.agents/skills/beta').mkdir(parents=True)
        (home / '.agents/skills/beta/SKILL.md').write_text('beta skill\n')
        (home / '.agents/skills/gamma').mkdir()
        (home / '.agents/skills/gamma/SKILL.md').write_text('gamma skill\n')
        opencode = home / '.config/opencode'
        (opencode / 'skills/delta').mkdir(parents=True)
        (opencode / 'AGENTS.md').write_text('local opencode\n')
        (opencode / 'skills/delta/SKILL.md').write_text('delta skill\n')

        remote = self.remote_home()
        (remote / '.claude/skills/alpha').mkdir(parents=True)
        (remote / '.claude/skills/alpha/SKILL.md').write_text('old alpha\n')
        (remote / '.claude/CLAUDE.md').write_text('old claude\n')
        (remote / '.claude/skills/only-svm').mkdir(parents=True)
        (remote / '.claude/skills/only-svm/SKILL.md').write_text('SVM only\n')
        (remote / '.claude').mkdir(exist_ok=True)
        (remote / '.claude/.credentials.json').write_text('{}')
        (remote / '.codex').mkdir(parents=True)
        (remote / '.codex/auth.json').write_text('{}')
        svm = SetupFakeSvm(self, remote).install()
        result = self.setup_cli('web', '--agent', 'claude', '--agent', 'codex',
                              '--agent', 'opencode', '--yes', piped=True,
                              environment=self.setup_env(home))
        self.assertEqual(result.stdout.decode(), (
            'set up on web:\n'
            '  Claude Code  2 skills, CLAUDE.md, rules, no project memory (not in a repository); signed in\n'
            '  Codex        2 skills, AGENTS.md; signed in\n'
            '  OpenCode     1 skill, AGENTS.md; not signed in: si svm shell web, then opencode auth login\n'
        ))
        self.assertEqual(result.stderr, b'')
        self.assertEqual((remote / '.claude/skills/alpha/SKILL.md').read_text(), 'alpha skill\n')
        linked = remote / '.claude/skills/linked'
        self.assertFalse(linked.is_symlink())
        self.assertEqual((linked / 'note.md').read_text(), 'linked skill\n')
        self.assertEqual((remote / '.claude/CLAUDE.md').read_text(), 'local claude\n')
        self.assertEqual((remote / '.claude/rules/rule.md').read_text(), 'rule text\n')
        self.assertEqual((remote / '.claude/skills/only-svm/SKILL.md').read_text(), 'SVM only\n')
        self.assertEqual((remote / '.codex/AGENTS.md').read_text(), 'local codex\n')
        self.assertEqual((remote / '.agents/skills/beta/SKILL.md').read_text(), 'beta skill\n')
        self.assertEqual((remote / '.agents/skills/gamma/SKILL.md').read_text(), 'gamma skill\n')
        self.assertEqual((remote / '.config/opencode/AGENTS.md').read_text(), 'local opencode\n')
        self.assertEqual((remote / '.config/opencode/skills/delta/SKILL.md').read_text(), 'delta skill\n')
        self.assertEqual(list((remote / '.cache/si/agent-setup').glob('*.tar.gz')), [])
        self.assertTrue(any(method == 'PUT' and path.startswith(HOME + '/.cache/si/agent-setup/')
                            and path.endswith('.tar.gz') for method, path, _ in svm.requests))
        self.assertTrue(any('tar -xzf' in script for script in svm.jobs.values()))

        large_home = self.local_home()
        (large_home / '.claude').mkdir(parents=True)
        with (large_home / '.claude/CLAUDE.md').open('wb') as handle:
            handle.truncate(96 * 1024 * 1024)
        remote_large = self.remote_home()
        large_svm = SetupFakeSvm(self, remote_large).install()
        failed = self.setup_cli('web', '--agent', 'claude', '--yes',
                              piped=True, code=1, environment=self.setup_env(large_home))
        self.assertIn(b'the files are larger than the 95 MiB upload limit; remove large files from the skills folders',
                      failed.stderr)
        for method, path, _body in large_svm.requests:
            self.assertFalse(method == 'PUT' and path.startswith(HOME + '/'))
            self.assertFalse(path.startswith('/usr/bin/job'))

    def test_setup_maps_project_memory_to_the_svm_path(self):
        home = self.local_home()
        repo = make_repo(home / 'projects' / 'My App')
        nested = repo / 'nested'
        nested.mkdir()
        local_top = pathlib.Path(subprocess.check_output(
            ['git', 'rev-parse', '--show-toplevel'], cwd=repo, text=True).strip())
        local_folder = claude_folder(str(local_top))
        memory = home / '.claude/projects' / local_folder / 'memory'
        memory.mkdir(parents=True)
        (memory / 'MEMORY.md').write_text('remember this\n')
        (memory / 'notes').mkdir()
        (memory / 'notes/extra.md').write_text('extra memory\n')
        (home / '.claude/CLAUDE.md').write_text('claude\n')

        remote = self.remote_home()
        (remote / '.claude').mkdir(parents=True)
        (remote / '.claude/.credentials.json').write_text('{}')
        SetupFakeSvm(self, remote).install()
        result = self.setup_cli('web', '--agent', 'claude', '--yes',
                              piped=True, cwd=str(nested), environment=self.setup_env(home))
        relative = local_top.relative_to(home).as_posix()
        target_folder = claude_folder(f'{HOME}/{relative}')
        target = remote / '.claude/projects' / target_folder / 'memory'
        self.assertEqual((target / 'MEMORY.md').read_text(), 'remember this\n')
        self.assertEqual((target / 'notes/extra.md').read_text(), 'extra memory\n')
        self.assertEqual(list((remote / '.claude/projects').iterdir()), [target.parent])
        self.assertIn('project memory (2 files)', result.stdout.decode())

        outside = self.temporary_dir('outside')
        remote_outside = self.remote_home()
        SetupFakeSvm(self, remote_outside).install()
        result = self.setup_cli('web', '--agent', 'claude', '--yes',
                              piped=True, cwd=str(outside), environment=self.setup_env(home))
        self.assertEqual(result.returncode, 0)
        self.assertFalse((remote_outside / '.claude/projects').exists())
        self.assertTrue((remote_outside / '.claude/CLAUDE.md').is_file())

    def test_setup_sends_keys_through_the_vault(self):
        home = self.local_home()
        (home / '.codex').mkdir(parents=True)
        (home / '.codex/AGENTS.md').write_text('codex\n')
        remote = self.remote_home()
        svm = SetupFakeSvm(self, remote).install()
        svm.svm_record['secret_injections'] = [
            {'domain': 'api.github.com', 'header': 'authorization', 'secret_id': 'sec_old',
             'value_prefix': 'Bearer ', 'value_format': 'raw'}]
        svm.svm_record['env'] = {'KEEP': '1'}
        key = 'sk-openai-fixture-secret-key-0123456789'
        environment = self.setup_env(home, OPENAI_API_KEY=key)
        result = self.setup_cli('web', '--agent', 'codex', '--yes',
                              piped=True, environment=environment)
        self.assertEqual(result.stdout.decode(), (
            'set up on web:\n'
            '  Codex  AGENTS.md; OpenAI key through the vault\n'
        ))
        secret_post = next(body for method, path, body in svm.requests
                           if method == 'POST' and urllib.parse.urlsplit(path).path == '/secrets')
        self.assertEqual(json.loads(secret_post), {'name': 'openai-api-key', 'value': key})
        self.assertEqual(svm.secret_values['openai-api-key'], key)
        patch = next(body for method, path, body in svm.requests
                     if method == 'PATCH' and urllib.parse.urlsplit(path).path == '/svms/web')
        patch_body = json.loads(patch)
        self.assertEqual(patch_body['env'], {'KEEP': '1', 'OPENAI_API_KEY': 'injected'})
        self.assertEqual(patch_body['secret_injections'], [
            {'domain': 'api.github.com', 'header': 'authorization', 'secret_id': 'sec_old',
             'value_prefix': 'Bearer ', 'value_format': 'raw'},
            {'domain': 'api.openai.com', 'header': 'authorization',
             'secret_id': svm.secrets['openai-api-key']['id'],
             'value_prefix': 'Bearer ', 'value_format': 'raw'},
        ])
        key_bytes = key.encode()
        for method, path, body in svm.requests:
            resource = urllib.parse.urlsplit(path).path
            if method == 'PATCH':
                self.assertNotIn(key_bytes, body)
            if path.startswith('/usr/bin/job'):
                self.assertNotIn(key_bytes, body)
            if method == 'PUT' and resource.startswith(HOME + '/'):
                self.assertNotIn(key_bytes, body)
        self.assertIn('printf injected | codex login --with-api-key', svm.jobs.values())
        self.assertNotIn(b'not signed in', result.stdout)

        svm.requests.clear()
        again = self.setup_cli('web', '--agent', 'codex', '--yes',
                             piped=True, environment=environment)
        self.assertEqual(again.returncode, 0)
        replace = next(body for method, path, body in svm.requests
                       if method == 'PUT' and urllib.parse.urlsplit(path).path == '/secrets/openai-api-key')
        self.assertEqual(json.loads(replace), {'value': key})
        second_patch = json.loads(next(body for method, path, body in svm.requests
                                       if method == 'PATCH'
                                       and urllib.parse.urlsplit(path).path == '/svms/web'))
        self.assertEqual(len(second_patch['secret_injections']), 2)
        self.assertEqual(second_patch['env'], {'KEEP': '1', 'OPENAI_API_KEY': 'injected'})

    def test_setup_yes_lists_logins_without_running_them(self):
        home = self.local_home()
        (home / '.claude').mkdir(parents=True)
        (home / '.claude/CLAUDE.md').write_text('claude\n')
        (home / '.codex').mkdir()
        (home / '.codex/AGENTS.md').write_text('codex\n')
        (home / '.config/opencode').mkdir(parents=True)
        (home / '.config/opencode/AGENTS.md').write_text('opencode\n')
        remote = self.remote_home()
        svm = SetupFakeSvm(self, remote).install()
        result = self.setup_cli('web', '--yes', piped=True,
                              environment=self.setup_env(home))
        self.assertEqual(result.stdout.decode(), (
            'set up on web:\n'
            '  Claude Code  CLAUDE.md, no project memory (not in a repository); not signed in: si svm shell web, then claude auth login\n'
            '  Codex        AGENTS.md; not signed in: si svm shell web, then codex login --device-auth\n'
            '  OpenCode     AGENTS.md; not signed in: si svm shell web, then opencode auth login\n'
        ))
        for script in svm.jobs.values():
            self.assertNotIn('auth login', script)
            self.assertNotIn('device-auth', script)
        self.assertFalse(any(method == 'GET' and urllib.parse.urlsplit(path).path == '/bin/bash'
                             for method, path, _ in svm.requests))

        remote_missing = self.remote_home()
        SetupFakeSvm(self, remote_missing, installed=('claude', 'codex')).install()
        missing = self.setup_cli('web', '--agent', 'opencode', '--yes',
                               piped=True, environment=self.setup_env(home))
        self.assertEqual(missing.stdout.decode(), (
            'set up on web:\n'
            '  OpenCode  AGENTS.md; not installed on web\n'
        ))

    def test_setup_without_terminal_needs_yes(self):
        home = self.local_home()
        self.server.requests.clear()
        result = self.setup_cli('web', '--agent', 'claude', piped=True,
                              code=2, environment=self.setup_env(home))
        self.assertEqual(result.stdout, b'')
        self.assertEqual(result.stderr,
                         b'error: add --yes to set up without questions (invalid_arguments)\n'
                         b'  fix: run si svm agent setup --help\n'
                         b'  docs: https://slashinfra.com/docs/cli/svm.md\n')
        self.assertEqual(self.server.requests, [])

    def test_setup_dry_run_writes_nothing(self):
        home = self.local_home()
        (home / '.claude').mkdir(parents=True)
        (home / '.claude/CLAUDE.md').write_text('new claude\n')
        (home / '.codex').mkdir()
        (home / '.codex/AGENTS.md').write_text('new codex\n')
        remote = self.remote_home()
        (remote / '.claude').mkdir(parents=True)
        (remote / '.claude/CLAUDE.md').write_text('old claude\n')
        (remote / '.codex').mkdir()
        (remote / '.codex/only.txt').write_text('keep\n')
        svm = SetupFakeSvm(self, remote).install()
        environment = self.setup_env(home, OPENAI_API_KEY='sk-dry-run-secret')
        result = self.setup_cli('web', '--agent', 'claude', '--agent', 'codex',
                              '--dry-run', piped=True, environment=environment)
        self.assertEqual(result.stdout.decode(), (
            'would set up on web:\n'
            '  Claude Code  CLAUDE.md, no project memory (not in a repository); would sign in\n'
            '  Codex        AGENTS.md; would send the OpenAI key through the vault\n'
            'to run it: si svm agent setup web --agent claude --agent codex --yes\n'
        ))
        self.assertEqual((remote / '.claude/CLAUDE.md').read_text(), 'old claude\n')
        self.assertFalse((remote / '.codex/AGENTS.md').exists())
        self.assertEqual((remote / '.codex/only.txt').read_text(), 'keep\n')
        for method, path, _body in svm.requests:
            resource = urllib.parse.urlsplit(path).path
            self.assertFalse(method == 'PUT' and resource.startswith(HOME + '/'))
            self.assertFalse(resource.startswith('/secrets'))
            self.assertFalse(method == 'PATCH')
            self.assertFalse(path.startswith('/usr/bin/job'))

        svm.requests.clear()
        dry_json = self.setup_cli('web', '--agent', 'claude', '--agent', 'codex',
                                '--dry-run', '--yes', '--json', piped=True, environment=environment)
        payload = json.loads(dry_json.stdout)
        self.assertEqual(set(payload), {'svm', 'agents', 'bytes', 'seconds', 'dry_run'})
        self.assertEqual((payload['svm'], payload['dry_run']), ('web', True))
        self.assertGreater(payload['bytes'], 0)
        self.assertEqual([row['agent'] for row in payload['agents']], ['claude', 'codex'])
        self.assertEqual(payload['agents'][1]['login'], 'key')
        self.assertIsNone(payload['agents'][1]['next'])
        for method, path, body in svm.requests:
            resource = urllib.parse.urlsplit(path).path
            self.assertFalse(method == 'PUT' and resource.startswith(HOME + '/'))
            self.assertFalse(resource.startswith('/secrets'))
            self.assertFalse(method == 'PATCH')
            self.assertFalse(path.startswith('/usr/bin/job'))

    def test_setup_without_files_exits_zero(self):
        home = self.local_home()
        remote = self.remote_home()
        svm = SetupFakeSvm(self, remote).install()
        key = 'sk-openai-fixture-secret-key-0123456789'
        environment = self.setup_env(home, OPENAI_API_KEY=key)
        result = self.setup_cli('web', '--agent', 'codex', '--yes',
                              piped=True, environment=environment)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.decode(), (
            'set up on web:\n'
            '  Codex  nothing; OpenAI key through the vault\n'
        ))
        self.assertEqual(svm.secret_values['openai-api-key'], key)
        self.assertTrue(any(method == 'PATCH' and urllib.parse.urlsplit(path).path == '/svms/web'
                            for method, path, _ in svm.requests))
        for method, path, _body in svm.requests:
            self.assertFalse(method == 'PUT' and urllib.parse.urlsplit(path).path.startswith(HOME + '/'))
        svm.requests.clear()
        dry = self.setup_cli('web', '--agent', 'codex', '--dry-run', '--yes',
                           piped=True, environment=environment)
        self.assertEqual(dry.returncode, 0)
        self.assertEqual(dry.stdout.decode(), (
            'would set up on web:\n'
            '  Codex  nothing; would send the OpenAI key through the vault\n'
            'to run it: si svm agent setup web --agent codex --yes\n'
        ))
        for method, path, _body in svm.requests:
            resource = urllib.parse.urlsplit(path).path
            self.assertFalse(method == 'PUT' and resource.startswith(HOME + '/'))
            self.assertFalse(resource.startswith('/secrets'))
            self.assertFalse(method == 'PATCH')
            self.assertFalse(path.startswith('/usr/bin/job'))

    def test_setup_selects_agents_found_and_requires_one(self):
        home = self.local_home()
        (home / '.claude').mkdir(parents=True)
        (home / '.claude/CLAUDE.md').write_text('claude\n')
        remote = self.remote_home()
        SetupFakeSvm(self, remote).install()
        environment = self.setup_env(home)
        result = self.setup_cli('web', '--yes', piped=True,
                              environment=environment)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.decode(), (
            'set up on web:\n'
            '  Claude Code  CLAUDE.md, no project memory (not in a repository); not signed in: si svm shell web, then claude auth login\n'
        ))
        dry = self.setup_cli('web', '--dry-run', '--yes', piped=True,
                           environment=environment)
        self.assertEqual(dry.returncode, 0)
        self.assertEqual(dry.stdout.decode(), (
            'would set up on web:\n'
            '  Claude Code  CLAUDE.md, no project memory (not in a repository); would sign in\n'
            'to run it: si svm agent setup web --agent claude --yes\n'
        ))
        empty_home = self.local_home()
        self.server.requests.clear()
        for flags in [('--yes',), ('--dry-run', '--yes')]:
            with self.subTest(flags=flags):
                missing = self.setup_cli('web', *flags, piped=True,
                                       code=2, environment=self.setup_env(empty_home))
                self.assertEqual(missing.stdout, b'')
                self.assertEqual(missing.stderr.decode(), (
                    'error: no coding agent found on this computer; name one with --agent (invalid_arguments)\n'
                    '  fix: run si svm agent setup --help\n'
                    '  docs: https://slashinfra.com/docs/cli/svm.md\n'
                ))
                self.assertEqual(self.server.requests, [])

    def test_setup_opencode_signed_in_single_line(self):
        home = self.local_home()
        (home / '.config/opencode').mkdir(parents=True)
        (home / '.config/opencode/AGENTS.md').write_text('opencode\n')
        remote = self.remote_home()
        (remote / '.local/share/opencode').mkdir(parents=True)
        (remote / '.local/share/opencode/auth.json').write_text('{}')
        SetupFakeSvm(self, remote).install()
        result = self.setup_cli('web', '--agent', 'opencode', '--yes',
                              piped=True, environment=self.setup_env(home))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.decode(), (
            'set up on web:\n'
            '  OpenCode  AGENTS.md; signed in\n'
        ))

    def test_setup_codex_key_login_failure_is_reported(self):
        home = self.local_home()
        (home / '.codex').mkdir(parents=True)
        (home / '.codex/AGENTS.md').write_text('codex\n')
        remote = self.remote_home()
        (remote / '.codex').mkdir(parents=True)
        (remote / '.codex/.reject-key').write_text('reject\n')
        key = 'sk-openai-fixture-secret-key-0123456789'
        SetupFakeSvm(self, remote).install()
        result = self.setup_cli('web', '--agent', 'codex', '--yes',
                              piped=True, code=1,
                              environment=self.setup_env(home, OPENAI_API_KEY=key))
        self.assertEqual(result.stdout, b'')
        self.assertIn(b'codex login --with-api-key failed on web (exit 3)', result.stderr)

    def test_setup_patch_failure_hints_svm_get(self):
        home = self.local_home()
        (home / '.codex').mkdir(parents=True)
        (home / '.codex/AGENTS.md').write_text('codex\n')
        remote = self.remote_home()
        svm = SetupFakeSvm(self, remote).install()
        original = svm.route
        def fail_patch(method, path, body):
            if method == 'PATCH' and urllib.parse.urlsplit(path).path == '/svms/web':
                svm.requests.append((method, path, body))
                return 404, {}, error_body('profile_not_found')
            return original(method, path, body)
        self.server.route = fail_patch
        result = self.setup_cli('web', '--agent', 'codex', '--yes',
                              piped=True, code=4,
                              environment=self.setup_env(home, OPENAI_API_KEY='sk-patch-failure'))
        self.assertIn(b'fix: run si svm get web', result.stderr)
        self.assertNotIn(b'si svm toolsets', result.stderr)

    def _pty_session(self, arguments, cwd, environment):
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 80, 0, 0))
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        child = spawn(arguments, stdin=slave, stdout=slave, stderr=slave, cwd=str(cwd), env=environment)
        self.addCleanup(lambda: child.kill() if child.poll() is None else None)
        return master, child

    def _pty_expect(self, master, child, needle, timeout=10):
        output = b''
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            index = output.find(needle)
            if index >= 0:
                return output, index + len(needle)
            ready, _, _ = select.select([master], [], [], max(0, deadline - time.monotonic()))
            if ready:
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    chunk = b''
                if not chunk:
                    break
                output += chunk
            elif child.poll() is not None:
                break
        self.fail(f'{needle!r} not seen in pty output: {output.decode("utf-8", "replace")}')

    def _pty_finish(self, master, child, timeout=10):
        output = b''
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            ready, _, _ = select.select([master], [], [], 0.1)
            if ready:
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    chunk = b''
                if not chunk:
                    if child.poll() is not None:
                        break
                    continue
                output += chunk
            elif child.poll() is not None:
                break
        child.wait(timeout=5)
        return child.returncode, output

    def test_setup_wizard_pty(self):
        home = self.local_home()
        (home / '.claude').mkdir(parents=True)
        (home / '.claude/CLAUDE.md').write_text('claude\n')
        (home / '.codex').mkdir()
        (home / '.codex/AGENTS.md').write_text('codex\n')
        cwd = self.temporary_dir('cwd')
        remote = self.remote_home()
        SetupFakeSvm(self, remote).install()
        environment = {**self.environment, **self.setup_env(home, OPENAI_API_KEY='sk-picker-fixture')}
        master, child = self._pty_session(
            [BINARY, 'svm', 'agent', 'setup', 'web', '--dry-run'], cwd, environment)
        prompt, _consumed = self._pty_expect(master, child, b'not on this computer')
        os.write(master, b'\r')
        code, rest = self._pty_finish(master, child)
        self.assertEqual(code, 0)
        text = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', (prompt + rest).decode('utf-8', 'replace'))
        text = text.replace('\r\n', '\n').replace('\r', '\n')
        picker = text[:text.index('would set up on web:')]
        self.assertIn('Claude Code  CLAUDE.md, no project memory (not in a repository)\n', picker)
        self.assertIn('Codex        AGENTS.md, OpenAI API key\n', picker)
        self.assertIn('OpenCode     not on this computer\n', picker)
        self.assertIn('? Agents to set up Claude Code, Codex\n', picker)
        result_lines = text[text.index('would set up on web:'):].splitlines()
        self.assertIn('  Claude Code  CLAUDE.md, no project memory (not in a repository); would sign in', result_lines)
        self.assertIn('  Codex        AGENTS.md; would send the OpenAI key through the vault', result_lines)
        self.assertFalse(any(line.startswith('  OpenCode') for line in result_lines))

        remote_escape = self.remote_home()
        escape_svm = SetupFakeSvm(self, remote_escape).install()
        master, child = self._pty_session([BINARY, 'svm', 'agent', 'setup', 'web'], cwd, environment)
        self._pty_expect(master, child, b'Agents to set up')
        os.write(master, b'\x1b')
        code, _ = self._pty_finish(master, child)
        self.assertEqual(code, 130)
        self.assertEqual(escape_svm.requests, [])

    def test_setup_runs_each_login_in_the_agents_terminal(self):
        logins = [('claude', '.claude/CLAUDE.md', 'Claude Code  CLAUDE.md, no project memory (not in a repository)', ['auth', 'login']),
                  ('codex', '.codex/AGENTS.md', 'Codex  AGENTS.md', ['login', '--device-auth']),
                  ('opencode', '.config/opencode/AGENTS.md', 'OpenCode  AGENTS.md', ['auth', 'login'])]
        for agent, doc, summary, arguments in logins:
            with self.subTest(agent=agent):
                home = self.local_home()
                (home / doc).parent.mkdir(parents=True)
                (home / doc).write_text('doc\n')
                svm = SetupFakeSvm(self, self.remote_home()).install()
                environment = {**self.environment, **self.setup_env(home)}
                master, child = self._pty_session([BINARY, 'svm', 'agent', 'setup', 'web', '--agent', agent],
                                                  self.temporary_dir('cwd'), environment)
                code, output = self._pty_finish(master, child)
                text = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', output.decode('utf-8', 'replace')).replace('\r\n', '\n')
                self.assertEqual(code, 0, text)
                self.assertEqual(svm.terminals, [(f'/bin/{agent}', arguments)])
                self.assertIn(f'  {summary}; signed in\n', text)
                # The login draws only on the alternate screen; the result is printed after this screen is back.
                enter, login = output.index(b'\x1b[?1049h'), output.index(b'LOGIN-SCREEN')
                leave, result = output.rindex(b'\x1b[?1049l'), output.index(b'set up on web:')
                self.assertLess(enter, login)
                self.assertLess(login, leave)
                self.assertLess(leave, result)

    def test_setup_without_an_svm_names_the_default_svm(self):
        home = self.local_home()
        (home / '.codex').mkdir(parents=True)
        (home / '.codex/AGENTS.md').write_text('codex\n')
        SetupFakeSvm(self, self.remote_home()).install()
        self.run_cli('svm', 'default', 'web')
        result = self.setup_cli('--agent', 'codex', '--yes', piped=True, environment=self.setup_env(home))
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        lines = result.stdout.decode().splitlines()
        self.assertEqual(lines[0], 'set up on web:')
        self.assertEqual(lines[1], '  Codex  AGENTS.md; not signed in: si svm shell web, then codex login --device-auth')

    def test_setup_skip_key_keeps_the_key_and_repeats_in_the_command(self):
        home = self.local_home()
        (home / '.codex').mkdir(parents=True)
        (home / '.codex/AGENTS.md').write_text('codex\n')
        svm = SetupFakeSvm(self, self.remote_home()).install()
        key = 'sk-openai-skip-fixture-0123456789'
        environment = self.setup_env(home, OPENAI_API_KEY=key)
        for flags, header in [(('--yes',), 'set up on web:'), (('--dry-run',), 'would set up on web:')]:
            with self.subTest(flags=flags):
                svm.requests.clear()
                result = self.setup_cli('web', '--agent', 'codex', '--skip-key', 'openai', *flags,
                                        piped=True, environment=environment)
                self.assertEqual(result.returncode, 0)
                lines = result.stdout.decode().splitlines()
                self.assertEqual(lines[0], header)
                self.assertTrue(lines[1].startswith('  Codex  AGENTS.md; '), lines)
                self.assertEqual(lines[2:], ['to run it: si svm agent setup web --agent codex --skip-key openai --yes']
                                 if '--dry-run' in flags else [])
                self.assertNotIn('vault', lines[1])
                self.assertEqual([path for method, path, _ in svm.requests if method in ('POST', 'PUT', 'PATCH')
                                  and urllib.parse.urlsplit(path).path.startswith(('/secrets', '/svms/'))], [])
                self.assertEqual(svm.secret_values, {})
