import json

from .fixture import ID, error_body, svm_detail


class ConnectionsMixin:
    def check_connections_and_profiles(self):
        requests = []
        state = {'list_polls': 0}

        def connection_rows():
            return [
                {'id': 'conn_a', 'name': 'github', 'provider': 'github', 'account': 'acme', 'status': 'active', 'created_ms': 0},
                {'id': 'conn_b', 'name': 'tailscale', 'provider': 'tailscale', 'account': 'acme.ts.net', 'status': 'active', 'created_ms': 0},
                {'id': 'conn_c', 'name': 'slack', 'provider': 'slack', 'account': 'acme.slack.com', 'status': 'reconnect', 'created_ms': 0},
            ]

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
                if provider == 'token':
                    return 201, {}, {
                        'id': 'conn_s', 'project': 'proj_x', 'name': data['name'],
                        'provider': 'token', 'account': data.get('service', data['name']), 'status': 'active', 'created_ms': 0,
                    }
                if provider == 'mcp':
                    return 201, {}, {
                        'id': 'conn_m', 'project': 'proj_x', 'name': data.get('name', 'mcp'),
                        'provider': 'mcp', 'account': 'example.com', 'status': 'active', 'created_ms': 0,
                    }
                if provider == 'oauth_app':
                    return 200, {}, {'id': 'conn_o', 'authorize_url': 'https://example.com/oauth/authorize?state=o'}
                if provider == 'linear':
                    return 400, {}, error_body('provider_unavailable')
                if provider == 'slack':
                    return 200, {}, {'id': 'conn_a', 'authorize_url': 'https://slack.com/oauth/v2/authorize?state=s'}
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
            if method == 'GET' and base == '/connections/docs':
                return 200, {}, {
                    'id': 'conn_m', 'project': 'proj_x', 'name': 'docs', 'provider': 'mcp', 'account': 'mcp.example.com',
                    'url': 'https://mcp.example.com/mcp', 'status': 'active', 'created_ms': 0, 'used_by': {'count': 0, 'first': []},
                }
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
            self.assertEqual(json.loads(requests[0][2]), {'provider': 'github'})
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
            body = json.loads(requests[0][2])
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
            requests.clear()
            self.assertIn('url:         https://mcp.example.com/mcp', self.run_cli('connection', 'show', 'docs').stdout.decode())
            requests.clear()
            self.run_cli('connection', 'show', 'github')
            renamed = self.run_cli('connection', 'rename', 'github', 'work-github')
            self.assertEqual(renamed.stdout.decode().strip(), 'renamed to work-github')
            self.assertEqual(json.loads(requests[1][2]), {'name': 'work-github'})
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
