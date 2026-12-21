import json
import pathlib
import re
import socket
import subprocess
import time
import urllib

from .fixture import (
    BINARY,
    ERRORS_PAGE,
    ERROR_MESSAGES,
    HOME,
    ID,
    USER_AGENT,
    api_error,
    error_body,
    run,
    svm_rows,
)


class CliSurfaceMixin:
    def test_skill_prints_the_embedded_file_without_config_or_network(self):
        skill = (pathlib.Path(__file__).resolve().parents[3] / 'skills' / 'si' / 'SKILL.md').read_bytes()
        self.environment.pop('SI_API_KEY', None)
        self.environment.pop('SI_TELEMETRY', None)
        self.environment.pop('SI_PROJECT', None)
        origin = 'http://127.0.0.1:' + str(self.server.server_port)
        self.environment['SI_CONFIG_DIR'] = str(pathlib.Path(self.home.name) / 'missing')
        self.environment['SI_TELEMETRY_URL'] = origin + '/'
        self.environment['SI_TEST_DOWNLOAD_ORIGIN'] = origin
        self.server.requests.clear()
        self.server.token_requests.clear()
        output = self.run_cli('skill', piped=True)
        self.assertEqual(output.stdout, skill)
        self.assertEqual(output.stderr, b'')
        deadline = time.monotonic() + .4
        while time.monotonic() < deadline and not (self.server.requests or self.server.token_requests):
            time.sleep(.02)
        self.assertEqual(self.server.requests, [])
        self.assertEqual(self.server.token_requests, [])

    def test_exact_command_surface_and_help(self):
        expected = json.loads((pathlib.Path(__file__).parent/'command-surface.json').read_text())
        actual = json.loads(self.run_cli('--cli-schema').stdout)
        # The pool, node and storage commands stay callable but hidden from the public surface.
        hidden = {'org pool', 'org node', 'org storage'}
        def normalize(command):
            command['flags']=sorted((flag for flag in command['flags'] if flag['name'] not in ['-h','--help','--pool'] and (command['path']=='' or flag['name'] not in ['--json','--project'])),key=lambda flag:flag['name'])
            command['commands']=sorted([normalize(child) for child in command['commands'] if child['path'] not in hidden],key=lambda child:child['path'])
            return command
        self.assertEqual(normalize(actual),normalize(expected))
        def check_help(command):
            help = self.run_cli(*command['path'].split(),'--help').stdout.decode()
            self.assertIn('--help',help)
            runs = not command['commands'] or command['path'] == 'svm inbox'
            if runs:
                for flag in command['flags']: self.assertIn(flag['name'],help)
            elif command['path']:
                self.assertIn('Commands:', help)
            else:
                self.assertIn('All commands as JSON: si --cli-schema', help)
            output = command.get('output')
            if output and output['json'] != 'stream' and command['path']:
                lines = help.splitlines()
                start = lines.index(next(line for line in lines if line.startswith('Output: ')))
                self.assertTrue(lines[start].endswith(' record') or lines[start].endswith(' records'), lines[start])
                schema_line = lines.index(next(line for line in lines[start:] if line.startswith('  schema: ')))
                self.assertTrue(lines[schema_line].startswith('  schema: si schema '), lines[schema_line])
                properties = lines[start + 1:schema_line]
                self.assertTrue(properties, lines[start])
                for line in properties:
                    self.assertTrue(line.startswith('  '), line)
                    self.assertLessEqual(len(line), 100, line)
            for child in command['commands']: check_help(child)
        check_help(actual)
        # The commands that act on one SVM name it SVM in their usage line: optional for `use` (the picker) and for the default SVM elsewhere.
        for command, usage in [('svm default', '[SVM]'), ('svm start', '[SVM]'), ('svm rm', '[SVM]'), ('svm exec', '[SVM]'), ('svm shell', '[SVM]'),
                               ('svm port forward', '[SVM]'), ('svm port ls', '[SVM]'), ('svm job ls', '[SVM]'), ('svm snapshot create', '[SVM]'),
                               ('svm inbox enable', '[SVM]'), ('svm agent sessions', '[SVM]'), ('svm sleep', '<SVM> [MODE]'),
                               ('svm schedule ls', '[SVM]'), ('svm service ls', '[SVM]'), ('svm service start', '[SVM]'),
                               ('svm service add', '[SVM]'), ('svm terminal ls', '[SVM]'), ('svm terminal read', '[SVM]')]:
            with self.subTest(command=command):
                line = next(line for line in self.run_cli(*command.split(), '--help').stdout.decode().splitlines() if line.startswith('Usage:'))
                self.assertIn(f'si {command} [OPTIONS] {usage}', line)

    def test_cli_schema_describes_commands(self):
        schema = json.loads(self.run_cli('--cli-schema').stdout)
        commands = {}
        def collect(command):
            commands[command['path']] = command
            for child in command['commands']: collect(child)
        collect(schema)
        for command in commands.values(): self.assertTrue(command['about'],command['path'])
        create = commands['svm create']
        self.assertIn('--name',[flag['name'] for flag in create['flags']])
        self.assertEqual(create['examples'], """At a terminal it prints the name; piped or with --json it prints the record.
Other commands take the name (or the id); host is the address, url opens the browser terminal.

Examples:
  si svm create --name web
  si svm create --name db --image postgres:17
  si svm create --name web --dockerfile .
  si svm exec web -- uname -a
  NAME=$(si svm create --json | jq -r .name)
  si svm default web            # later commands may omit the SVM""")
        grant = commands['svm grant create']
        self.assertIn(f"si svm grant create build-1 --method GET --path '{HOME}/out/**'",grant['examples'])
        name = next(flag for flag in commands['svm schedule add']['flags'] if flag['name'] == '--name')
        self.assertTrue(name['help'])
        self.assertNotIn('org pool',commands)

    def test_help_sections(self):
        lines = self.run_cli('--help').stdout.decode().splitlines()
        self.assertEqual(lines[0], 'si: the /infra CLI. An SVM is a VM in the cloud that comes set up for agents; si creates SVMs and runs commands, files, jobs, ports, services and coding agents on them.')
        self.assertNotIn('SlashInfra', '\n'.join(lines))
        self.assertIn('Usage: si [--json] [--project PROJECT] <command>', lines)
        titles = ['SVMs:', 'Organization:', 'Account and CLI:']
        positions = [lines.index(title) for title in titles]
        self.assertEqual(positions, sorted(positions))
        self.assertTrue(lines[positions[1] - 1] == '')
        self.assertTrue(lines[positions[2] - 1] == '')
        schema = json.loads(self.run_cli('--cli-schema').stdout)
        expected = {}
        def collect(command):
            path = command['path']
            if path and (not command['commands'] or path in {'svm inbox', 'skill'}):
                expected[path] = command['about']
            for child in command['commands']:
                collect(child)
        collect(schema)
        actual = {}
        for title in titles:
            index = lines.index(title) + 1
            while index < len(lines) and lines[index].strip():
                line = lines[index]
                self.assertTrue(line.startswith('  '), line)
                body = line[2:]
                path, about = re.split(r' {2,}', body, maxsplit=1)
                actual[path] = about
                if title == 'SVMs:':
                    self.assertTrue(path == 'svm' or path.startswith('svm '), path)
                elif title == 'Organization:':
                    self.assertTrue(path == 'org' or path.startswith('org '), path)
                else:
                    self.assertFalse(path.startswith('svm '), path)
                    self.assertFalse(path.startswith('org '), path)
                index += 1
            self.assertEqual(lines[index], '')
        self.assertEqual(actual, expected)
        for line in ['Each command: si <command> --help (flags, examples, JSON fields)',
                     'All commands as JSON: si --cli-schema',
                     'Docs: https://slashinfra.com/docs/reference/cli.md']:
            self.assertIn(line, lines)

    def test_hints_name_real_commands(self):
        schema = json.loads(self.run_cli('--cli-schema').stdout)
        paths = set()
        def collect(command):
            paths.add(command['path'])
            for child in command['commands']: collect(child)
        collect(schema)
        # The pool, node and storage commands are hidden from the schema but their hints still name them.
        paths |= {'org pool','org node','org storage'}
        source = pathlib.Path(__file__).resolve().parents[2] / 'src'
        for file in sorted(source.glob('*.rs')):
            for match in re.finditer(r'run si ([a-z-]+(?: [a-z-]+)?)', file.read_text()):
                words = match.group(1).split()
                with self.subTest(file=file.name, hint=match.group(0)):
                    self.assertIn(words[0], paths)
                    if len(words) == 2 and not words[1].startswith('-') and words[1] not in {'to', 'or', 'and', 'after', 'again'}:
                        self.assertIn(' '.join(words), paths)

    def test_user_agent_and_cli_outdated(self):
        self.server.route = lambda *args: (200, {}, {'svms': [], 'next_cursor': None})
        self.run_cli('svm', 'ls', '--json')
        headers = {key.lower(): value for key, value in self.server.requests[-1][2].items()}
        self.assertEqual(headers['user-agent'], USER_AGENT)
        self.server.route = lambda *args: (426, {}, error_body('cli_outdated'))
        refused = self.run_cli('svm', 'ls', code=1)
        self.assertEqual(refused.stderr, api_error('cli_outdated', fix='run `si update`'))
        refused = self.run_cli('--json', 'svm', 'ls', code=1)
        body = json.loads(refused.stderr)
        self.assertEqual((body['error'], body['code']), (ERROR_MESSAGES['cli_outdated'], 'cli_outdated'))
        self.assertEqual((body['fix'], body['docs']), ('run `si update`', ERRORS_PAGE + 'cli_outdated'))

    def test_ls_label_filter(self):
        row = {'id': ID, 'name': 'web', 'compute_mode': 'shared', 'memory_mib': 2048, 'cpu_millis': 1000,
               'state': 'running', 'created_ms': 0}
        self.server.route = lambda *args: (200, {}, {'svms': [row], 'next_cursor': None})
        self.run_cli('svm', 'ls', '--label', 'app=web', '--label', 'tier=api')
        method, path, _, _ = self.server.requests[-1]
        self.assertEqual(method, 'GET')
        self.assertEqual(urllib.parse.urlsplit(path).path, '/svms')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(path).query),
                         {'label.app': ['web'], 'label.tier': ['api']})
        self.assertEqual(self.run_cli('svm', 'list', '--json').stdout, self.run_cli('svm', 'ls', '--json').stdout)

    def test_completion_svm_names(self):
        rows = [{'id': ID, 'name': 'web'}, {'id': '9876543210'}]
        self.server.route = lambda *args: (200, {}, {'svms': rows, 'next_cursor': None})
        for command in (['si', 'svm', 'default'], ['si', 'svm', 'exec']):
            with self.subTest(command=' '.join(command)):
                completed = self.complete([*command, ''], 3)
                self.assertEqual(completed.returncode, 0, completed.stderr.decode())
                self.assertEqual(completed.stderr, b'')
                values = completed.stdout.decode().splitlines()
                self.assertTrue({ID, '9876543210', 'web'} <= set(values))
                self.assertEqual(values.count('web'), 1)

    def test_completion_project_names(self):
        self.server.route = lambda *args: (200, {}, [{'id': 'prj_1', 'name': 'alpha'}, {'id': 'prj_2', 'name': 'beta'}])
        completed = self.complete(['si', '--project', ''], 2)
        self.assertEqual(completed.returncode, 0, completed.stderr.decode())
        self.assertEqual(completed.stderr, b'')
        values = completed.stdout.decode().splitlines()
        self.assertTrue({'alpha', 'beta'} <= set(values))
        self.assertNotIn('prj_1', values)

    def test_completion_subcommands(self):
        completed = self.complete(['si', 'sv'], 1)
        self.assertEqual(completed.returncode, 0, completed.stderr.decode())
        self.assertEqual(completed.stdout.decode().splitlines(), ['svm'])
        completed = self.complete(['si', 'svm', 'st'], 2)
        self.assertEqual(completed.returncode, 0, completed.stderr.decode())
        self.assertEqual(set(completed.stdout.decode().splitlines()), {'start', 'stop'})

    def test_completion_survives_a_down_api(self):
        probe = socket.socket()
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
        probe.close()
        self.environment['SI_API_URL'] = 'http://127.0.0.1:' + str(port)
        started = time.monotonic()
        completed = self.complete(['si', 'svm', 'default', ''], 3)
        elapsed = time.monotonic() - started
        self.assertEqual(completed.returncode, 0, completed.stderr.decode())
        self.assertNotIn(ID.encode(), completed.stdout)
        self.assertNotIn(b'9876543210', completed.stdout)
        self.assertEqual(completed.stderr, b'')
        self.assertLess(elapsed, 3)

    def test_completion_copy_paths(self):
        listing = [{'name': 'notes.md', 'type': 'file'}, {'name': 'site', 'type': 'dir'}]
        def route(method, path, body):
            if path.startswith('/svms?'): return 200, {}, {'svms': svm_rows(), 'next_cursor': None}
            if path == HOME + '/': return 200, {'Content-Type': 'application/json'}, listing
            return 404, {}, error_body('not_found')
        self.server.route = route
        local = pathlib.Path(self.home.name)
        (local/'report.txt').write_bytes(b'')
        (local/'reports').mkdir()
        (local/'other.txt').write_bytes(b'')
        (local/'.config').mkdir()
        (local/'.config/bashbox').mkdir()
        def values(word, position, environment=None):
            words = ['si', 'svm', 'cp', word] if position == 2 else ['si', 'svm', 'cp', 'a.md', word]
            completed = self.complete(words, position + 1, cwd=local, environment=environment)
            self.assertEqual(completed.returncode, 0, completed.stderr.decode())
            self.assertEqual(completed.stderr, b'')
            return completed.stdout.decode().splitlines()
        for position in (2, 3):
            with self.subTest(position=position):
                self.assertEqual(values('rep', position), ['report.txt', 'reports/'])
                self.assertIn('web:', values('', position))
                self.assertIn('other.txt', values('', position))
                # A local ~ completes as the absolute home: zsh escapes a candidate that starts with ~.
                self.assertEqual(values('~/.con', position, {'HOME': self.home.name}), [self.home.name + '/.config/'])
                # The remote home is the SVM's; `si svm cp` expands a completed `web:~/` to it.
                self.assertEqual(values('web:~/', position), ['web:~/notes.md', 'web:~/site/'])
                self.assertEqual(values('web:' + HOME + '/', position), ['web:' + HOME + '/notes.md', 'web:' + HOME + '/site/'])
                self.assertEqual(values('web:', position), ['web:notes.md', 'web:site/'])

    def test_completion_copy_paths_wake_nothing_and_survive_a_down_api(self):
        self.server.route = lambda method, path, body: (200, {}, {'svms': svm_rows(), 'next_cursor': None})
        completed = self.complete(['si', 'svm', 'cp', 'api:' + HOME + '/'], 3)
        self.assertEqual(completed.returncode, 0, completed.stderr.decode())
        self.assertEqual(completed.stdout, b'')
        self.assertEqual([request[1] for request in self.server.requests if not request[1].startswith('/svms?')], [])
        probe = socket.socket()
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
        probe.close()
        self.environment['SI_API_URL'] = 'http://127.0.0.1:' + str(port)
        (pathlib.Path(self.home.name)/'report.txt').write_bytes(b'')
        completed = self.complete(['si', 'svm', 'cp', 'rep'], 3, cwd=self.home.name)
        self.assertEqual(completed.returncode, 0, completed.stderr.decode())
        self.assertEqual(completed.stdout.decode().splitlines(), ['report.txt'])
        self.assertEqual(completed.stderr, b'')

    def test_completion_flag_values(self):
        lists = {
            '/projects': [{'id': 'prj_1', 'name': 'alpha'}],
            '/ssh-keys': [{'id': 'key_1', 'name': 'laptop'}],
            '/snapshots': [{'id': 'snp_1', 'name': 'nightly'}],
            '/profiles': [{'id': 'prf_1', 'name': 'ci'}],
            '/connections': [{'id': 'conn_0123456789', 'account': 'octo-org'}],
            '/secrets': [{'id': 'sec_1', 'name': 'token'}],
            '/storage/connections': [{'id': 'stc_0123456789'}],
            '/pools': [{'id': 'pool_1', 'name': 'eu-pool'}],
            '/nodes': [{'name': 'node-a'}],
            '/toolsets': {'items': [{'name': 'node'}, {'name': 'python'}, {'name': 'browser'}]},
        }
        def route(method, path, body):
            if path.startswith('/svms?'): return 200, {}, {'svms': svm_rows(), 'next_cursor': None}
            return (200, {}, lists[path]) if path in lists else (404, {}, error_body('not_found'))
        self.server.route = route
        for words, expected in [
            (['svm', 'create', '--size', ''], ['2g', '4g', '8g', '16g']),
            (['svm', 'create', '--sleep', ''], ['auto', 'off']),
            (['svm', 'sleep', 'web', ''], ['auto', 'off']),
            (['svm', 'create', '--ssh-key', ''], ['all', 'laptop']),
            (['svm', 'create', '--snapshot', ''], ['nightly']),
            (['svm', 'create', '--fork', 'w'], ['web']),
            (['svm', 'create', '--profile', ''], ['ci']),
            (['svm', 'create', '--github', ''], ['octo-org']),
            (['svm', 'create', '--toolsets', 'node,py'], ['node,python']),
            (['svm', 'toolsets', 'web', ''], ['node', 'python', 'browser', 'all', 'none']),
            (['svm', 'github', 'web', ''], ['off', 'octo-org']),
            (['svm', 'snapshot', 'rm', ''], ['nightly']),
            (['org', 'project', 'rm', ''], ['alpha']),
            (['org', 'profile', 'show', ''], ['ci']),
            (['org', 'secret', 'rm', ''], ['token']),
            (['org', 'ssh-key', 'rm', ''], ['laptop']),
            (['org', 'connection', 'add', ''], ['github', 'registry']),
            (['org', 'connection', 'rm', ''], ['conn_0123456789']),
            (['org', 'storage', 'delete', ''], ['stc_0123456789']),
            (['org', 'pool', 'create', 'p', '--region', 'r', '--storage', ''], ['stc_0123456789']),
            (['org', 'pool', 'delete', ''], ['eu-pool']),
            (['org', 'node', 'drain', ''], ['node-a']),
        ]:
            with self.subTest(words=' '.join(words)):
                completed = self.complete(['si', *words], len(words))
                self.assertEqual(completed.returncode, 0, completed.stderr.decode())
                self.assertEqual(completed.stderr, b'')
                # After a positional or an optional flag value, clap also offers the command's flags.
                self.assertEqual([value for value in completed.stdout.decode().splitlines() if not value.startswith('--')], expected)

    def test_completion_toolsets_with_a_down_api(self):
        probe = socket.socket()
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
        probe.close()
        self.environment['SI_API_URL'] = 'http://127.0.0.1:' + str(port)
        completed = self.complete(['si', 'svm', 'create', '--toolsets', 'node,'], 4)
        self.assertEqual(completed.returncode, 0, completed.stderr.decode())
        self.assertEqual((completed.stdout, completed.stderr), (b'', b''))

    def test_completion_registration_script(self):
        environment = {**self.environment, 'COMPLETE': 'zsh'}
        completed = run([BINARY], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment, timeout=3)
        self.assertEqual(completed.returncode, 0, completed.stderr.decode())
        script = completed.stdout.decode()
        self.assertIn('#compdef si', script)
        # A typed ~ must not be escaped by zsh's _describe, so the registration adds the absolute path.
        self.assertIn('compadd -U', script)
        self.assertIn('[[ "$current" == \'~/\'* ]]', script)
        self.assertEqual(completed.stderr, b'')

    def test_whoami_shows_the_key_shape(self):
        answer = {'org': 'acme', 'role': 'member',
                  'key': {'id': 'key_abcdefghijklmnopqrst', 'name': 'cli laptop', 'expires_at': None}}
        self.server.route = lambda *args: (200, {}, answer)
        text = self.run_cli('whoami')
        self.assertEqual(text.stdout, b'key cli laptop (org acme, role member)\n')
        body = json.loads(self.run_cli('--json', 'whoami').stdout)
        self.assertEqual(body, answer)
