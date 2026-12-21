import base64
import json
import pathlib
import tempfile
import time

from .fixture import (
    ERRORS_PAGE,
    HOME,
    ID,
    api_error,
    error_body,
)


class CredentialsMixin:
    def test_login_prints_github_and_email_links(self):
        device = {
            'device_code': 'device-secret',
            'user_code': 'ABCD-EFGH',
            'verification_uri_complete': 'https://console.slashinfra.com/device?user_code=ABCD-EFGH',
            'expires_in': 1800,
            'interval': 1,
        }
        self.server.route = lambda method, path, body: (200, {}, device)
        text_config = pathlib.Path(self.home.name) / 'text'
        text = self.run_cli('login', piped=True, code=75, environment={'SI_CONFIG_DIR': str(text_config)})
        self.assertEqual(text.stdout, b'')
        self.assertEqual(text.stderr, (
            'To sign in or create an account, open one link:\n'
            '  GitHub  https://console.slashinfra.com/device?user_code=ABCD-EFGH&via=github\n'
            '  Email   https://console.slashinfra.com/device?user_code=ABCD-EFGH&via=email\n'
            'Check that the page shows ABCD-EFGH.\n'
        ).encode())
        json_config = pathlib.Path(self.home.name) / 'json'
        answer = self.run_cli('--json', 'login', piped=True, code=75, environment={'SI_CONFIG_DIR': str(json_config)})
        self.assertEqual(answer.stderr, b'')
        self.assertEqual(json.loads(answer.stdout), {
            'status': 'pending',
            'user_code': 'ABCD-EFGH',
            'links': {
                'github': 'https://console.slashinfra.com/device?user_code=ABCD-EFGH&via=github',
                'email': 'https://console.slashinfra.com/device?user_code=ABCD-EFGH&via=email',
            },
        })
        self.assertEqual([(method, path) for method, path, _, _ in self.server.requests],
                         [('POST', '/device/code'), ('POST', '/device/code')])

    def test_connections(self):
        connection = {'id': 'conn_0123456789', 'provider': 'github', 'account': 'ada', 'status': 'active', 'created_ms': 0}
        authorize = 'https://github.com/login/oauth/authorize?client_id=fixture&state=fixed'
        started = {'id': 'conn_0123456789', 'authorize_url': authorize}
        polls = []
        def flow(method, path, body):
            if method == 'POST': return 200, {}, started
            # The person approves after the first read: the connection exists from the second.
            polls.append(path)
            return (404, {}, error_body('connection_not_found')) if len(polls) == 1 else (200, {}, connection)
        self.server.route = flow
        added = self.run_cli('org', 'connection', 'add', 'github')
        self.assertEqual(added.stdout, authorize.encode() + b'\nconnected github ada (conn_0123456789)\n')
        self.assertEqual(polls, ['/connections/conn_0123456789'] * 2)
        self.assertEqual(json.loads(self.server.requests[0][3]), {'provider': 'github'})
        self.server.route = lambda *args: (200, {}, started)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'connection', 'add', 'github').stdout), started)
        self.assertEqual(self.server.requests[-1][:2], ('POST', '/connections'))
        self.server.route = lambda *args: (400, {}, error_body('unknown_provider'))
        self.assertIn(b'error: This provider is not supported. (unknown_provider)', self.run_cli('org', 'connection', 'add', 'gitlab', code=1).stderr)
        self.server.route = lambda *args: (200, {}, [connection])
        listing = self.run_cli('org', 'connection', 'ls').stdout.decode()
        self.assertEqual(self.server.requests[-1][:2], ('GET', '/connections'))
        for cell in ['id', 'provider', 'account', 'status', 'created', 'conn_0123456789', 'github', 'ada', 'active',
                     '1970-01-01 00:00:00Z']:
            self.assertIn(cell, listing)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'connection', 'ls').stdout), [connection])
        self.server.route = lambda *args: (200, {}, [])
        self.assertIn(b'no connections; run si org connection add github', self.run_cli('org', 'connection', 'ls').stderr)
        self.server.route = lambda *args: (204, {}, b'')
        self.assertIn(b'deleted connection conn_0123456789', self.run_cli('org', 'connection', 'rm', 'conn_0123456789').stderr)
        self.assertEqual(self.server.requests[-1][:2], ('DELETE', '/connections/conn_0123456789'))
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'connection', 'rm', 'conn_0123456789').stdout),
                         {'id': 'conn_0123456789', 'name': None, 'deleted': True})
        self.server.route = lambda *args: (409, {}, error_body('connection_in_use'))
        self.assertIn(b'error: This connection is in use. (connection_in_use)', self.run_cli('org', 'connection', 'rm', 'conn_0123456789', code=1).stderr)

    def test_github(self):
        def row(id, account, status='active'):
            return {'id': id, 'provider': 'github', 'account': account, 'status': status, 'created_ms': 0}
        octo, user = row('conn_0123456789', 'octo-org'), row('conn_9876543210', 'octo-user')
        connections = [octo, {**row('conn_5555555555', 'ada'), 'provider': 'test'}]
        svm = {'id': ID, 'github': None}
        def route(method, path, body):
            if path == '/connections': return 200, {}, connections
            if method == 'PATCH':
                svm['github'] = json.loads(body)['github']
                return 200, {}, svm
            if path.startswith('/svms/'): return 200, {}, svm
            if path == '/profiles' or path.startswith('/profiles/'): return 200, {}, {'id': 'prof_0123456789', 'name': 'dev', 'env': {}, 'inbox': {}, 'egress': {}}
            return 201, {}, {'id': ID}

        self.server.route = route
        # Without a value the only active GitHub connection is chosen; an account or id names one.
        self.run_cli('svm', 'create', '--github')
        self.assertEqual(json.loads(self.server.requests[-1][3])['github'], 'conn_0123456789')
        connections.append(user)
        self.run_cli('svm', 'create', '--github', 'octo-user')
        self.assertEqual(json.loads(self.server.requests[-1][3])['github'], 'conn_9876543210')
        self.run_cli('svm', 'create', '--github', 'conn_0123456789')
        self.assertEqual(json.loads(self.server.requests[-1][3])['github'], 'conn_0123456789')
        self.assertIn(b'several GitHub connections (octo-org, octo-user); name one with --github ACCOUNT',
                      self.run_cli('svm', 'create', '--github', code=2).stderr)
        self.assertIn(b'no GitHub connection "ada"; run si org connection ls', self.run_cli('svm', 'create', '--github', 'ada', code=1).stderr)
        connections[:] = [row('conn_0123456789', 'octo-org', 'error')]
        self.assertIn(b'no GitHub connection; run si org connection add github', self.run_cli('svm', 'create', '--github', code=1).stderr)
        connections[:] = [octo]

        self.run_cli('org', 'profile', 'create', 'dev', '--github')
        self.assertEqual(json.loads(self.server.requests[-1][3])['github'], 'conn_0123456789')
        self.run_cli('org', 'profile', 'update', 'dev', '--no-github')
        self.assertIsNone(json.loads(self.server.requests[-1][3])['github'])
        self.run_cli('org', 'profile', 'update', 'dev', '--github', '--no-github', code=2)

        self.assertEqual(self.run_cli('svm', 'github', ID).stdout, b'github off\n')
        self.assertEqual(self.run_cli('svm', 'github', ID, 'octo-org').stdout, b'github octo-org (conn_0123456789)\n')
        patch = [request for request in self.server.requests if request[0] == 'PATCH'][-1]
        self.assertEqual((patch[1], json.loads(patch[3])), (f'/svms/{ID}', {'github': 'conn_0123456789'}))
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'github', ID).stdout), {'github': 'conn_0123456789'})
        self.assertEqual(self.run_cli('svm', 'github', ID, 'off').stdout, b'github off\n')
        self.assertIsNone(json.loads([request for request in self.server.requests if request[0] == 'PATCH'][-1][3])['github'])

        self.server.route = lambda method, path, body: (200, {}, connections) if path == '/connections' else (400, {}, error_body('github_conflict'))
        self.assertIn(b'error: Another rule already sends a credential to GitHub. (github_conflict)',
                      self.run_cli('svm', 'github', ID, 'octo-org', code=1).stderr)

    def test_profiles(self):
        profile = {'id': 'prof_0123456789', 'name': 'dev', 'env': {'DEBUG': '1'},
                   'inbox': {'enabled': True, 'allowed_senders': ['ada@example.com']},
                   'egress': {'filtering': True, 'allowed_domains': ['api.example.com']},
                   'toolsets': ['node', 'python'],
                   'created_ms': 0, 'updated_ms': 0}
        self.server.route = lambda *args: (201, {}, profile)
        self.assertEqual(self.run_cli('org', 'profile', 'create', 'dev', '--env', 'DEBUG=1', '--email',
                                      '--allow-sender', 'ada@example.com', '--egress-filter',
                                      '--allow-domain', 'api.example.com').stdout, b'dev\n')
        self.assertEqual(self.server.requests[-1][:2], ('POST', '/profiles'))
        self.assertEqual(json.loads(self.server.requests[-1][3]), {
            'name': 'dev', 'env': {'DEBUG': '1'},
            'inbox': {'enabled': True, 'allowed_senders': ['ada@example.com']},
            'egress': {'filtering': True, 'allowed_domains': ['api.example.com']}})
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'profile', 'create', 'dev').stdout), profile)
        self.run_cli('org', 'profile', 'create', 'dev', '--allow-sender', 'bob@example.com')
        self.assertEqual(json.loads(self.server.requests[-1][3])['inbox'], {'enabled': True, 'allowed_senders': ['bob@example.com']})
        self.run_cli('org', 'profile', 'create', 'dev', '--env', 'BROKEN', code=2)
        catalog = {'items': [
            {'name': 'node', 'includes': '26 · 24 · 22'},
            {'name': 'browser', 'includes': 'Chromium · Playwright', 'requires': ['node']},
            {'name': 'essentials', 'includes': None, 'implicit': True},
        ]}
        def create_route(method, path, body):
            if path == '/toolsets': return 200, {}, catalog
            return 201, {}, profile
        self.server.route = create_route
        self.run_cli('org', 'profile', 'create', 'dev', '--toolsets', 'node,python')
        self.assertEqual(json.loads(self.server.requests[-1][3])['toolsets'], ['node', 'python'])
        self.run_cli('org', 'profile', 'create', 'dev', '--toolsets', 'none')
        self.assertEqual(json.loads(self.server.requests[-1][3])['toolsets'], [])
        self.run_cli('org', 'profile', 'create', 'dev', '--toolsets', 'all')
        self.assertEqual(json.loads(self.server.requests[-1][3])['toolsets'], ['node', 'browser'])
        self.run_cli('org', 'profile', 'create', 'dev', '--toolsets', 'go', '--minimal', code=2)

        self.server.route = lambda *args: (200, {}, [profile, {**profile, 'id': 'prof_9876543210', 'name': 'quiet',
                                                               'env': {}, 'inbox': {'enabled': False, 'allowed_senders': None},
                                                               'egress': {'filtering': False, 'allowed_domains': []}}])
        listing = self.run_cli('org', 'profile', 'ls').stdout.decode()
        self.assertEqual(self.server.requests[-1][:2], ('GET', '/profiles'))
        for cell in ['id', 'name', 'toolsets', 'env', 'inbox', 'senders', 'filter', 'domains', 'updated', 'dev', 'quiet', 'ada@example.com', 'api.example.com', '1970-01-01 00:00:00Z']:
            self.assertIn(cell, listing)
        self.assertIn('node, python', listing)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'profile', 'ls').stdout)[1]['name'], 'quiet')
        self.server.route = lambda *args: (200, {}, [])
        self.assertEqual(self.run_cli('org', 'profile', 'ls').stderr, b'no profiles; run si org profile create <name>\n')

        self.server.route = lambda *args: (200, {}, profile)
        shown = self.run_cli('org', 'profile', 'show', 'dev').stdout.decode()
        self.assertEqual(self.server.requests[-1][1], '/profiles/dev')
        for line in ['id:          prof_0123456789', 'name:        dev', 'toolsets:    node, python', 'env:         DEBUG=1', 'inbox:       on',
                     'senders:     ada@example.com', 'filtering:   on', 'domains:     api.example.com']:
            self.assertIn(line, shown)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'profile', 'show', 'prof_0123456789').stdout), profile)
        self.assertEqual(self.server.requests[-1][1], '/profiles/prof_0123456789')
        self.server.route = lambda *args: (404, {}, error_body('profile_not_found'))
        self.assertEqual(self.run_cli('org', 'profile', 'show', 'missing', code=4).stderr,
                         api_error('profile_not_found', fix='run si org profile ls'))
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'profile', 'show', 'missing', code=4).stderr),
                         {'error': 'This profile does not exist.', 'code': 'profile_not_found', 'fix': 'run si org profile ls',
                          'docs': ERRORS_PAGE + 'profile_not_found'})

        changed = {**profile, 'name': 'staging', 'env': {'DEBUG': '0'}}
        def update_route(method, path, body):
            if path == '/toolsets': return 200, {}, catalog
            return (200, {}, changed) if method == 'PUT' else (200, {}, profile)
        self.server.route = update_route
        self.assertEqual(self.run_cli('org', 'profile', 'update', 'dev', '--name', 'staging', '--env', 'DEBUG=0').stdout, b'staging\n')
        put = [request for request in self.server.requests if request[0] == 'PUT'][-1]
        self.assertEqual(put[1], '/profiles/dev')
        self.assertEqual(json.loads(put[3]), {
            'name': 'staging', 'env': {'DEBUG': '0'},
            'inbox': {'enabled': True, 'allowed_senders': ['ada@example.com']},
            'egress': {'filtering': True, 'allowed_domains': ['api.example.com']}})
        disabled = {**profile, 'inbox': {'enabled': False, 'allowed_senders': None},
                    'egress': {'filtering': False, 'allowed_domains': []}}
        def disabled_route(method, path, body):
            if path == '/toolsets': return 200, {}, catalog
            return (200, {}, disabled) if method == 'PUT' else (200, {}, profile)
        self.server.route = disabled_route
        self.run_cli('org', 'profile', 'update', 'dev', '--no-email', '--no-egress-filter', '--allow-sender', 'bob@example.com', '--allow-domain', 'other.example.com')
        put = [request for request in self.server.requests if request[0] == 'PUT'][-1]
        self.assertEqual(json.loads(put[3])['inbox'], {'enabled': False, 'allowed_senders': ['bob@example.com']})
        self.assertEqual(json.loads(put[3])['egress'], {'filtering': False, 'allowed_domains': ['other.example.com']})
        self.run_cli('org', 'profile', 'update', 'dev', '--toolsets', 'go')
        put = [request for request in self.server.requests if request[0] == 'PUT'][-1]
        self.assertEqual(json.loads(put[3])['toolsets'], ['go'])
        self.run_cli('org', 'profile', 'update', 'dev', '--toolsets', 'none')
        put = [request for request in self.server.requests if request[0] == 'PUT'][-1]
        self.assertEqual(json.loads(put[3])['toolsets'], [])
        self.run_cli('org', 'profile', 'update', 'dev', '--toolsets', 'all')
        put = [request for request in self.server.requests if request[0] == 'PUT'][-1]
        self.assertEqual(json.loads(put[3])['toolsets'], ['node', 'browser'])
        self.run_cli('org', 'profile', 'update', 'dev', '--toolsets', 'go', '--minimal', code=2)
        self.run_cli('org', 'profile', 'update', 'dev', code=2)
        self.run_cli('org', 'profile', 'update', 'dev', '--email', '--no-email', code=2)
        self.server.route = lambda *args: (409, {}, error_body('name_taken'))
        self.assertIn(b'error: This name is already used. (name_taken)', self.run_cli('org', 'profile', 'update', 'dev', '--name', 'taken', code=1).stderr)

        self.server.route = lambda *args: (204, {}, b'')
        self.assertIn(b'deleted profile dev', self.run_cli('org', 'profile', 'rm', 'dev').stderr)
        self.assertEqual((self.server.requests[-1][0], self.server.requests[-1][1]), ('DELETE', '/profiles/dev'))
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'profile', 'rm', 'dev').stdout),
                         {'id': 'dev', 'name': 'dev', 'deleted': True})

    def test_secrets(self):
        secret = {'id': 'sec_0123456789', 'name': 'openai', 'description': None, 'version': 1, 'created_ms': 0, 'updated_ms': 0}
        other = {'id': 'sec_9876543210', 'name': 'anthropic-key', 'description': 'anthropic key', 'version': 3, 'created_ms': 0, 'updated_ms': 0}
        catalog = [
            {'id': 'openai', 'service': 'OpenAI', 'rules': [
                {'domain': 'api.openai.com', 'header': 'authorization', 'value_prefix': 'Bearer ', 'value_format': 'raw'}]},
            {'id': 'anthropic', 'service': 'Anthropic', 'rules': [
                {'domain': 'api.anthropic.com', 'header': 'x-api-key', 'value_prefix': '', 'value_format': 'raw'}]},
            {'id': 'github', 'service': 'GitHub', 'rules': [
                {'domain': 'github.com', 'header': 'authorization', 'value_prefix': '', 'value_format': 'basic_x_access_token'},
                {'domain': 'api.github.com', 'header': 'authorization', 'value_prefix': 'Bearer ', 'value_format': 'raw'}],
             'env': {'GH_TOKEN': 'injected'}},
        ]
        def route(method, path, body):
            if path == '/secrets' and method == 'GET': return (200, {}, [secret, other])
            if path == '/secrets' and method == 'POST': return (201, {}, secret)
            if path == '/secrets/openai' and method == 'PUT': return (200, {}, {**secret, 'version': 2})
            if path == '/secrets/openai' and method == 'PATCH':
                return (200, {}, {**secret, 'description': json.loads(body)['description'] or None})
            if path == '/secrets/openai' and method == 'DELETE': return (204, {}, b'')
            if path == '/secret-injection-presets' and method == 'GET': return (200, {}, catalog)
            if path == '/svms' and method == 'POST': return (201, {}, {'id': ID, 'url': 'https://' + ID + '.test/bin/bash', 'region': 'eu'})
            return (404, {}, error_body('not_found'))
        self.server.route = route

        # The value comes from standard input only; a trailing newline is not part of it.
        self.assertEqual(self.run_cli('org', 'secret', 'create', 'openai', input=b'sk-test\n').stdout, b'openai\n')
        self.assertEqual(self.server.requests[-1][:2], ('POST', '/secrets'))
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'name': 'openai', 'value': 'sk-test'})
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'secret', 'create', 'openai', input=b'sk-test').stdout), secret)
        self.run_cli('org', 'secret', 'create', 'openai', '--description', 'primary key', input=b'sk-test')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'name': 'openai', 'value': 'sk-test', 'description': 'primary key'})
        self.run_cli('org', 'secret', 'create', 'openai', input=b'', code=2)
        self.run_cli('org', 'secret', 'create', 'openai', input=b'\r\n', code=2)

        listing = self.run_cli('org', 'secret', 'ls').stdout.decode()
        self.assertEqual(self.server.requests[-1][:2], ('GET', '/secrets'))
        for cell in ['id', 'name', 'version', 'updated', 'description', 'sec_0123456789', 'openai',
                     'anthropic key', '1970-01-01 00:00:00Z']:
            self.assertIn(cell, listing)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'secret', 'ls').stdout), [secret, other])
        self.server.route = lambda method, path, body: (200, {}, []) if path == '/secrets' else route(method, path, body)
        self.assertEqual(self.run_cli('org', 'secret', 'ls').stderr, b'no secrets; run si org secret create <name>\n')
        self.server.route = route

        self.assertEqual(self.run_cli('org', 'secret', 'describe', 'openai', 'new note').stdout, b'openai\n')
        patch = [request for request in self.server.requests if request[0] == 'PATCH'][-1]
        self.assertEqual(patch[1], '/secrets/openai')
        self.assertEqual(json.loads(patch[3]), {'description': 'new note'})
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'secret', 'describe', 'openai', 'new note').stdout),
                         {**secret, 'description': 'new note'})
        self.run_cli('org', 'secret', 'describe', 'openai', '')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'description': ''})

        self.run_cli('org', 'secret', 'replace', 'openai', input=b'sk-next\r\n')
        put = [request for request in self.server.requests if request[0] == 'PUT'][-1]
        self.assertEqual(put[1], '/secrets/openai')
        self.assertEqual(json.loads(put[3]), {'value': 'sk-next'})
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'secret', 'replace', 'openai', input=b'sk-next').stdout),
                         {**secret, 'version': 2})

        self.assertIn(b'deleted secret openai', self.run_cli('org', 'secret', 'rm', 'openai').stderr)
        self.assertEqual(self.server.requests[-1][:2], ('DELETE', '/secrets/openai'))
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'secret', 'rm', 'openai').stdout),
                         {'id': 'openai', 'name': 'openai', 'deleted': True})

        # A preset expands to an explicit rule with the id of the named secret; a custom rule keeps its prefix.
        self.run_cli('svm', 'create', '--inject', 'openai:openai', '--inject-rule', 'api.example.com:Authorization:anthropic-key:Bearer ')
        created = json.loads(self.server.requests[-1][3])
        self.assertEqual(created['secret_injections'], [
            {'domain': 'api.openai.com', 'header': 'authorization', 'secret_id': 'sec_0123456789', 'value_prefix': 'Bearer ', 'value_format': 'raw'},  # gitleaks:allow - fake fixture id
            {'domain': 'api.example.com', 'header': 'Authorization', 'secret_id': 'sec_9876543210', 'value_prefix': 'Bearer '},  # gitleaks:allow - fake fixture id
        ])
        self.assertNotIn('env', created)
        self.run_cli('svm', 'create', '--inject', 'openai:sec_0123456789')
        self.assertEqual(json.loads(self.server.requests[-1][3])['secret_injections'][0]['secret_id'], 'sec_0123456789')

        # A multi-rule preset adds its environment; an explicit --env wins over it.
        self.run_cli('svm', 'create', '--inject', 'github:openai')
        created = json.loads(self.server.requests[-1][3])
        self.assertEqual(created['secret_injections'], [
            {'domain': 'github.com', 'header': 'authorization', 'secret_id': 'sec_0123456789', 'value_prefix': '', 'value_format': 'basic_x_access_token'},  # gitleaks:allow - fake fixture id
            {'domain': 'api.github.com', 'header': 'authorization', 'secret_id': 'sec_0123456789', 'value_prefix': 'Bearer ', 'value_format': 'raw'},  # gitleaks:allow - fake fixture id
        ])
        self.assertEqual(created['env'], {'GH_TOKEN': 'injected'})
        self.run_cli('svm', 'create', '--inject', 'github:openai', '--env', 'GH_TOKEN=mine')
        self.assertEqual(json.loads(self.server.requests[-1][3])['env'], {'GH_TOKEN': 'mine'})

        self.assertIn(b'no injection preset', self.run_cli('svm', 'create', '--inject', 'missing:openai', code=1).stderr)
        self.assertIn(b'no secret', self.run_cli('svm', 'create', '--inject', 'openai:missing', code=1).stderr)
        self.run_cli('svm', 'create', '--inject', 'openai', code=2)
        self.run_cli('svm', 'create', '--inject-rule', 'api.example.com:authorization', code=2)

    def test_ssh_keys(self):
        self.environment['HOME'] = self.home.name
        ssh = pathlib.Path(self.home.name)/'.ssh'
        ssh.mkdir()
        (ssh/'id_ed25519.pub').write_text('ssh-ed25519 default user@laptop\n')
        key = {'id': 'key0000001', 'name': 'laptop', 'type': 'ssh-ed25519', 'fingerprint': 'SHA256:abc',
               'public_key': 'ssh-ed25519 AAAA', 'added_by': 'test@example.com', 'created_ms': 0}
        self.server.route = lambda *args: (201, {}, key)
        self.assertEqual(self.run_cli('org', 'ssh-key', 'add').stdout, b'added laptop SHA256:abc\n')
        self.assertEqual(self.server.requests[-1][:2], ('POST', '/ssh-keys'))
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'public_key': 'ssh-ed25519 default user@laptop'})
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'ssh-key', 'add').stdout), key)
        self.run_cli('org', 'ssh-key', 'add', '-', input=b'ssh-ed25519 piped\n')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'public_key': 'ssh-ed25519 piped'})
        self.run_cli('org', 'ssh-key', 'add', '-', '--name', 'server', input=b'ssh-ed25519 piped\n')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'public_key': 'ssh-ed25519 piped', 'name': 'server'})
        self.server.route = lambda *args: (409, {}, error_body('key_exists'))
        self.assertEqual(self.run_cli('org', 'ssh-key', 'add', '-', input=b'ssh-ed25519 x', code=1).stderr, api_error('key_exists', fix='Check the request and try again.'))
        self.server.route = lambda *args: (400, {}, error_body('invalid_ssh_key'))
        self.assertEqual(self.run_cli('org', 'ssh-key', 'add', '-', input=b'not a key', code=1).stderr, api_error('invalid_ssh_key', fix='Check the request and try again.'))
        # Without the default file, the error names the path.
        empty = tempfile.TemporaryDirectory()
        self.addCleanup(empty.cleanup)
        self.environment['HOME'] = empty.name
        self.assertIn((pathlib.Path(empty.name)/'.ssh/id_ed25519.pub').as_posix().encode(), self.run_cli('org', 'ssh-key', 'add', code=1).stderr)
        self.environment['HOME'] = self.home.name

        self.server.route = lambda *args: (200, {}, [key])
        listing = self.run_cli('org', 'ssh-key', 'ls').stdout.decode()
        for cell in ['name', 'type', 'fingerprint', 'added by', 'added', 'laptop', 'SHA256:abc', 'test@example.com', '1970-01-01 00:00:00Z']:
            self.assertIn(cell, listing)
        self.assertEqual(self.server.requests[-1][:2], ('GET', '/ssh-keys'))
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'ssh-key', 'ls').stdout), [key])
        self.server.route = lambda *args: (200, {}, [])
        self.assertEqual(self.run_cli('org', 'ssh-key', 'ls').stderr, b'no SSH keys; run si org ssh-key add\n')

        keys = [key, {**key, 'id': 'key0000002', 'name': 'server', 'fingerprint': 'SHA256:def'}]
        self.server.route = lambda method, path, body: (200, {}, keys) if method == 'GET' else (204, {}, b'')
        self.assertIn(b'deleted laptop', self.run_cli('org', 'ssh-key', 'rm', 'SHA256:abc').stderr)
        self.assertEqual((self.server.requests[-1][0], self.server.requests[-1][1]), ('DELETE', '/ssh-keys/key0000001'))
        self.assertIn(b'deleted server', self.run_cli('org', 'ssh-key', 'rm', 'key0000002').stderr)
        self.assertEqual(self.server.requests[-1][1], '/ssh-keys/key0000002')
        self.assertIn(b'deleted server', self.run_cli('org', 'ssh-key', 'rm', 'server').stderr)
        self.assertEqual(self.server.requests[-1][1], '/ssh-keys/key0000002')
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'ssh-key', 'rm', 'laptop').stdout),
                         {'id': 'key0000001', 'name': 'laptop', 'deleted': True})
        keys = [{**key, 'id': 'key0000003', 'name': 'dup', 'fingerprint': 'SHA256:one'},
                {**key, 'id': 'key0000004', 'name': 'dup', 'fingerprint': 'SHA256:two'}]
        error = self.run_cli('org', 'ssh-key', 'rm', 'dup', code=1).stderr
        self.assertIn(b'SHA256:one', error)
        self.assertIn(b'SHA256:two', error)
        self.assertIn(b'no SSH key matches', self.run_cli('org', 'ssh-key', 'rm', 'missing', code=1).stderr)

    def test_grants(self):
        resource = 'https://' + ID + '.slashinfra.dev'
        link = self.run_cli('svm', 'grant', 'create', ID, '--method', 'GET', '--method', 'HEAD', '--path', HOME + '/out/**', '--ttl', '15m').stdout.decode().strip()
        self.assertEqual(link, resource + '/?si_access=fixture-grant')
        path, headers, fields = self.server.token_requests[-1]
        self.assertEqual(path, '/oauth2/token')
        self.assertEqual(fields['grant_type'], ['urn:ietf:params:oauth:grant-type:token-exchange'])
        self.assertEqual(fields['subject_token'], ['fixture-key'])
        self.assertEqual(fields['subject_token_type'], ['urn:ietf:params:oauth:token-type:access_token'])
        self.assertEqual(fields['resource'], [resource])
        self.assertEqual(json.loads(fields['authorization_details'][0]),
                         [{'type': 'si_svm', 'locations': [resource], 'actions': ['GET', 'HEAD'], 'paths': [HOME + '/out/**']}])
        self.assertEqual(headers['authorization'], 'Basic ' + base64.b64encode(b'key_abcdefghijklmnopqrst:fixture-secret').decode())
        # The JSON form carries the same link, token and expiry.
        answer = json.loads(self.run_cli('--json', 'svm', 'grant', 'create', ID, '--method', 'GET', '--path', HOME + '/out/**').stdout)
        self.assertEqual(answer['url'], resource + '/?si_access=fixture-grant')
        self.assertEqual(answer['token'], 'fixture-grant')
        now_ms = int(time.time() * 1000)
        self.assertGreaterEqual(answer['expires_at'], now_ms + 900_000 - 5_000)
        self.assertLessEqual(answer['expires_at'], now_ms + 900_000 + 5_000)
        self.run_cli('svm', 'grant', 'create', ID, '--method', 'POST', '--path', '/bin/bash', '--arg', '-c', '--arg', 'echo ok')
        detail = json.loads(self.server.token_requests[-1][2]['authorization_details'][0])[0]
        self.assertEqual(detail['args'], ['-c', 'echo ok'])
        # The ttl is at most 15 minutes, checked before any request.
        before = len(self.server.token_requests)
        refused = self.run_cli('svm', 'grant', 'create', ID, '--method', 'GET', '--path', '/**', '--ttl', '7d', code=2)
        self.assertIn(b'a grant lives at most 15 minutes; use --ttl 15m or less', refused.stderr)
        self.assertEqual(len(self.server.token_requests), before)
        self.assertEqual(self.run_cli('svm', 'grant', 'revoke', link).stdout, b'revoked\n')
        path, headers, fields = self.server.revocations[-1]
        self.assertEqual(path, '/oauth2/revoke')
        self.assertEqual(fields['token'], ['fixture-grant'])
        self.assertEqual(fields['token_type_hint'], ['access_token'])
        self.assertEqual(headers['authorization'], 'Basic ' + base64.b64encode(b'key_abcdefghijklmnopqrst:fixture-secret').decode())
        self.run_cli('svm', 'grant', 'create', ID, '--method', 'FETCH', '--path', '/**', code=2)
