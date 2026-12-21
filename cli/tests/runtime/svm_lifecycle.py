import fcntl
import json
import os
import pathlib
import pty
import select
import socket
import struct
import termios
import time

from .fixture import (
    AGENT_PATH,
    BINARY,
    ERRORS_PAGE,
    HOME,
    ID,
    api_error,
    error_body,
    run_with_terminal_answer,
    spawn,
    svm_rows,
)


class SvmLifecycleMixin:
    def test_svm_commands(self):
        for command in ['svm create', 'svm start', 'svm stop', 'svm pause', 'svm rm']:
            with self.subTest(command=command):
                words = command.split()
                args = words + (['--json'] if command == 'svm create' else [ID, '--json'] + (['--yes'] if command == 'svm rm' else []))
                self.assertEqual(json.loads(self.run_cli(*args).stdout)['id'], ID)
                method,path,headers,body = self.server.requests[-1]
                self.assertEqual(method, 'DELETE' if command == 'svm rm' else 'POST')
                self.assertEqual(path, '/svms' if command == 'svm create' else '/svms/'+ID+('' if command == 'svm rm' else '/'+words[-1]))
        self.run_cli('svm', 'create', '--size', '8g')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 8192})
        self.run_cli('svm', 'create', '--size', '2g')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 2048})
        for size in ['0', 'g', '2', '2048', '3g', '32g', '2G']:
            self.run_cli('svm', 'create', '--size', size, code=2)
        self.run_cli('svm', 'create', '--compute', 'dedicated')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'dedicated', 'memory_mib': 4096})
        self.run_cli('svm', 'create', '--compute', 'dedicated', '--size', '16g')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'dedicated', 'memory_mib': 16384})
        self.run_cli('svm', 'create', '--compute', 'bogus', code=2)
        self.server.route = lambda *args: (422, {}, error_body('invalid_memory'))
        refused = self.run_cli('svm', 'create', '--size', '4g', code=1)
        self.assertIn(b'error: The memory is not valid. (invalid_memory)', refused.stderr)
        self.server.route = lambda *args: (200, {}, {'id': ID, 'state': 'running', 'created_ms': 0})
        self.run_cli('svm', 'create', '--email')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 2048, 'inbox': {'enabled': True}})
        self.run_cli('svm', 'create', '--allow-sender', 'ada@example.com', '--allow-sender', 'bob@example.com')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 2048, 'inbox': {'enabled': True, 'allowed_senders': ['ada@example.com', 'bob@example.com']}})
        self.run_cli('svm', 'create', '--profile', 'dev', '--env', 'DEBUG=1', '--env', 'TZ=UTC', '--egress-filter', '--allow-domain', 'api.example.com')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {
            'compute_mode': 'shared', 'memory_mib': 2048, 'profile_id': 'dev', 'env': {'DEBUG': '1', 'TZ': 'UTC'},
            'egress': {'filtering': True, 'allowed_domains': ['api.example.com']}})
        self.run_cli('svm', 'create', '--allow-domain', 'api.example.com')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 2048, 'egress': {'allowed_domains': ['api.example.com']}})
        self.run_cli('svm', 'create', '--name', 'pr-1', '--ttl', '72h', '--get-or-create')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 2048, 'name': 'pr-1', 'ttl_s': 259200, 'get_or_create': True})
        self.run_cli('svm', 'create', '--ttl', '90s')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 2048, 'ttl_s': 90})
        self.run_cli('svm', 'create', '--ttl', '1w', code=2)
        self.run_cli('svm', 'create', '--ttl', '0', code=2)
        self.run_cli('svm', 'create', '--get-or-create', code=2)
        # --json prints the whole create answer, the expiry included, also when get_or_create reused an SVM.
        answer = {'id': ID, 'url': 'https://' + ID + '.slashinfra.dev/bin/bash', 'region': None, 'expires_at': 1767225600000}
        self.server.route = lambda *args: (200, {}, answer)
        reused = self.run_cli('svm', 'create', '--name', 'pr-1', '--ttl', '72h', '--get-or-create', '--json')
        self.assertEqual(json.loads(reused.stdout), answer)
        self.run_cli('svm', 'create', '--env', 'BROKEN', code=2)
        self.run_cli('svm', 'create', '--env', '=value', code=2)
        rows = [{'id': ID, 'name': 'test', 'compute_mode': 'shared', 'memory_mib': 8192, 'cpu_millis': 4000, 'state': 'running', 'created_ms': 0}]
        self.server.route = lambda *args: (200, {}, {'svms': rows, 'next_cursor': None})
        self.assertEqual(json.loads(self.run_cli('svm', 'ls', '--json').stdout), rows)
        out = self.run_cli('svm', 'ls').stdout.decode()
        self.assertIn('1970-01-01 00:00:00Z', out)
        self.assertIn('8 GiB', out)
        self.assertIn('4 CPU', out)
        self.assertIn('shared', out)
        lines = out.strip().splitlines()
        def cells(line):
            return [cell for cell in (part.strip() for part in line.strip().split('  ')) if cell]
        self.assertEqual(cells(lines[0]), ['name', 'state', 'compute mode', 'size', 'cpu', 'created', 'address'])
        self.assertEqual(cells(lines[1])[3:5], ['8 GiB', '4 CPU'])

    def test_svm_labels_in_outputs(self):
        record = {'id': 'k4m2p9q4ra', 'name': 'build', 'host': 'quiet-otter-k4m2.slashinfra.dev',
                  'url': 'https://quiet-otter-k4m2.slashinfra.dev/bin/bash', 'state': 'running', 'created_ms': 0}
        config = pathlib.Path(self.home.name)/'config.json'
        self.server.route = lambda *args: (201, {}, record)
        created = self.run_cli('svm', 'create')
        self.assertEqual(created.stdout, b'build\n')
        self.assertEqual(created.stderr, b'next: si svm default build makes it the default for later commands\n')
        exported = self.run_cli('svm', 'create', '--json')
        self.assertEqual(json.loads(exported.stdout), record)
        self.assertEqual(exported.stderr, b'')
        created = self.run_cli('svm', 'create', '--default')
        self.assertEqual(created.stdout, b'build\n')
        self.assertEqual(created.stderr, b'build is the default SVM\n')
        self.assertEqual(json.loads(config.read_text())['default_svm'], record['id'])

        rows = [record,
                {'id': ID, 'name': 'old', 'compute_mode': 'shared', 'memory_mib': 2048, 'cpu_millis': 1000,
                 'state': 'running', 'created_ms': 0},
                {'id': 'abcdefghjk', 'name': 'dev', 'host': 'brave-tiger-k9p2-dev.slashinfra.dev',
                 'compute_mode': 'shared', 'memory_mib': 2048, 'cpu_millis': 1000,
                 'state': 'running', 'created_ms': 0}]
        self.server.route = lambda *args: (200, {}, {'svms': rows, 'next_cursor': None})
        listing = self.run_cli('svm', 'ls').stdout.decode()
        lines = listing.strip().splitlines()
        def cells(line):
            return [cell for cell in (part.strip() for part in line.strip().split('  ')) if cell]
        self.assertEqual(cells(lines[0]), ['name', 'state', 'compute mode', 'size', 'cpu', 'created', 'address'])
        self.assertEqual([cells(line)[0] for line in lines[1:]], ['build', 'old', 'dev'])
        self.assertEqual(cells(lines[1])[-1], 'quiet-otter-k4m2')
        self.assertEqual(cells(lines[3])[-1], 'brave-tiger-k9p2')
        self.assertEqual(json.loads(self.run_cli('svm', 'ls', '--json').stdout), rows)

        def get_route(method, path, body):
            if method == 'GET' and path in ('/svms/web', '/svms/quiet-otter-k4m2.slashinfra.dev', '/svms/' + record['id']):
                return 200, {}, record
            if method == 'GET' and path.startswith('/svms?'):
                return 200, {}, {'svms': [record], 'next_cursor': None}
            return 404, {}, error_body('svm_not_found')
        self.server.route = get_route
        used = self.run_cli('svm', 'default', 'web')
        self.assertEqual(used.stdout, b'build\n')
        self.assertEqual(self.server.requests[-1][1], '/svms/web')
        self.assertEqual(json.loads(config.read_text())['default_svm'], record['id'])
        used = self.run_cli('svm', 'default', 'quiet-otter-k4m2.slashinfra.dev')
        self.assertEqual(used.stdout, b'build\n')
        self.assertEqual(self.server.requests[-1][1], '/svms/quiet-otter-k4m2.slashinfra.dev')
        self.assertEqual(json.loads(config.read_text())['default_svm'], record['id'])
        used = self.run_cli('svm', 'default')
        self.assertEqual(used.stdout, b'build\n')
        self.assertEqual(json.loads(config.read_text())['default_svm'], record['id'])
        self.assertEqual(json.loads(self.run_cli('svm', 'default', 'web', '--json').stdout), {'default': 'web'})

        def rm_route(method, path, body):
            if method == 'GET' and path in ('/svms/web', '/svms/quiet-otter-k4m2.slashinfra.dev'):
                return 200, {}, record
            if method == 'DELETE' and path == '/svms/' + record['id']:
                return 204, {}, b''
            if method == 'DELETE' and path == '/svms/k4m2p9q4ra':
                return 204, {}, b''
            return 404, {}, error_body('svm_not_found')
        self.server.route = rm_route
        self.run_cli('svm', 'default', 'web')
        removed = self.run_cli('svm', 'rm', 'web', '--yes')
        self.assertEqual(removed.stderr, b'deleted SVM "web" and its disk\n')
        self.assertNotIn('default_svm', json.loads(config.read_text()))
        removed = self.run_cli('svm', 'rm', 'quiet-otter-k4m2.slashinfra.dev', '--yes')
        self.assertEqual(removed.stderr, b'deleted SVM "build" and its disk\n')
        removed = self.run_cli('svm', 'rm', 'k4m2p9q4ra', '--json', '--yes')
        self.assertEqual(json.loads(removed.stdout), {'id': 'k4m2p9q4ra', 'name': None, 'deleted': True})
        removed = self.run_cli('svm', 'rm', 'web', '--json', '--yes')
        self.assertEqual(json.loads(removed.stdout), {'id': record['id'], 'name': 'build', 'deleted': True})
        removed = self.run_cli('svm', 'rm', 'k4m2p9q4ra', '--yes')
        self.assertEqual(removed.stderr, b'deleted SVM "k4m2p9q4ra" and its disk\n')

    def test_create_help_and_rm_answer(self):
        help = self.run_cli('svm', 'create', '--help').stdout.decode()
        self.assertIn('Create an SVM and print its name\n', help)
        self.assertIn("""At a terminal it prints the name; piped or with --json it prints the record.
Other commands take the name (or the id); host is the address, url opens the browser terminal.

Examples:
  si svm create --name web
  si svm create --name db --image postgres:17
  si svm create --name web --dockerfile .
  si svm exec web -- uname -a
  NAME=$(si svm create --json | jq -r .name)
  si svm default web            # later commands may omit the SVM
""", help)
        record = {'id': ID, 'name': 'web', 'host': 'quiet-otter-k4m2.slashinfra.dev', 'state': 'running', 'created_ms': 0}
        self.server.route = lambda method, path, body: (200, {}, record) if method == 'GET' else (204, {}, b'')
        self.run_cli('svm', 'default', 'web')
        removed = self.run_cli('svm', 'rm', 'web', '--yes')
        self.assertEqual((removed.stdout, removed.stderr), (b'', b'deleted SVM "web" and its disk\n'))
        removed = self.run_cli('svm', 'rm', ID, '--yes', '--json', piped=True)
        self.assertEqual(json.loads(removed.stdout), {'id': ID, 'name': None, 'deleted': True})
        self.assertEqual(removed.stderr, b'')

    def test_rm_confirmation(self):
        record = {'id': ID, 'name': 'web', 'host': 'web-k4m2.slashinfra.dev', 'state': 'running'}
        def route(method, path, body):
            if method == 'GET':
                return 200, {}, record
            return 204, {}, b''
        self.server.route = route
        self.server.requests.clear()
        refused = self.run_cli('svm', 'rm', 'web', '--json', code=2)
        body = json.loads(refused.stderr)
        self.assertEqual(body['error'], 'Deleting needs confirmation.')
        self.assertEqual(body['code'], 'confirmation_required')
        self.assertEqual(body['fix'], 'Deleting needs --yes without a terminal.')
        self.assertEqual(body['next'], 'si svm rm web --json --yes')
        self.assertEqual(self.server.requests, [])
        refused = self.run_cli('svm', 'rm', 'web', code=2)
        self.assertIn(b'error: Deleting needs confirmation.', refused.stderr)
        self.assertIn(b'  fix: Deleting needs --yes without a terminal.', refused.stderr)
        self.assertIn(b'  next: si svm rm web --yes', refused.stderr)
        self.assertEqual(self.server.requests, [])
        removed = self.run_cli('svm', 'rm', 'web', '--yes')
        self.assertEqual(removed.stderr, b'deleted SVM "web" and its disk\n')
        self.assertEqual((self.server.requests[-1][0], self.server.requests[-1][1]), ('DELETE', '/svms/' + ID))
        removed = self.run_cli('svm', 'rm', 'web', '-y')
        self.assertEqual(removed.stderr, b'deleted SVM "web" and its disk\n')
        for answer, deleted in [(b'y\n', True), (b'yes\n', True), (b'n\n', False), (b'\n', False)]:
            with self.subTest(answer=answer):
                self.server.requests.clear()
                code, output = run_with_terminal_answer([BINARY, 'svm', 'rm', 'web'], self.environment, answer)
                self.assertIn(b'Delete SVM web and its disk? [y/N]', output)
                if deleted:
                    self.assertEqual(code, 0)
                    self.assertIn(b'deleted SVM "web" and its disk', output)
                    self.assertTrue(any(method == 'DELETE' for method, _, _, _ in self.server.requests))
                else:
                    self.assertEqual(code, 1)
                    self.assertIn(b'Not deleted.', output)
                    self.assertFalse(any(method == 'DELETE' for method, _, _, _ in self.server.requests))

    def test_create_flags(self):
        self.server.route = lambda *args: (201, {}, {'id': ID})
        self.run_cli('svm', 'create')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 2048})
        self.run_cli('svm', 'create', '--compute', 'dedicated')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'dedicated', 'memory_mib': 4096})
        for size, mib in [('2g', 2048), ('4g', 4096), ('8g', 8192), ('16g', 16384)]:
            with self.subTest(size=size):
                self.run_cli('svm', 'create', '--size', size)
                self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': mib})
        for size, mib in [('4g', 4096), ('8g', 8192), ('16g', 16384)]:
            with self.subTest(dedicated_size=size):
                self.run_cli('svm', 'create', '--compute', 'dedicated', '--size', size)
                self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'dedicated', 'memory_mib': mib})
        # 2 GiB is shared only, and the CLI refuses it for dedicated before any request.
        self.server.requests.clear()
        refused = self.run_cli('svm', 'create', '--compute', 'dedicated', '--size', '2g', code=1)
        self.assertEqual(refused.stderr, api_error('invalid_memory', fix='Check the request and try again.'))
        self.assertEqual(self.server.requests, [])
        for size in ['1g', '3g', '2048', '2G', '']:
            self.run_cli('svm', 'create', '--size', size, code=2)

        # --sleep: auto, off or a timer duration; the API decides whether a shared SVM may use it.
        self.server.route = lambda *args: (201, {}, {'id': ID})
        self.run_cli('svm', 'create', '--sleep', 'auto')
        self.assertEqual(json.loads(self.server.requests[-1][3])['sleep'], {'mode': 'auto'})
        self.run_cli('svm', 'create', '--sleep', 'off')
        self.assertEqual(json.loads(self.server.requests[-1][3])['sleep'], {'mode': 'off'})
        for duration, seconds in [('30m', 1800), ('2h', 7200), ('90', 90)]:
            with self.subTest(duration=duration):
                self.run_cli('svm', 'create', '--sleep', duration)
                self.assertEqual(json.loads(self.server.requests[-1][3])['sleep'], {'mode': 'timer', 'after_s': seconds})
        self.run_cli('svm', 'create', '--sleep', '0', code=2)
        self.run_cli('svm', 'create', '--sleep', 'soon', code=2)
        self.server.route = lambda *args: (400, {}, error_body('sleep_shared_auto'))
        refused = self.run_cli('svm', 'create', '--sleep', 'off', code=1)
        self.assertEqual(refused.stderr, api_error('sleep_shared_auto', fix='Check the request and try again.'))

        # --ssh-key: all, or names and ids resolved through the key list.
        keys = [
            {'id': 'key0000001', 'name': 'laptop', 'type': 'ssh-ed25519', 'fingerprint': 'SHA256:abc'},
            {'id': 'key0000002', 'name': 'server', 'type': 'ssh-ed25519', 'fingerprint': 'SHA256:def'},
        ]
        def key_route(method, path, body):
            if method == 'GET' and path == '/ssh-keys': return 200, {}, keys
            return 201, {}, {'id': ID}
        self.server.route = key_route
        self.run_cli('svm', 'create', '--ssh-key', 'laptop')
        self.assertEqual(json.loads(self.server.requests[-1][3])['ssh_keys'], ['key0000001'])
        self.assertEqual([request[1] for request in self.server.requests[-2:]], ['/ssh-keys', '/svms'])
        self.run_cli('svm', 'create', '--ssh-key', 'key0000002', '--ssh-key', 'laptop')
        self.assertEqual(json.loads(self.server.requests[-1][3])['ssh_keys'], ['key0000002', 'key0000001'])
        self.run_cli('svm', 'create', '--ssh-key', 'all', '--ssh-key', 'laptop')
        self.assertEqual(json.loads(self.server.requests[-1][3])['ssh_keys'], 'all')
        self.assertEqual(self.server.requests[-1][1], '/svms')
        self.server.requests.clear()
        refused = self.run_cli('svm', 'create', '--fork', 'web', '--ssh-key', 'laptop', code=1)
        self.assertEqual(refused.stderr, api_error('ssh_keys_fork', fix='Check the request and try again.'))
        self.assertEqual(self.server.requests, [])
        # A key that no name or id matches goes to the API, which answers ssh_key_not_found.
        def missing_route(method, path, body):
            if method == 'GET' and path == '/ssh-keys': return 200, {}, keys
            return 404, {}, error_body('ssh_key_not_found')
        self.server.route = missing_route
        refused = self.run_cli('svm', 'create', '--ssh-key', 'missing', code=4)
        self.assertIn(b'error: This SSH key does not exist. (ssh_key_not_found)', refused.stderr)

    def test_toolsets(self):
        catalog = {'items': [
            {'name': 'node', 'description': 'Node.js, npm and Bun', 'includes': '26 · 24 · 22 · pnpm · Bun',
             'requires': [], 'provides': []},
            {'name': 'browser', 'description': 'Chromium with the Playwright CLI and MCP',
             'includes': 'Chromium · Playwright', 'requires': ['node'], 'provides': ['port:9222', 'port:8931']},
            {'name': 'desktop', 'description': 'A remote desktop: TigerVNC, Openbox and noVNC',
             'includes': 'noVNC · Openbox', 'requires': ['browser'], 'provides': ['port:6080']},
        ]}
        def route(method, path, body):
            if path == '/toolsets': return 200, {}, catalog
            return 200, {}, {'id': ID, 'toolsets': ['node', 'browser'], 'applies_at': 'next_boot'}
        self.server.route = route
        # The catalog is one line per toolset: its name, what it includes and the toolsets it needs.
        listing = self.run_cli('svm', 'toolsets').stdout.decode()
        self.assertEqual(listing, 'node  26 · 24 · 22 · pnpm · Bun\nbrowser  Chromium · Playwright (needs node)\n'
                                  'desktop  noVNC · Openbox (needs browser)\n')
        self.assertEqual((self.server.requests[-1][0], self.server.requests[-1][1]), ('GET', '/toolsets'))
        # The JSON output is the API's catalog whole, the features of a toolset included.
        self.assertEqual(json.loads(self.run_cli('svm', 'toolsets', '--json').stdout), catalog)
        # A settings change sends the list and names the disk-only restart that makes it apply.
        saved = self.run_cli('svm', 'toolsets', ID, 'node, browser')
        self.assertEqual(saved.stdout.decode(), 'toolsets saved; they apply at the next restart (si svm stop ' + ID + ')\n')
        method, path, headers, body = self.server.requests[-1]
        self.assertEqual((method, path), ('PATCH', '/svms/' + ID))
        self.assertEqual(json.loads(body), {'toolsets': ['node', 'browser']})
        self.run_cli('svm', 'toolsets', ID, 'none')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'toolsets': 'minimal'})
        self.run_cli('svm', 'toolsets', ID, 'all')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'toolsets': 'full'})
        self.assertEqual(json.loads(self.run_cli('svm', 'toolsets', ID, 'node', '--json').stdout)['applies_at'], 'next_boot')
        self.run_cli('svm', 'toolsets', ID, 'node', '--minimal', code=2)
        self.run_cli('svm', 'toolsets', ID, code=2)
        self.run_cli('svm', 'toolsets', '--minimal', code=2)
        # A create sends its toolsets; without the flag the API default is all.
        self.run_cli('svm', 'create', '--toolsets', 'node,python')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 2048, 'toolsets': ['node', 'python']})
        self.run_cli('svm', 'create', '--toolsets', 'none')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 2048, 'toolsets': 'minimal'})
        self.run_cli('svm', 'create', '--toolsets', 'all')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 2048, 'toolsets': 'full'})
        self.run_cli('svm', 'create', '--toolsets', 'go', '--minimal', code=2)
        # A fork without the flag keeps the source SVM's list: the body names no toolsets.
        self.run_cli('svm', 'create', '--fork', 'web')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 2048, 'fork_of': 'web'})
        self.run_cli('svm', 'create', '--fork', 'web', '--toolsets', 'go')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 2048, 'fork_of': 'web', 'toolsets': ['go']})

    def test_toolset_missing_hint(self):
        # A toolset_missing refusal prints the command that adds the toolset on its own line, without an API call of its own.
        self.server.route = lambda *args: (409, {}, error_body('toolset_missing', toolset='agents', feature='agent:codex'))
        failed = self.run_cli('svm', 'exec', ID, '--', 'true', code=1)
        fix = 'Add the agents toolset with si svm toolsets ' + ID + ' <names>, then restart the SVM.'
        self.assertEqual(failed.stderr, api_error('toolset_missing', fix=fix))
        self.assertEqual(len(self.server.requests), 1)
        body = json.loads(self.run_cli('--json', 'svm', 'exec', ID, '--', 'true', code=1).stderr)
        self.assertEqual(body, {'error': 'This SVM has no agents toolset.', 'code': 'toolset_missing',
                                'fix': fix, 'docs': ERRORS_PAGE + 'toolset_missing'})
        # A command that names no SVM prints the literal <svm>: the hint never resolves one with an extra lookup.
        def no_default(method, path, body):
            if method == 'GET' and path.split('?')[0] == '/svms':
                return 200, {}, {'svms': [{'id': ID, 'name': 'web'}], 'next_cursor': None}
            return 409, {}, {'error': 'This SVM has no desktop toolset.', 'code': 'toolset_missing',
                             'toolset': 'desktop', 'feature': 'port:6080'}
        self.server.route = no_default
        self.server.requests.clear()
        failed = self.run_cli('svm', 'exec', '--', 'true', code=1)
        self.assertEqual(failed.stderr, api_error('toolset_missing', fix='Add the desktop toolset with si svm toolsets <svm> <names>, then restart the SVM.', message='This SVM has no desktop toolset.'))
        self.assertEqual([path.split('?')[0] for _, path, _, _ in self.server.requests], ['/svms', '/usr/bin/env'])

    def test_desktop_prints_the_novnc_address_of_the_named_or_default_svm(self):
        # The host comes from the API's url, suffix included: a host may be <id>-<suffix>.<domain>.
        self.server.route = lambda *args: (200, {}, {'id': ID, 'name': 'web', 'url': 'https://' + ID + '-x.slashinfra.dev/bin/bash'})
        url = 'https://6080-' + ID + '-x.slashinfra.dev/vnc.html?autoconnect=1&resize=remote'
        self.assertEqual(self.run_cli('svm', 'desktop', 'web').stdout.decode(), url + '\n')
        self.assertEqual(self.server.requests[-1][1], '/svms/web')
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'desktop', ID).stdout), {'id': ID, 'url': url})
        self.server.route = lambda *args: (200, {}, {'svms': [], 'next_cursor': None})
        self.assertIn(b'no SVM yet; run si svm create', self.run_cli('svm', 'desktop', code=2).stderr)

    def test_svm_host_forms_follow_the_saved_template(self):
        self.server.route = lambda *args: (200, {}, {'id': ID, 'name': 'web'})
        # Without a saved template, a typed host is a reference that the API resolves once.
        self.assertEqual(self.run_cli('svm', 'default', ID + '.slashinfra.dev').stdout, b'web\n')
        self.assertEqual(self.run_cli('svm', 'default', ID + '-x.slashinfra.dev').stdout, b'web\n')
        self.assertEqual([request[1] for request in self.server.requests],
                         ['/svms/' + ID + '.slashinfra.dev', '/svms/' + ID + '-x.slashinfra.dev'])
        # A record with a host saves the template; a host of that template resolves without a lookup.
        (pathlib.Path(self.home.name)/'cache.json').unlink()
        self.server.route = lambda *args: (200, {}, {'id': ID, 'name': 'web', 'host': ID + '.slashinfra.dev'})
        self.run_cli('svm', 'default', 'web')
        self.server.requests.clear()
        self.assertEqual(self.run_cli('svm', 'default', ID + '.slashinfra.dev').stdout, ID.encode() + b'\n')
        self.assertEqual(self.server.requests, [])
        # Any other text with a dot goes to the API as a reference.
        self.server.route = lambda *args: (200, {}, {'id': ID, 'name': 'web'})
        self.assertEqual(self.run_cli('svm', 'default', 'web.example.test').stdout, b'web\n')
        self.assertEqual(self.server.requests[-1][1], '/svms/web.example.test')

    def test_default_svm(self):
        config = pathlib.Path(self.home.name)/'config.json'
        saved = lambda: json.loads(config.read_text())
        # Without a saved default, a command that names no SVM uses the only SVM; here there is none.
        self.server.route = lambda *args: (200, {}, {'svms': [], 'next_cursor': None})
        error = json.loads(self.run_cli('--json','svm','stop',code=2).stderr)['error']
        self.assertIn('no SVM yet; run si svm create', error)
        # si svm default resolves a name and saves the id.
        self.server.route = lambda *args: (200, {}, {'id': ID, 'name': 'web'})
        self.assertEqual(self.run_cli('svm', 'default','web').stdout, b'web\n')
        self.assertEqual(self.server.requests[-1][1], '/svms/web')
        self.assertEqual(saved()['default_svm'], ID)
        self.assertEqual(json.loads(self.run_cli('--json','svm', 'default','web').stdout), {'default': 'web'})
        # The commands use the saved id when they name no SVM.
        self.server.route = lambda *args: (200, {}, {'id': ID, 'state': 'running', 'created_ms': 0})
        for command in ['svm start','svm stop','svm pause']:
            with self.subTest(command=command):
                words = command.split()
                self.assertEqual(json.loads(self.run_cli(*words,'--json').stdout)['state'], 'running')
                self.assertEqual((self.server.requests[-1][0], self.server.requests[-1][1]), ('POST', '/svms/'+ID+'/'+words[-1]))
        self.server.route = lambda *args: (200, {'X-Exit-Code': '0'}, b'ran\n')
        self.assertEqual(self.run_cli('svm', 'exec','--','true').stdout, b'ran\n')
        self.assertEqual(self.server.requests[-1][1].split('?')[0], '/usr/bin/env')
        self.assertEqual(self.run_cli('svm', 'exec','-c','true').stdout, b'ran\n')
        self.assertEqual(self.server.requests[-1][1].split('?')[0], '/bin/bash')
        # A lone number is the port or the job number; a lone session id is the session.
        self.server.route = lambda *args: (200, {}, {'port': 3000, 'access': 'public'})
        self.assertEqual(json.loads(self.run_cli('--json','svm', 'port','open','3000').stdout)['port'], 3000)
        self.assertEqual(self.server.requests[-1][1], '/svms/'+ID+'/ports/3000')
        self.server.route = lambda *args: (200, {}, [])
        self.run_cli('svm', 'port','ls')
        self.assertEqual(self.server.requests[-1][1], '/svms/'+ID+'/ports')
        self.server.route = lambda *args: (200, {'X-Exit-Code': '0'}, b'job output\n')
        self.assertEqual(self.run_cli('svm', 'job','logs','12').stdout, b'job output\n')
        self.assertEqual(self.server.requests[-1][1], '/var/log/jobs/12.log')
        session = {'session':'session-1','agent':'codex','state':'done','name':'agent-ab12','cwd':'/tmp','updated_ms':1000}
        def agent_route(method,path,body):
            if path.startswith(AGENT_PATH + '?'): return 200,{'X-Exit-Code':'0'},json.dumps([session])
            if method == 'PUT': return 200,{},b''
            if 'arg=-q' in path: return 200,{},b'12\n'
            if 'arg=wait' in path: return 200,{'X-Exit-Code':'0'},b'done'
            # the job log, once: a later range read is past its end
            offset = next((headers.get('range', 'bytes=0-') for _,p,headers,_ in reversed(self.server.requests) if p.endswith('.log')), 'bytes=0-')
            return (200,{},b'agent result') if offset == 'bytes=0-' else (416,{},b'')
        self.server.route = agent_route
        self.assertEqual(self.run_cli('svm', 'agent','send','session-1','--','more').stdout, b'agent result')
        self.assertIn(b'session-1', self.run_cli('svm', 'agent','sessions').stdout)
        self.server.route = lambda *args: (202, {}, {'id': 'snap1'})
        self.assertEqual(self.run_cli('svm', 'snapshot','create').stdout, b'snap1\n')
        self.assertEqual(self.server.requests[-1][1], '/svms/'+ID+'/snapshots')
        self.server.route = lambda *args: (200, {}, {'enabled': False, 'address': ID+'@slashinfra.dev', 'webhook_url': None})
        self.assertIn(ID.encode(), self.run_cli('svm', 'inbox').stdout)
        self.assertEqual(self.server.requests[-1][1], '/svms/'+ID)
        self.server.route = lambda *args: (200, {}, b'file\n')
        self.assertEqual(self.run_cli('svm', 'cp',':file','-').stdout, b'file\n')
        self.assertEqual(self.server.requests[-1][1], HOME + '/file')
        busy = socket.socket()
        busy.bind(('127.0.0.1', 0))
        busy.listen(1)
        self.addCleanup(busy.close)
        self.assertIn(b'local port', self.run_cli('svm', 'port', 'forward','3000:'+str(busy.getsockname()[1]),code=1).stderr)
        # si svm create --default saves the new SVM and says so.
        self.server.route = lambda *args: (200, {}, {'id': ID, 'url': 'https://'+ID+'.slashinfra.dev'})
        created = self.run_cli('svm', 'create','--default')
        self.assertEqual(created.stdout, ID.encode()+b'\n')
        self.assertIn(ID.encode()+b' is the default SVM', created.stderr)
        self.assertEqual(saved()['default_svm'], ID)
        self.assertEqual(json.loads(self.run_cli('svm', 'create','--default','--json').stdout), {'id': ID, 'url': 'https://'+ID+'.slashinfra.dev', 'default': True})
        # Deleting the default clears it.
        self.server.route = lambda *args: (204, {}, b'')
        self.assertIn(b'deleted SVM "'+ID.encode()+b'" and its disk', self.run_cli('svm', 'rm', '--yes').stderr)
        self.assertNotIn('default_svm', saved())
        self.server.route = lambda *args: (200, {}, {'svms': [], 'next_cursor': None})
        self.assertIn(b'name the SVM to delete: si svm rm <svm>', self.run_cli('svm', 'rm', '--yes', code=2).stderr)

    def test_default_svm_is_the_only_svm(self):
        rows = svm_rows()
        def route(method, path, body):
            if method == 'GET' and path.startswith('/svms?'):
                return 200, {}, {'svms': rows[:self.server.svm_count], 'next_cursor': None}
            return 200, {'X-Exit-Code': '0'}, b'ran\n'
        self.server.route = route
        for count, code, message in [(1, 0, None), (0, 2, b'no SVM yet; run si svm create'),
                                     (2, 2, b'several SVMs; name one or run si svm default')]:
            with self.subTest(count=count):
                self.server.svm_count = count
                self.server.requests.clear()
                process = self.run_cli('svm', 'exec','--','true',code=code)
                if message:
                    self.assertIn(message, process.stderr)
                else:
                    self.assertEqual(process.stdout, b'ran\n')
                    self.assertEqual(self.server.requests[-1][1].split('?')[0], '/usr/bin/env')
        # A saved default wins over the only-SVM rule and over several SVMs.
        self.server.svm_count = 2
        self.run_cli('svm', 'default','9876543210')
        self.server.requests.clear()
        self.assertEqual(self.run_cli('svm', 'exec','--','true').stdout, b'ran\n')
        self.assertEqual(self.server.requests[-1][1].split('?')[0], '/usr/bin/env')
        self.assertFalse(any(path.startswith('/svms?') for _,path,_,_ in self.server.requests))

    def test_use_without_a_name(self):
        rows = svm_rows()
        def route(method, path, body):
            if method == 'GET' and path.startswith('/svms?'):
                return 200, {}, {'svms': rows[:self.server.svm_count], 'next_cursor': None}
            if method == 'GET' and path == '/svms/web':
                return 200, {}, {'id': ID, 'name': 'web'}
            if method == 'GET' and path == '/svms/' + ID:
                return 200, {}, {'id': ID, 'name': 'web'}
            return 200, {'X-Exit-Code': '0'}, b'ran\n'
        self.server.route = route
        config = pathlib.Path(self.home.name)/'config.json'
        saved = lambda: json.loads(config.read_text()) if config.exists() else {}
        # Without a terminal and no saved default, the command names the one to set.
        self.server.svm_count = 1
        refused = self.run_cli('svm', 'default', code=2)
        self.assertEqual(refused.stderr,
                         b'error: No default SVM is set. (invalid_arguments)\n'
                         b'  fix: Name one: si svm default <svm>.\n'
                         b'  next: si svm ls\n'
                         b'  docs: https://slashinfra.com/docs/cli/svm.md\n')
        self.assertNotIn('default_svm', saved())
        body = json.loads(self.run_cli('--json', 'svm', 'default', code=2).stderr)
        self.assertEqual(body, {'error': 'No default SVM is set.', 'code': 'invalid_arguments',
                                'fix': 'Name one: si svm default <svm>.', 'next': 'si svm ls',
                                'docs': 'https://slashinfra.com/docs/cli/svm.md'})
        # A name sets the default and prints the name; a second call prints it back.
        self.assertEqual(self.run_cli('svm', 'default', 'web').stdout, b'web\n')
        self.assertEqual(saved()['default_svm'], ID)
        self.assertEqual(self.run_cli('svm', 'default').stdout, b'web\n')
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'default').stdout), {'default': 'web'})
        # A second command reads the saved default back, even when the project has no SVM left.
        self.server.svm_count = 0
        self.server.requests.clear()
        self.assertEqual(self.run_cli('svm', 'exec','--','true').stdout, b'ran\n')
        self.assertFalse(any(path.startswith('/svms?') for _,path,_,_ in self.server.requests))
        # --clear removes the default, prints nothing and reports null as JSON.
        cleared = self.run_cli('svm', 'default', '--clear')
        self.assertEqual((cleared.stdout, cleared.stderr), (b'', b''))
        self.assertNotIn('default_svm', saved())
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'default', '--clear').stdout), {'default': None})

    def test_rm_never_picks_the_only_svm(self):
        rows = svm_rows()
        self.server.route = lambda method, path, body: (200, {}, {'svms': rows[:1], 'next_cursor': None}) if method == 'GET' else (204, {}, b'')
        refused = self.run_cli('svm', 'rm', '--yes', code=2)
        self.assertIn(b'name the SVM to delete: si svm rm <svm>', refused.stderr)
        self.assertFalse(any(method == 'DELETE' for method,_,_,_ in self.server.requests))

    def test_use_without_a_name_picks_under_a_terminal(self):
        rows = svm_rows()
        def route(method, path, body):
            if path.startswith('/svms?'):
                return 200, {}, {'svms': rows, 'next_cursor': None}
            return 200, {}, {}
        self.server.route = route
        config = pathlib.Path(self.home.name)/'config.json'
        def start():
            master, slave = pty.openpty()
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
            self.addCleanup(os.close, master)
            self.addCleanup(os.close, slave)
            child = spawn([BINARY, 'svm', 'default'], stdin=slave, stdout=slave, stderr=slave, env=self.environment)
            self.addCleanup(lambda: child.kill() if child.poll() is None else None)
            output = b''
            deadline = time.monotonic()+3
            while not (b'web' in output and b'api' in output) and time.monotonic()<deadline:
                ready,_,_ = select.select([master],[],[],max(0,deadline-time.monotonic()))
                if ready: output += os.read(master,4096)
            self.assertIn(b'web', output)
            self.assertIn(b'api', output)
            return master, child
        # Enter selects the first listed SVM.
        master, child = start()
        os.write(master,b'\r')
        child.wait(timeout=4)
        self.assertEqual(child.returncode, 0)
        self.assertEqual(json.loads(config.read_text())['default_svm'], ID)
        # Esc ends the picker with 130 and leaves the default unset.
        config.write_text(json.dumps({'api_url': ''}))
        master, child = start()
        os.write(master,b'\x1b')
        child.wait(timeout=4)
        self.assertEqual(child.returncode, 130)
        self.assertNotIn('default_svm', json.loads(config.read_text()))

    def test_name_cache_is_filled_and_cleared(self):
        svms = {}
        identifiers = [ID, '9876543210', 'abcdefghjk']
        next_id = [0]
        def route(method, path, body):
            base = path.split('?')[0]
            if method == 'POST' and base == '/svms':
                payload = json.loads(body)
                name = payload.get('name', 'quiet-otter')
                identifier = identifiers[next_id[0]]
                next_id[0] += 1
                host = name + '-k4m2.slashinfra.dev'
                record = {'id': identifier, 'name': name, 'host': host,
                          'url': 'https://' + host + '/bin/bash', 'state': 'running', 'created_ms': 0}
                svms[identifier] = record
                return 201, {}, record
            if method == 'GET' and base == '/svms':
                return 200, {}, {'svms': list(svms.values()), 'next_cursor': None}
            if method == 'GET' and base.startswith('/svms/'):
                record = svms.get(base.rsplit('/', 1)[1])
                if record is not None:
                    return 200, {}, record
                return 404, {'x-si-error': 'svm_not_found'}, json.dumps({'error': 'This SVM does not exist.', 'code': 'svm_not_found'}).encode()
            if method == 'DELETE' and base.startswith('/svms/'):
                identifier = base.rsplit('/', 1)[1]
                if svms.pop(identifier, None) is not None:
                    return 204, {}, b''
                return 404, {'x-si-error': 'svm_not_found'}, json.dumps({'error': 'This SVM does not exist.', 'code': 'svm_not_found'}).encode()
            if base == '/usr/bin/env':
                return 200, {'X-Exit-Code': '0'}, b''
            return 404, {}, error_body('not_found')
        self.server.route = route
        # create fills the name cache: exec by the name makes no control lookup.
        self.run_cli('svm', 'create', '--name', 'x')
        self.server.requests.clear()
        self.assertEqual(self.run_cli('svm', 'exec', 'x', '--', 'true').stdout, b'')
        control = [path.split('?')[0] for _, path, _, _ in self.server.requests if path.startswith('/svms')]
        self.assertEqual(control, [])
        self.assertTrue(any(method == 'POST' and path.startswith('/usr/bin/env')
                            for method, path, _, _ in self.server.requests))
        # The C8 sequence succeeds: rm drops the cached name, and the piped create saves it again.
        self.run_cli('svm', 'rm', 'x', '--yes')
        cache = json.loads((pathlib.Path(self.home.name)/'cache.json').read_text())
        self.assertNotIn('|x', next(iter(cache['entries'].values())).get('names', {}))
        self.run_cli('svm', 'create', '--name', 'x', piped=True)
        self.server.requests.clear()
        self.run_cli('svm', 'rm', 'x', '--yes')
        self.assertEqual([(method, path) for method, path, _, _ in self.server.requests if method == 'DELETE'],
                         [('DELETE', '/svms/9876543210')])
        # ls saves every listed SVM that has a name.
        host = 'listed-k4m2.slashinfra.dev'
        svms['abcdefghjk'] = {'id': 'abcdefghjk', 'name': 'listed', 'host': host,
                              'url': 'https://' + host + '/bin/bash', 'state': 'running', 'created_ms': 0}
        self.run_cli('svm', 'ls')
        self.server.requests.clear()
        self.assertEqual(self.run_cli('svm', 'exec', 'listed', '--', 'true').stdout, b'')
        self.assertEqual([path for _, path, _, _ in self.server.requests if path.startswith('/svms')], [])

    def test_svm_sleep(self):
        self.server.route = lambda *args: (200, {}, {'id': ID, 'sleep': {'mode': 'auto'}})
        self.assertEqual(self.run_cli('svm', 'sleep', ID).stdout, b'auto\n')
        self.assertEqual(self.server.requests[-1][:2], ('GET', '/svms/' + ID))
        self.assertEqual(self.run_cli('svm', 'sleep', 'web').stdout, b'auto\n')
        self.assertEqual(self.server.requests[-1][1], '/svms/web')
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'sleep', ID).stdout), {'mode': 'auto'})
        def route(method, path, body):
            if method == 'PUT':
                return 200, {}, json.loads(body)
            return 200, {}, {'id': ID, 'sleep': {'mode': 'timer', 'after_s': 3600}}
        self.server.route = route
        self.assertEqual(self.run_cli('svm', 'sleep', ID, 'auto').stdout, b'auto\n')
        self.assertEqual(self.server.requests[-1][:2], ('PUT', '/svms/' + ID + '/sleep'))
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'mode': 'auto'})
        self.assertEqual(self.run_cli('svm', 'sleep', ID).stdout, b'timer 1h\n')
        self.assertEqual(self.run_cli('svm', 'sleep', ID, 'off').stdout, b'off\n')
        self.assertEqual(self.server.requests[-1][:2], ('PUT', '/svms/' + ID + '/sleep'))
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'mode': 'off'})
        self.server.route = lambda *args: (200, {}, {'id': ID, 'sleep': {'mode': 'off'}})
        self.assertEqual(self.run_cli('svm', 'sleep', ID).stdout, b'off\n')
        self.server.route = route
        self.assertEqual(self.run_cli('svm', 'sleep', ID, '30m').stdout, b'timer 30m\n')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'mode': 'timer', 'after_s': 1800})
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'sleep', ID, '3600').stdout),
                         {'mode': 'timer', 'after_s': 3600})
        self.run_cli('svm', 'sleep', ID, 'on', code=2)
        self.run_cli('svm', 'sleep', ID, 'timer', '30m', code=2)
        self.run_cli('svm', 'sleep', ID, '0', code=2)
        self.run_cli('svm', 'sleep', ID, 'auto', '1h', code=2)
        self.run_cli('svm', 'sleep', ID, 'never', code=2)
        self.server.route = lambda *args: (400, {}, error_body('invalid_sleep'))
        self.assertIn(b'error: The sleep policy is not valid. (invalid_sleep)', self.run_cli('svm', 'sleep', ID, '10', code=1).stderr)
