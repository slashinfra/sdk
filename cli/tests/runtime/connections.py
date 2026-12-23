import json

from .fixture import ID, error_body, svm_detail


class ConnectionsMixin:
    def check_connections_and_profiles(self):
        requests = []
        state = {'list_polls': 0, 'old_api': False, 'service_rows': False, 'old_attach': False, 'batch_pages': False,
                 'batch_no_match': False, 'batch_fail': False}

        def provider_catalog():
            rows = [
                {'id': 'github', 'label': 'GitHub', 'kind': 'github', 'hosts': ['github.com'], 'setup': 'github',
                 'aliases': ['git', 'repos'], 'description': 'Repositories, pull requests, issues and actions.',
                 'group': 'Code and CI', 'ways': ['sign_in']},
                {'id': 'tailscale', 'label': 'Tailscale', 'kind': 'tailscale', 'hosts': ['*.ts.net'], 'setup': 'tailscale',
                 'description': 'Your private network.', 'group': 'Build and host'},
                {'id': 'mcp', 'label': 'MCP server', 'kind': 'mcp', 'hosts': [], 'setup': 'mcp'},
                {'id': 'token', 'label': 'API token', 'kind': 'token', 'hosts': [], 'setup': 'token'},
                {'id': 'oauth_app', 'label': 'OAuth app', 'kind': 'oauth_app', 'hosts': [], 'setup': 'oauth_app'},
                {'id': 'registry', 'label': 'Container registry', 'kind': 'registry', 'hosts': [], 'setup': 'registry'},
                {'id': 'context7', 'label': 'Context7', 'kind': 'mcp', 'hosts': [], 'setup': 'mcp',
                 'aliases': ['docs'], 'description': 'Current documentation of code libraries.',
                 'group': 'Agent tools', 'ways': ['sign_in']},
                {'id': 'openai', 'label': 'OpenAI', 'kind': 'token', 'hosts': ['api.openai.com'], 'setup': 'token',
                 'aliases': ['gpt'], 'description': 'Models and APIs of OpenAI.', 'group': 'Agent tools',
                 'ways': ['token']},
                {'id': 'sentry', 'label': 'Sentry', 'kind': 'mcp', 'hosts': [], 'setup': 'mcp',
                 'aliases': ['errors'], 'description': 'Errors, issues and performance data of your apps.',
                 'group': 'Monitoring and analytics', 'ways': ['sign_in', 'token'], 'url': 'https://mcp.sentry.dev/mcp'},
                {'id': 'slack', 'label': 'Slack', 'kind': 'oauth2', 'hosts': ['slack.com'], 'setup': 'oauth2',
                 'description': 'Messages, channels and workspaces.', 'group': 'Communication',
                 'ways': ['sign_in', 'token']},
                {'id': 'stripe', 'label': 'Stripe', 'kind': 'oauth2', 'hosts': ['api.stripe.com'], 'setup': 'oauth2',
                 'aliases': ['payments', 'billing'], 'description': 'Payments, customers, invoices and subscriptions.',
                 'group': 'Business', 'ways': ['sign_in', 'token']},
                {'id': 'linear', 'label': 'Linear', 'kind': 'oauth2', 'hosts': ['api.linear.app'], 'setup': 'oauth2',
                 'aliases': ['issues'], 'description': 'Issues, projects and cycles.', 'group': 'Work and design',
                 'ways': ['sign_in']},
            ]
            if state.get('old_api'):
                for row in rows:
                    row.pop('ways', None)
                    row.pop('group', None)
                    row.pop('description', None)
            return rows

        def connection_rows():
            rows = [
                {'id': 'conn_a', 'name': 'github', 'provider': 'github', 'account': 'acme', 'status': 'active', 'created_ms': 0},
                {'id': 'conn_b', 'name': 'tailscale', 'provider': 'tailscale', 'account': 'acme.ts.net', 'status': 'active', 'created_ms': 0},
                {'id': 'conn_c', 'name': 'slack', 'provider': 'slack', 'account': 'acme.slack.com', 'status': 'reconnect', 'created_ms': 0},
            ]
            if state.get('service_rows'):
                rows[0] = {'id': 'conn_a', 'name': 'sentry', 'provider': 'token', 'service': 'sentry',
                           'account': 'acme', 'status': 'active', 'created_ms': 0}
            return rows

        def profile_row(name='web-team', **overrides):
            row = {
                'id': 'prof_agents', 'project': 'proj_x', 'name': name, 'env': {'STRIPE_KEY': 'injected'},
                'inbox': {'enabled': False, 'allowed_senders': None},
                'egress': {'filtering': False, 'allowed_domains': []},
                'secret_injections': [], 'github': None, 'connections': ['github'],
                'labels': {'role': 'web'}, 'toolsets': ['node', 'gh'],
                'concurrency': 64, 'created_ms': 0, 'updated_ms': 0,
            }
            row.update(overrides)
            return row

        def route(method, path, body):
            base = path.split('?', 1)[0]
            requests.append((method, path, body))
            if method == 'GET' and base == '/connection-providers':
                return 200, {}, provider_catalog()
            if method == 'GET' and base == '/projects/default':
                if state.get('project_refused'):
                    return 403, {}, error_body('forbidden_permission')
                return 200, {}, {'id': 'proj_x', 'name': 'default', 'created_ms': 0, 'default_profile': {'id': 'prof_agents', 'name': 'agents'}}
            if method == 'GET' and base == '/profiles':
                return 200, {}, [profile_row('agents'), profile_row('web-team', id='prof_web')]
            if method == 'GET' and base == '/profiles/prof_agents':
                return 200, {}, profile_row('agents')
            if method == 'POST' and base == '/connections':
                data = json.loads(body)
                provider = data['provider']
                if provider == 'github':
                    return 200, {}, {'id': 'conn_a', 'authorize_url': 'https://github.com/login/oauth/authorize?state=s'}
                if provider == 'tailscale':
                    return 200, {}, {
                        'id': 'conn_t',
                        'setup': {
                            'issuer': 'https://auth.slashinfra.com/workloads',
                            'subject': 'connection:conn_t',
                            'scope': 'auth_keys',
                            'tag': 'tag:slashinfra',
                            'url': 'https://console.tailscale.com/admin/settings/trust-credentials/add',
                        },
                    }
                if provider == 'api_key':
                    return 201, {}, {
                        'id': 'conn_k', 'project': 'proj_x', 'name': data['name'],
                        'provider': 'token', 'account': data['hosts'][0], 'status': 'active', 'created_ms': 0,
                    }
                if provider == 'token':
                    service = data.get('service', data['name'])
                    answer = {
                        'id': 'conn_s', 'project': 'proj_x', 'name': data['name'],
                        'provider': 'token', 'account': service, 'status': 'active', 'created_ms': 0,
                    }
                    if not state.get('old_api') and 'service' in data:
                        answer['service'] = data['service']
                    if service == 'sentry':
                        answer['url'] = 'https://mcp.sentry.dev/mcp'
                    return 201, {}, answer
                if provider == 'mcp':
                    return 201, {}, {
                        'id': 'conn_m', 'project': 'proj_x', 'name': data.get('name', 'mcp'),
                        'provider': 'mcp', 'account': 'example.com', 'status': 'active', 'created_ms': 0,
                        'url': data['url'],
                    }
                if provider == 'oauth_app':
                    return 200, {}, {'id': 'conn_o', 'authorize_url': 'https://example.com/oauth/authorize?state=o'}
                if provider == 'sentry':
                    return 200, {}, {'id': 'conn_e', 'authorize_url': 'https://mcp.sentry.dev/oauth?state=e'}
                if provider == 'linear':
                    return 400, {}, error_body('provider_unavailable')
                if provider == 'slack':
                    return 200, {}, {'id': 'conn_a', 'authorize_url': 'https://slack.com/oauth/v2/authorize?state=s'}
            if method == 'POST' and base.startswith('/connections/') and base.endswith(('/attach', '/detach')):
                if state.get('old_attach'):
                    return 404, {}, error_body('not_found')
                data = json.loads(body)
                key = 'attached' if base.endswith('/attach') else 'detached'
                if state.get('batch_no_match'):
                    return 200, {}, {key: [], 'failed': [], 'next_cursor': None}
                if state.get('batch_pages'):
                    if data.get('cursor') == 'page2':
                        return 200, {}, {key: [{'id': 'svm_2', 'name': 'ui'}], 'failed': [], 'next_cursor': None}
                    return 200, {}, {
                        key: [{'id': 'svm_1', 'name': 'api'}],
                        'failed': [
                            {'name': 'web', 'code': 'connection_conflict', 'details': {'host': 'api.example.com'}},
                            {'name': 'ghost', 'code': 'svm_not_found'},
                        ],
                        'next_cursor': 'page2',
                    }
                if state.get('batch_fail'):
                    return 200, {}, {
                        key: [],
                        'failed': [{'name': 'web', 'code': 'forbidden_permission'}],
                        'next_cursor': None,
                    }
                return 200, {}, {key: [{'id': 'svm_1', 'name': 'api'}], 'failed': [], 'next_cursor': None}
            if method == 'GET' and base == '/connections/conn_a':
                state['list_polls'] += 1
                if state['list_polls'] == 1:
                    return 404, {}, error_body('connection_not_found')
                return 200, {}, {
                    'id': 'conn_a', 'project': 'proj_x', 'name': 'github', 'provider': 'github',
                    'account': 'acme', 'status': 'active', 'created_ms': 0,
                }
            if method == 'GET' and base == '/connections':
                return 200, {}, connection_rows()
            if method == 'GET' and base == '/connections/github':
                return 200, {}, {
                    'id': 'conn_a', 'project': 'proj_x', 'name': 'github', 'provider': 'github',
                    'account': 'acme', 'status': 'active', 'created_ms': 0,
                    'used_by': {'count': 2, 'first': [{'kind': 'svm', 'id': ID, 'name': 'api'}]},
                    'secret_id': 'connection:conn_a', 'secret_injections': [], 'env': {},
                }
            if method == 'GET' and base == '/connections/github/repositories':
                if state.get('repositories_status'):
                    return state['repositories_status'], {}, error_body('provider_unavailable')
                return 200, {}, {'repositories': ['api', 'web'], 'manage_url': 'https://github.com/settings/installations/1'}
            if method == 'GET' and base == '/connections/docs':
                return 200, {}, {
                    'id': 'conn_m', 'project': 'proj_x', 'name': 'docs', 'provider': 'mcp', 'account': 'mcp.example.com',
                    'url': 'https://mcp.example.com/mcp', 'status': 'active', 'created_ms': 0, 'used_by': {'count': 0, 'first': []},
                }
            if method == 'GET' and base == '/connections/sentry':
                row = {
                    'id': 'conn_e', 'project': 'proj_x', 'name': 'sentry', 'provider': 'token', 'account': 'sentry',
                    'url': 'https://mcp.sentry.dev/mcp', 'status': 'active', 'created_ms': 0,
                    'used_by': {'count': 0, 'first': []},
                }
                if not state.get('old_api'):
                    row['service'] = 'sentry'
                return 200, {}, row
            if method == 'PATCH' and base == '/connections/github':
                data = json.loads(body)
                return 200, {}, {
                    'id': 'conn_a', 'project': 'proj_x', 'name': data['name'], 'provider': 'github',
                    'account': 'acme', 'status': 'active', 'created_ms': 0,
                }
            if method == 'DELETE' and base == '/connections/github':
                return 204, {}, b''
            if method == 'POST' and base == '/connections/slack/reconnect':
                return 200, {}, {'id': 'conn_c', 'authorize_url': 'https://slack.com/oauth/v2/authorize?state=r'}
            if method == 'GET' and base == '/connections/conn_c':
                return 200, {}, {
                    'id': 'conn_c', 'project': 'proj_x', 'name': 'slack', 'provider': 'slack',
                    'account': 'acme.slack.com', 'status': 'active', 'created_ms': 0,
                }
            if method == 'PUT' and base == '/svms/api/connections/linear':
                return 200, {}, svm_detail()
            if method == 'DELETE' and base == '/svms/api/connections/linear':
                return 200, {}, svm_detail()
            if method == 'PUT' and base == '/svms/api/connections/slack':
                return 409, {}, error_body('connection_not_active')
            if method == 'POST' and base == '/connections/conn_t/finish':
                return 200, {}, {
                    'id': 'conn_t', 'project': 'proj_x', 'name': 'tailscale', 'provider': 'tailscale',
                    'account': 'acme.ts.net', 'status': 'active', 'created_ms': 0,
                }
            if method == 'POST' and base == '/profiles':
                data = json.loads(body)
                return 201, {}, profile_row(data['name'])
            if method == 'POST' and base == '/svms/worker-1/apply-profile':
                return 200, {}, {'added': ['connection:github', 'env:STRIPE_KEY'], 'changed': ['label:role']}
            if method == 'GET' and base == '/profiles/agents':
                return 200, {}, {'id': 'prof_agents', 'project': 'proj_x', 'name': 'agents'}
            if method == 'GET' and base == '/profiles/web-team':
                return 200, {}, profile_row()
            if method == 'PUT' and base == '/profiles/web-team':
                data = json.loads(body)
                return 200, {}, profile_row(name=data['name'])
            if method == 'PATCH' and base.startswith('/projects/'):
                return 200, {}, {'id': 'proj_x', 'name': 'default', 'created_ms': 0}
            if method == 'POST' and base == '/svms':
                data = json.loads(body)
                if data.get('profile_id') == 'missing':
                    return 404, {}, error_body('profile_not_found')
                return 201, {}, {
                    'id': ID, 'name': data.get('name', 'quiet-otter'), 'state': 'queued',
                    'created_ms': 0, 'default': False,
                }
            if method == 'GET' and base == '/profiles':
                return 200, {}, [profile_row()]
            return 200, {}, {'id': ID, 'state': 'running', 'created_ms': 0}

        self.server.route = route

        with self.subTest(step='connection ls prints the screen table'):
            listed = self.run_cli('connection', 'ls')
            self.assertEqual(
                listed.stdout.decode(),
                'NAME       PROVIDER   ACCOUNT         STATUS\n'
                'github     github     acme            active\n'
                'tailscale  tailscale  acme.ts.net     active\n'
                'slack      slack      acme.slack.com  reconnect\n',
            )

        with self.subTest(step='redirect add waits until the connection exists'):
            requests.clear()
            state['list_polls'] = 0
            added = self.run_cli('connection', 'add', 'github')
            self.assertIn('connected github', added.stdout.decode())
            self.assertIn('https://github.com/login/oauth/authorize?state=s', added.stdout.decode())
            body = json.loads(next(body for method, path, body in requests if method == 'POST' and path == '/connections'))
            self.assertEqual(body, {'provider': 'github'})
            self.assertTrue(any(method == 'GET' and path == '/connections/conn_a' for method, path, _ in requests))
            self.assertGreaterEqual(state['list_polls'], 2)

        with self.subTest(step='redirect add --no-wait prints the id and link'):
            requests.clear()
            added = self.run_cli('connection', 'add', 'github', '--no-wait')
            lines = added.stdout.decode().splitlines()
            self.assertEqual(lines, ['conn_a', 'https://github.com/login/oauth/authorize?state=s'])
            self.assertFalse(any(path == '/connections/conn_a' for _, path, _ in requests[1:]))

        with self.subTest(step='pasted token connection sends the token from stdin only'):
            requests.clear()
            token = 'sk_live_fixture_secret'
            connected = self.run_cli('connection', 'add', 'stripe', '--token-stdin', input=(token + '\n').encode())
            self.assertEqual(connected.stdout.decode().strip(), 'connected stripe')
            self.assertNotIn(token.encode(), connected.stdout + connected.stderr)
            body = json.loads(next(body for method, path, body in requests if method == 'POST' and path == '/connections'))
            self.assertEqual(body, {'provider': 'token', 'service': 'stripe', 'name': 'stripe', 'token': token})

        with self.subTest(step='provider the API does not offer answers its error'):
            refused = self.run_cli('connection', 'add', 'linear', code=1)
            self.assertIn(b'This provider is not available. (provider_unavailable)', refused.stderr)

        with self.subTest(step='a redirect provider takes --name, --scope and --project'):
            requests.clear()
            added = self.run_cli(
                'connection', 'add', 'slack', '--name', 'team-slack', '--scope', 'chat:write',
                '--project', 'staging', '--no-wait',
                environment={'SI_PROJECT': 'staging'},
            )
            self.assertEqual(added.stdout.decode().splitlines()[0], 'conn_a')
            body = json.loads(next(body for method, path, body in requests if method == 'POST' and path == '/connections'))
            self.assertEqual(body, {
                'provider': 'slack', 'name': 'team-slack', 'scopes': ['chat:write'], 'project': 'staging',
            })

        with self.subTest(step='a custom API token sends its hosts, header and prefix'):
            requests.clear()
            added = self.run_cli(
                'connection', 'add', 'token', '--name', 'billing', '--host', 'api.example.com',
                '--header', 'Authorization: Bearer', '--token-stdin', input=b'tok_custom\n',
            )
            self.assertEqual(added.stdout.decode().strip(), 'connected billing')
            self.assertNotIn(b'tok_custom', added.stdout + added.stderr)
            body = json.loads(requests[0][2])
            self.assertEqual(body, {
                'provider': 'token', 'name': 'billing', 'hosts': ['api.example.com'],
                'token': 'tok_custom', 'header': 'authorization', 'prefix': 'Bearer ',
            })

        with self.subTest(step='an MCP server takes its URL, client id and fixed token'):
            requests.clear()
            added = self.run_cli(
                'connection', 'add', 'mcp', 'https://mcp.example.com/sse', '--name', 'docs',
                '--client-id', 'mcp-client', '--token-stdin', input=b'mcp-token\n',
            )
            self.assertEqual(added.stdout.decode().strip(), 'connected docs')
            self.assertNotIn(b'mcp-token', added.stdout + added.stderr)
            body = json.loads(requests[0][2])
            self.assertEqual(body, {
                'provider': 'mcp', 'url': 'https://mcp.example.com/sse', 'name': 'docs',
                'client_id': 'mcp-client', 'token': 'mcp-token',
            })

        with self.subTest(step='an OAuth app takes its own endpoints and hosts'):
            requests.clear()
            added = self.run_cli(
                'connection', 'add', 'oauth-app', '--name', 'own', '--client-id', 'app-id',
                '--client-secret-stdin', '--authorize-url', 'https://example.com/auth',
                '--token-url', 'https://example.com/token', '--scope', 'read', '--scope', 'write',
                '--host', 'api.example.com', '--no-wait', input=b'app-secret\n',
            )
            self.assertEqual(added.stdout.decode().splitlines(), ['conn_o', 'https://example.com/oauth/authorize?state=o'])
            self.assertNotIn(b'app-secret', added.stdout + added.stderr)
            body = json.loads(requests[0][2])
            self.assertEqual(body, {
                'provider': 'oauth_app', 'name': 'own', 'client_id': 'app-id',
                'client_secret': 'app-secret', 'scopes': ['read', 'write'], 'hosts': ['api.example.com'],
                'authorize_url': 'https://example.com/auth', 'token_url': 'https://example.com/token',
            })

        with self.subTest(step='an OAuth app discovers its endpoints from an issuer'):
            requests.clear()
            added = self.run_cli(
                'connection', 'add', 'oauth-app', '--name', 'own', '--client-id', 'app-id',
                '--client-secret-stdin', '--issuer', 'https://issuer.example.com', '--scope', 'read',
                '--host', 'api.example.com', '--no-wait', input=b'app-secret\n',
            )
            self.assertEqual(added.stdout.decode().splitlines()[0], 'conn_o')
            body = json.loads(requests[0][2])
            self.assertEqual(body['issuer'], 'https://issuer.example.com')
            self.assertNotIn('authorize_url', body)
            self.assertNotIn('token_url', body)
            self.assertNotIn(b'app-secret', added.stdout + added.stderr)

        with self.subTest(step='show, rename, reconnect and rm use the connection routes'):
            requests.clear()
            shown = self.run_cli('connection', 'show', 'github')
            self.assertIn('used by:     2', shown.stdout.decode())
            self.assertNotIn('url:', shown.stdout.decode())
            self.assertTrue(shown.stdout.decode().endswith('used by:     2\nrepositories:\n  api\n  web\n'))
            for status, notice in ((404, ''), (502, 'could not read the repositories from GitHub; try again in a moment\n')):
                state['repositories_status'] = status
                failed = self.run_cli('connection', 'show', 'github')
                self.assertTrue(failed.stdout.decode().endswith('used by:     2\n'))
                self.assertEqual(failed.stderr.decode(), notice)
            state['repositories_status'] = None
            requests.clear()
            self.assertIn('url:         https://mcp.example.com/mcp', self.run_cli('connection', 'show', 'docs').stdout.decode())
            requests.clear()
            renamed = self.run_cli('connection', 'rename', 'github', 'work-github')
            self.assertEqual(renamed.stdout.decode().strip(), 'renamed to work-github')
            self.assertEqual(json.loads(requests[0][2]), {'name': 'work-github'})
            reconnected = self.run_cli('connection', 'reconnect', 'slack')
            self.assertIn('connected slack', reconnected.stdout.decode())
            self.assertTrue(any(method == 'POST' and path == '/connections/slack/reconnect' for method, path, _ in requests))
            removed = self.run_cli('connection', 'rm', 'github')
            self.assertIn('deleted connection github', removed.stderr.decode())
            self.assertTrue(any(method == 'DELETE' and path == '/connections/github' for method, path, _ in requests))

        with self.subTest(step='connection ls scopes the project'):
            requests.clear()
            self.run_cli('connection', 'ls', '--project', 'staging', environment={'SI_PROJECT': 'staging'})
            self.assertEqual(requests[0][1], '/connections?project=staging')

        with self.subTest(step='attach and detach change only the SVM connections'):
            requests.clear()
            attached = self.run_cli('connection', 'attach', 'api', 'linear')
            self.assertEqual(attached.stdout, b'')
            self.assertEqual(attached.stderr, b'')
            detached = self.run_cli('connection', 'detach', 'api', 'linear')
            self.assertEqual(detached.stdout, b'')
            self.assertEqual(detached.stderr, b'')
            self.assertEqual(
                [(method, path) for method, path, _ in requests],
                [('PUT', '/svms/api/connections/linear'), ('DELETE', '/svms/api/connections/linear')],
            )
            self.assertEqual([body for _, _, body in requests], [b'', b''])

        with self.subTest(step='attaching a connection that needs reconnecting names the fix'):
            refused = self.run_cli('connection', 'attach', 'api', 'slack', code=1)
            self.assertIn(b'slack needs reconnecting: si connection reconnect slack', refused.stderr)

        with self.subTest(step='Tailscale without a terminal prints setup JSON and finishes with --client-id'):
            requests.clear()
            first = self.run_cli('connection', 'add', 'tailscale', piped=True)
            answer = json.loads(first.stdout)
            self.assertEqual(answer['scope'], 'auth_keys')
            self.assertEqual(answer['subject'], 'connection:conn_t')
            self.assertEqual(answer['tag'], 'tag:slashinfra')
            self.assertEqual(answer['url'], 'https://console.tailscale.com/admin/settings/trust-credentials/add')
            second = self.run_cli('connection', 'add', 'tailscale', '--client-id', 'kQ3xCNTRL')
            self.assertEqual(second.stdout.decode().strip(), 'connected tailscale')
            finish = [(method, path, body) for method, path, body in requests if method == 'POST' and path.startswith('/connections/conn_t/')]
            self.assertEqual(len(finish), 1)
            self.assertEqual(finish[0][1], '/connections/conn_t/finish')
            self.assertEqual(json.loads(finish[0][2]), {'client_id': 'kQ3xCNTRL', 'tag': 'tag:slashinfra'})
            self.assertNotIn(b'kQ3xCNTRL', first.stdout)

        expected_catalog = provider_catalog()
        with self.subTest(step='T05 point 1: connection add lists the service catalog'):
            requests.clear()
            catalog = self.run_cli('connection', 'add')
            self.assertEqual(catalog.stdout.decode(), (
                'Code and CI\n'
                '  github     Repositories, pull requests, issues and actions.\n'
                'Build and host\n'
                '  tailscale  Your private network.\n'
                'Agent tools\n'
                '  context7   Current documentation of code libraries.\n'
                '  openai     Models and APIs of OpenAI.\n'
                'Monitoring and analytics\n'
                '  sentry     Errors, issues and performance data of your apps.\n'
                'Communication\n'
                '  slack      Messages, channels and workspaces.\n'
                'Business\n'
                '  stripe     Payments, customers, invoices and subscriptions.\n'
                'Work and design\n'
                '  linear     Issues, projects and cycles.\n'
                'Anything else\n'
                '  mcp        Any MCP server by its URL.\n'
                '  api-key    An API key for hosts that you name.\n'
                '  oauth-app  Your own OAuth app.\n'
                '  registry   A private container registry.\n'
                '\n'
                'Connect one: si connection add <service>\n'
            ))
            self.assertEqual(requests, [('GET', '/connection-providers', b'')])
            requests.clear()
            catalog_json = self.run_cli('connection', 'add', '--json', piped=True)
            self.assertEqual(json.loads(catalog_json.stdout), expected_catalog)
            narrow = self.run_cli('connection', 'add', columns=40)
            sentry_line = next(line for line in narrow.stdout.decode().splitlines() if line.strip().startswith('sentry'))
            self.assertEqual(len(sentry_line), 40)
            self.assertTrue(sentry_line.endswith('…'))
            piped = self.run_cli('connection', 'add', piped=True)
            self.assertIn('Errors, issues and performance data of your apps.', piped.stdout.decode())
            self.assertNotIn('…', piped.stdout.decode())

        with self.subTest(step='T05 point 2: connection add resolves services and checks their ways'):
            requests.clear()
            by_label = self.run_cli('connection', 'add', 'SENTRY', '--no-wait')
            self.assertEqual(by_label.stdout.decode().splitlines(), ['conn_e', 'https://mcp.sentry.dev/oauth?state=e'])
            self.assertEqual(requests[0][:2], ('GET', '/connection-providers'))
            self.assertEqual(json.loads(next(body for method, path, body in requests if method == 'POST')), {'provider': 'sentry'})
            requests.clear()
            by_alias = self.run_cli('connection', 'add', 'errors', '--token-stdin', input=b'key\n')
            self.assertEqual(by_alias.stdout.decode(), 'connected sentry\n')
            self.assertEqual(requests[0][:2], ('GET', '/connection-providers'))
            self.assertEqual(
                json.loads(next(body for method, path, body in requests if method == 'POST')),
                {'provider': 'token', 'service': 'sentry', 'name': 'sentry', 'token': 'key'},
            )
            requests.clear()
            unknown = self.run_cli('connection', 'add', 'sentr', code=2)
            self.assertIn(b'error: no service "sentr"; did you mean sentry? (invalid_arguments)', unknown.stderr)
            self.assertIn(b'fix: run si connection add to list the services, or si connection add mcp <url> for any MCP server', unknown.stderr)
            self.assertEqual([(method, path) for method, path, _ in requests], [('GET', '/connection-providers')])
            prefixed = self.run_cli('connection', 'add', 'stri', code=2)
            self.assertIn(b'no service "stri"; did you mean stripe?', prefixed.stderr)
            distant = self.run_cli('connection', 'add', 'zzzz', code=2)
            self.assertIn(b'no service "zzzz"', distant.stderr)
            self.assertNotIn(b'did you mean', distant.stderr)
            requests.clear()
            no_key = self.run_cli('connection', 'add', 'openai', code=2)
            self.assertIn(
                b'error: OpenAI takes an API key; pipe it in:\n  printf \'%s\' "$KEY" | si connection add openai --key-stdin',
                no_key.stderr,
            )
            self.assertEqual([(method, path) for method, path, _ in requests], [('GET', '/connection-providers')])
            requests.clear()
            wrong_way = self.run_cli('connection', 'add', 'github', '--token-stdin', input=b'key\n', code=2)
            self.assertIn(b'error: GitHub connects with a sign-in, not a token; run si connection add github', wrong_way.stderr)
            self.assertEqual([(method, path) for method, path, _ in requests], [('GET', '/connection-providers')])

        with self.subTest(step='T05 point 2: older API without ways or service still accepts a token and lists'):
            state['old_api'] = True
            try:
                requests.clear()
                added = self.run_cli('connection', 'add', 'github', '--token-stdin', input=b'old-key\n')
                self.assertEqual(added.stdout.decode(), 'connected github\n')
                self.assertEqual(
                    json.loads(next(body for method, path, body in requests if method == 'POST')),
                    {'provider': 'token', 'service': 'github', 'name': 'github', 'token': 'old-key'},
                )
                listed = self.run_cli('connection', 'ls')
                self.assertEqual(listed.stdout.decode(), (
                    'NAME       PROVIDER   ACCOUNT         STATUS\n'
                    'github     github     acme            active\n'
                    'tailscale  tailscale  acme.ts.net     active\n'
                    'slack      slack      acme.slack.com  reconnect\n'
                ))
                shown = self.run_cli('connection', 'show', 'sentry')
                self.assertNotIn(b'service:', shown.stdout)
            finally:
                state['old_api'] = False

        with self.subTest(step='T05 point 3: connection add prints the next commands'):
            requests.clear()
            direct = self.run_cli('connection', 'add', 'sentry', '--token-stdin', input=b'key\n')
            self.assertEqual(direct.stdout.decode(), 'connected sentry\n')
            self.assertEqual(direct.stderr.decode(), (
                'next:\n'
                '  si connection attach <SVM> sentry\n'
                '  claude mcp add --scope user --transport http sentry https://mcp.sentry.dev/mcp     (in the SVM)\n'
            ))
            quoted = self.run_cli('connection', 'add', 'mcp', 'https://mcp.example.com/mcp?login', '--name', 'docs')
            self.assertIn(
                b"  claude mcp add --scope user --transport http docs 'https://mcp.example.com/mcp?login'     (in the SVM)\n", quoted.stderr,
            )
            without_url = self.run_cli('connection', 'add', 'stripe', '--token-stdin', input=b'key\n')
            self.assertEqual(without_url.stdout.decode(), 'connected stripe\n')
            self.assertEqual(without_url.stderr.decode(), 'next:\n  si connection attach <SVM> stripe\n')
            json_add = self.run_cli('connection', 'add', 'sentry', '--token-stdin', '--json', input=b'key\n', piped=True)
            self.assertEqual(json.loads(json_add.stdout)['name'], 'sentry')
            self.assertNotIn(b'next:', json_add.stderr)
            no_wait = self.run_cli(
                'connection', 'add', 'mcp', 'https://mcp.example.com/sse', '--name', 'docs',
                '--token-stdin', '--no-wait', input=b'key\n',
            )
            self.assertEqual(no_wait.stdout.decode(), 'connected docs\n')
            self.assertNotIn(b'next:', no_wait.stderr)
            reconnected = self.run_cli('connection', 'reconnect', 'slack')
            self.assertIn('connected slack', reconnected.stdout.decode())
            self.assertNotIn(b'next:', reconnected.stderr)

        with self.subTest(step='T05 point 4: connection ls and show name the service'):
            state['service_rows'] = True
            try:
                listed = self.run_cli('connection', 'ls')
                self.assertEqual(listed.stdout.decode(), (
                    'NAME       PROVIDER   ACCOUNT         STATUS\n'
                    'sentry     sentry     acme            active\n'
                    'tailscale  tailscale  acme.ts.net     active\n'
                    'slack      slack      acme.slack.com  reconnect\n'
                ))
            finally:
                state['service_rows'] = False
            shown = self.run_cli('connection', 'show', 'sentry').stdout.decode().splitlines()
            provider = shown.index('provider:    token')
            service = shown.index('service:     sentry')
            account = shown.index('account:     sentry')
            self.assertLess(provider, service)
            self.assertLess(service, account)

        with self.subTest(step='T05 point 5: provider help and completion'):
            help_output = self.run_cli('connection', 'add', '--help').stdout.decode()
            self.assertIn('The service, such as github, linear or sentry; without one, list them all', help_output)
            self.assertIn('Examples:\n  si connection add\n  si connection add sentry\n', help_output)
            self.assertIn('--key-stdin', help_output)
            self.assertIn('--token-stdin', help_output)
            self.assertNotIn('si connection add token', help_output)
            self.assertIn('si connection add api-key --name billing --host api.example.com --key-stdin', help_output)
            requests.clear()
            completion = self.complete(['si', 'connection', 'add', ''], 3)
            self.assertEqual(completion.returncode, 0, completion.stderr.decode())
            candidates = set(completion.stdout.decode().splitlines())
            self.assertTrue({'github', 'sentry', 'oauth-app', 'api-key'}.issubset(candidates), candidates)
            self.assertNotIn('oauth_app', candidates)
            self.assertNotIn('token', candidates)
            self.assertTrue(any(method == 'GET' and path == '/connection-providers' for method, path, _ in requests))

        with self.subTest(step='T17 point 1: connection attach and detach with labels'):
            requests.clear()
            state.update(batch_pages=False, batch_no_match=False, batch_fail=False, old_attach=False)
            attached = self.run_cli('connection', 'attach', '--label', 'role=agent', 'sentry')
            self.assertEqual(attached.stdout, b'')
            self.assertEqual(attached.stderr.decode(), 'attached sentry to 1 SVM\n')
            self.assertEqual(
                [(method, path, json.loads(body)) for method, path, body in requests],
                [('POST', '/connections/sentry/attach', {'labels': {'role': 'agent'}})],
            )
            requests.clear()
            detached = self.run_cli('connection', 'detach', '--label', 'role=agent', 'sentry')
            self.assertEqual(detached.stdout, b'')
            self.assertEqual(detached.stderr.decode(), 'detached sentry from 1 SVM\n')
            self.assertEqual(
                [(method, path, json.loads(body)) for method, path, body in requests],
                [('POST', '/connections/sentry/detach', {'labels': {'role': 'agent'}})],
            )
            requests.clear()
            state['batch_pages'] = True
            paged = self.run_cli('connection', 'attach', '--label', 'role=agent', '--label', 'env=prod', 'sentry', code=1)
            self.assertEqual(
                paged.stderr.decode(),
                'attached sentry to 2 SVMs\n'
                'web: This connection conflicts with another rule for the same host. (api.example.com)\n'
                'ghost: This SVM does not exist.\n',
            )
            self.assertEqual(
                [json.loads(body) for _, _, body in requests],
                [
                    {'labels': {'role': 'agent', 'env': 'prod'}},
                    {'labels': {'role': 'agent', 'env': 'prod'}, 'cursor': 'page2'},
                ],
            )
            state['batch_pages'] = False
            requests.clear()
            paged_json = self.run_cli(
                'connection', 'attach', '--label', 'role=agent', 'sentry', '--json', piped=True
            )
            self.assertEqual(
                json.loads(paged_json.stdout),
                {'attached': [{'id': 'svm_1', 'name': 'api'}], 'failed': []},
            )
            requests.clear()
            state['batch_pages'] = True
            json_pages = self.run_cli(
                'connection', 'attach', '--label', 'role=agent', 'sentry', 'linear', '--json', piped=True, code=1
            )
            self.assertEqual(
                json.loads(json_pages.stdout),
                [
                    {
                        'connection': 'sentry',
                        'attached': [{'id': 'svm_1', 'name': 'api'}, {'id': 'svm_2', 'name': 'ui'}],
                        'failed': [
                            {'name': 'web', 'code': 'connection_conflict', 'details': {'host': 'api.example.com'}},
                            {'name': 'ghost', 'code': 'svm_not_found'},
                        ],
                    },
                    {
                        'connection': 'linear',
                        'attached': [{'id': 'svm_1', 'name': 'api'}, {'id': 'svm_2', 'name': 'ui'}],
                        'failed': [
                            {'name': 'web', 'code': 'connection_conflict', 'details': {'host': 'api.example.com'}},
                            {'name': 'ghost', 'code': 'svm_not_found'},
                        ],
                    },
                ],
            )
            state['batch_pages'] = False
            requests.clear()
            state['batch_no_match'] = True
            no_match = self.run_cli('connection', 'attach', '--label', 'role=agent', 'sentry', 'linear')
            self.assertEqual(no_match.stderr.decode(), 'no SVM has the label role=agent\n')
            many = self.run_cli(
                'connection', 'detach', '--label', 'role=agent', '--label', 'env=prod', 'sentry'
            )
            self.assertEqual(many.stderr.decode(), 'no SVM has the labels role=agent, env=prod\n')
            state['batch_no_match'] = False
            state['batch_fail'] = True
            failed = self.run_cli('connection', 'attach', '--label', 'role=agent', 'sentry', code=1)
            self.assertEqual(failed.stderr.decode(), 'web: The credential does not have this permission.\n')
            state['batch_fail'] = False
            state['old_attach'] = True
            old = self.run_cli('connection', 'attach', '--label', 'role=agent', 'sentry', code=1)
            self.assertIn(b'this API does not support --label yet', old.stderr)
            state['old_attach'] = False
            requests.clear()
            old_no_label = self.run_cli('connection', 'detach', 'api', 'linear', 'sentry')
            self.assertEqual(
                [(method, path) for method, path, _ in requests],
                [
                    ('DELETE', '/svms/api/connections/linear'),
                    ('DELETE', '/svms/api/connections/sentry'),
                ],
            )
            self.assertEqual(old_no_label.stdout, b'')

        with self.subTest(step='T17 point 2: api-key add sends the send_as choice'):
            requests.clear()
            added = self.run_cli(
                'connection', 'add', 'api-key', '--name', 'billing', '--host', 'api.example.com',
                '--key-stdin', input=b'sk_live_fixture\n',
            )
            self.assertEqual(added.stdout.decode().strip(), 'connected billing')
            self.assertNotIn(b'sk_live_fixture', added.stdout + added.stderr)
            self.assertEqual(
                json.loads(requests[0][2]),
                {
                    'provider': 'api_key', 'name': 'billing', 'hosts': ['api.example.com'],
                    'key': 'sk_live_fixture', 'send_as': 'bearer',
                },
            )
            requests.clear()
            self.run_cli(
                'connection', 'add', 'api-key', '--name', 'billing', '--host', 'api.example.com',
                '--header', 'Authorization: Bearer', '--key-stdin', input=b'key\n',
            )
            self.assertEqual(json.loads(requests[0][2])['send_as'], 'bearer')
            requests.clear()
            self.run_cli(
                'connection', 'add', 'api-key', '--name', 'billing', '--host', 'api.example.com',
                '--username', 'acme', '--key-stdin', input=b'key\n',
            )
            self.assertEqual(json.loads(requests[0][2])['send_as'], {'basic': {'username': 'acme'}})
            requests.clear()
            self.run_cli(
                'connection', 'add', 'api-key', '--name', 'billing', '--host', 'api.example.com',
                '--header', 'x-api-key', '--key-stdin', input=b'key\n',
            )
            self.assertEqual(json.loads(requests[0][2])['send_as'], {'header': 'x-api-key'})
            requests.clear()
            refused = self.run_cli(
                'connection', 'add', 'api-key', '--name', 'billing', '--host', 'api.example.com',
                '--header', 'x-api-key: value', '--key-stdin', input=b'key\n', code=2,
            )
            self.assertIn(
                b'put what comes before the key into the key itself; --header takes only the header name',
                refused.stderr,
            )
            attach_help = self.run_cli('connection', 'attach', '--help').stdout.decode()
            self.assertIn(
                'Usage: si connection attach <SVM> <NAME>...\n'
                '       si connection attach --label KEY=VALUE <NAME>...',
                attach_help,
            )
            self.assertIn('Attach connections to an SVM, or to every SVM with a label', attach_help)
            self.assertIn('Every SVM with this label instead of one SVM; repeat it to narrow', attach_help)
            detach_help = self.run_cli('connection', 'detach', '--help').stdout.decode()
            self.assertIn(
                'Usage: si connection detach <SVM> <NAME>...\n'
                '       si connection detach --label KEY=VALUE <NAME>...',
                detach_help,
            )
            self.assertIn('Detach connections from an SVM, or from every SVM with a label', detach_help)
            api_key_help = self.run_cli('connection', 'add', 'api-key', '--help').stdout.decode()
            self.assertIn('--key-stdin', api_key_help)

        with self.subTest(step='profile create from an SVM sends from_svm and the workload flags'):
            requests.clear()
            created = self.run_cli(
                'profile', 'create', 'web-team', '--from', 'api', '--default',
                '--connect', 'github', '--env', 'DEBUG=1', '--label', 'role=web',
            )
            self.assertEqual(created.stdout.decode().strip(), 'created web-team from api')
            body = json.loads(next(body for method, path, body in requests if method == 'POST' and path == '/profiles'))
            self.assertEqual(body['name'], 'web-team')
            self.assertEqual(body['from_svm'], 'api')
            self.assertIs(body['default'], True)
            self.assertEqual(body['connections'], ['github'])
            self.assertEqual(body['env'], {'DEBUG': '1'})
            self.assertEqual(body['labels'], {'role': 'web'})

        with self.subTest(step='profile update replaces the given blocks'):
            requests.clear()
            updated = self.run_cli(
                'profile', 'update', 'web-team', '--connect', 'github', '--env', 'X=1',
                '--label', 'role=ci', '--toolsets', 'node',
            )
            self.assertEqual(updated.stdout.decode().strip(), 'web-team')
            body = json.loads(next(body for method, path, body in requests if method == 'PUT' and path == '/profiles/web-team'))
            self.assertEqual(body['connections'], ['github'])
            self.assertEqual(body['env'], {'X': '1'})
            self.assertEqual(body['labels'], {'role': 'ci'})
            self.assertEqual(body['toolsets'], ['node'])

        with self.subTest(step='profile apply prints what was added'):
            requests.clear()
            applied = self.run_cli('profile', 'apply', 'web-team', 'worker-1')
            self.assertEqual(applied.stdout.decode().strip(), 'worker-1: added connection github, env STRIPE_KEY; changed label role')
            self.assertEqual(
                json.loads(next(body for method, path, body in requests if method == 'POST' and path.endswith('/apply-profile'))),
                {'profile': 'web-team'},
            )

        with self.subTest(step='profile default sets and clears the project default'):
            requests.clear()
            set_default = self.run_cli('profile', 'default', 'agents')
            self.assertEqual(set_default.stdout.decode().strip(), 'agents')
            self.assertEqual(json.loads(requests[-1][2]), {'default_profile': 'prof_agents'})
            self.assertEqual(requests[-1][1], '/projects/proj_x')
            cleared = self.run_cli('profile', 'default', '--none')
            self.assertEqual(cleared.stdout, b'')
            self.assertEqual(json.loads(requests[-1][2]), {'default_profile': None})
            self.assertEqual(requests[-1][1], '/projects/default')

        with self.subTest(step='profile ls and show name the default profile'):
            listed = self.run_cli('profile', 'ls').stdout.decode().splitlines()
            self.assertEqual([line.split()[1:3] for line in listed[1:]], [['agents', 'yes'], ['web-team', 'node,']])
            self.assertIn('default:     yes', self.run_cli('profile', 'show', 'prof_agents').stdout.decode())
            state['project_refused'] = True
            self.assertNotIn('default:', self.run_cli('profile', 'show', 'prof_agents').stdout.decode())
            state['project_refused'] = False

        with self.subTest(step='the default profile is applied by the CLI and named on stderr'):
            requests.clear()
            created = self.run_cli('svm', 'create', '--size', '4g', '--connect', 'github')
            self.assertEqual(created.stdout.decode().strip(), 'quiet-otter')
            self.assertIn('from profile agents', created.stderr.decode())
            body = json.loads(next(body for method, path, body in requests if method == 'POST' and path == '/svms'))
            self.assertEqual(body['profile_id'], 'prof_agents')
            self.assertEqual(body['connections'], ['github'])

        with self.subTest(step='--profile and --no-profile exclude each other'):
            requests.clear()
            refused = self.run_cli('svm', 'create', '--profile', 'agents', '--no-profile', code=2)
            self.assertEqual(requests, [])
            self.assertIn(b'invalid_arguments', refused.stderr)

        with self.subTest(step='a key without the right to read the project still creates an SVM'):
            state['project_refused'] = True
            created = self.run_cli('svm', 'create', '--name', 'plain')
            state['project_refused'] = False
            self.assertNotIn(b'from profile', created.stderr)
            self.assertNotIn('profile_id', json.loads(requests[-1][2]))

        with self.subTest(step='--no-profile skips the project default'):
            requests.clear()
            created = self.run_cli('svm', 'create', '--name', 'plain', '--no-profile')
            self.assertEqual(created.stdout.decode().strip(), 'plain')
            self.assertNotIn(b'from profile', created.stderr)
            body = json.loads(next(body for method, path, body in requests if method == 'POST' and path == '/svms'))
            self.assertNotIn('profile_id', body)

        with self.subTest(step='old org spellings still work'):
            listed = self.run_cli('org', 'connection', 'ls')
            self.assertIn('github', listed.stdout.decode())
            profiled = self.run_cli('org', 'profile', 'ls')
            self.assertIn('web-team', profiled.stdout.decode())
