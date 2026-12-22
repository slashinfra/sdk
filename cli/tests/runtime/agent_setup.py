import json
import os
import pathlib
import struct
import subprocess
import tempfile
import urllib.parse

from .fixture import HOME, ID, error_body, frame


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

