import json
import urllib

from .fixture import (
    ERRORS_PAGE,
    ID,
    WSPROXY_PORT,
    error_body,
)


class ResourcesMixin:
    def test_storage_connections(self):
        connection = {'id': 'stc_0123456789', 'endpoint': 'https://s3.example.test', 'region': 'eu-west-1',
                      'bucket': 'example-bucket', 'prefix': 'machines', 'status': 'active', 'capabilities': None,
                      'access_key_id': 'AKIAEXAMPLE', 'verified_ms': 0, 'created_ms': 0}
        def route(method, path, body):
            if path == '/storage/connections' and method == 'POST':
                request = json.loads(body)
                self.assertEqual(request['secret_access_key'], 'secret-key')
                return 201, {}, connection
            if path == '/storage/connections':
                return 200, {}, [connection]
            if path == '/storage/connections/stc_0123456789/rotate':
                return 200, {}, connection
            if path == '/storage/connections/stc_0123456789' and method == 'DELETE':
                return 204, {}, b''
            return 404, {}, error_body('not_found')
        self.server.route = route
        connect = ['org', 'storage', 'connect', '--endpoint', 'https://s3.example.test', '--region', 'eu-west-1',
                   '--bucket', 'example-bucket', '--prefix', 'machines', '--access-key-id', 'AKIAEXAMPLE']
        # The secret key never comes from a flag: it needs --secret-key-stdin and standard input.
        self.run_cli(*connect, code=2)
        self.assertEqual(self.server.requests, [])
        self.run_cli(*connect, '--secret-key-stdin', input=b'', code=2)
        self.assertEqual(self.server.requests, [])
        self.assertEqual(self.run_cli(*connect, '--secret-key-stdin', input=b'secret-key\n').stdout, b'stc_0123456789\n')
        self.assertEqual((self.server.requests[-1][0], self.server.requests[-1][1]), ('POST', '/storage/connections'))
        self.assertEqual(json.loads(self.server.requests[-1][3]), {
            'endpoint': 'https://s3.example.test', 'region': 'eu-west-1', 'bucket': 'example-bucket',
            'prefix': 'machines', 'access_key_id': 'AKIAEXAMPLE', 'secret_access_key': 'secret-key'})
        self.assertEqual(json.loads(self.run_cli('--json', *connect, '--secret-key-stdin',
                                                 input=b'secret-key').stdout)['id'], 'stc_0123456789')
        listing = self.run_cli('org', 'storage', 'list').stdout.decode()
        for cell in ['id', 'endpoint', 'bucket', 'prefix', 'status', 'verified', 'stc_0123456789',
                     'https://s3.example.test', 'example-bucket', 'machines', 'active', '1970-01-01 00:00:00Z']:
            self.assertIn(cell, listing)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'storage', 'list').stdout), [connection])
        self.assertIn(b'rotated the key pair of connection stc_0123456789',
                      self.run_cli('org', 'storage', 'rotate', 'stc_0123456789', '--access-key-id', 'AKIA2',
                                   '--secret-key-stdin', input=b'next-key').stderr)
        self.assertEqual(json.loads(self.server.requests[-1][3]),
                         {'access_key_id': 'AKIA2', 'secret_access_key': 'next-key'})
        self.assertIn(b'deleted storage connection stc_0123456789',
                      self.run_cli('org', 'storage', 'delete', 'stc_0123456789').stderr)
        self.assertEqual((self.server.requests[-1][0], self.server.requests[-1][1]),
                         ('DELETE', '/storage/connections/stc_0123456789'))
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'storage', 'delete', 'stc_0123456789').stdout),
                         {'id': 'stc_0123456789', 'name': None, 'deleted': True})
        # A failed probe and a missing permission show the API's body and code.
        self.server.route = lambda *args: (422, {}, error_body('storage_check_failed', check='conditional_delete'))
        self.assertIn(b'error: The bucket did not pass its checks. (storage_check_failed)', self.run_cli(*connect, '--secret-key-stdin', input=b'key', code=1).stderr)
        self.server.route = lambda *args: (403, {}, error_body('forbidden_permission'))
        self.assertIn(b'error: The credential does not have this permission. (forbidden_permission)',
                      self.run_cli('org', 'storage', 'list', code=3).stderr)

    def test_pools(self):
        platform = {'id': 'platform', 'org': None, 'name': 'platform', 'region': None, 'storage': None,
                    'state': 'active', 'max_machines': 10, 'max_nodes': 5, 'nodes': 2, 'machines': 3, 'created_ms': 0}
        own = {'id': 'pool_0123456789', 'org': 'org-test', 'name': 'own', 'region': 'eu-west',
               'storage': 'stc_0123456789', 'state': 'active', 'max_machines': 4, 'max_nodes': 2,
               'nodes': 1, 'machines': 0, 'created_ms': 0}
        def route(method, path, body):
            if path == '/pools' and method == 'POST':
                return 201, {}, own
            if path == '/pools':
                return 200, {}, [platform, own]
            if path == '/pools/own' and method == 'DELETE':
                return 204, {}, b''
            if path == '/pools/platform' and method == 'DELETE':
                return 409, {}, error_body('pool_in_use')
            return 404, {}, error_body('not_found')
        self.server.route = route
        self.assertEqual(self.run_cli('org', 'pool', 'create', 'own', '--region', 'eu-west', '--storage', 'stc_0123456789',
                                      '--max-machines', '4', '--max-nodes', '2').stdout, b'own\n')
        self.assertEqual((self.server.requests[-1][0], self.server.requests[-1][1]), ('POST', '/pools'))
        self.assertEqual(json.loads(self.server.requests[-1][3]),
                         {'name': 'own', 'region': 'eu-west', 'storage': 'stc_0123456789',
                          'max_machines': 4, 'max_nodes': 2})
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'pool', 'create', 'own', '--region', 'eu-west',
                                                 '--storage', 'stc_0123456789').stdout)['id'], 'pool_0123456789')
        self.assertEqual(json.loads(self.server.requests[-1][3]),
                         {'name': 'own', 'region': 'eu-west', 'storage': 'stc_0123456789'})
        listing = self.run_cli('org', 'pool', 'list').stdout.decode()
        self.assertEqual(self.server.requests[-1][:2], ('GET', '/pools'))
        for cell in ['name', 'id', 'region', 'storage', 'state', 'nodes', 'machines', 'platform', 'own',
                     'eu-west', 'stc_0123456789', 'active']:
            self.assertIn(cell, listing)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'pool', 'list').stdout), [platform, own])
        self.assertIn(b'deleted pool own', self.run_cli('org', 'pool', 'delete', 'own').stderr)
        self.assertEqual((self.server.requests[-1][0], self.server.requests[-1][1]), ('DELETE', '/pools/own'))
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'pool', 'delete', 'own').stdout),
                         {'id': 'own', 'name': 'own', 'deleted': True})
        self.assertIn(b'error: This pool is in use. (pool_in_use)', self.run_cli('org', 'pool', 'delete', 'platform', code=1).stderr)
        self.server.route = lambda *args: (403, {}, error_body('forbidden_permission'))
        self.assertIn(b'error: The credential does not have this permission. (forbidden_permission)',
                      self.run_cli('org', 'pool', 'create', 'own', '--region', 'eu-west',
                                   '--storage', 'stc_0123456789', code=3).stderr)

    def test_nodes(self):
        node = {'name': 'own-a1b2c3', 'pool': 'pool_0123456789', 'status': 'active', 'version': '0.1.0',
                'host_class': None, 'region': 'eu-west', 'last_heartbeat_ms': 0, 'machines': 2,
                'revoked_ms': None, 'revoke_reason': None,
                'capacity': {'memory_total_mib': 60000, 'committed_mib': 2048}}
        answer = {'id': 'k3m9p2x0ab', 'token': 'sjt_k3m9p2x0ab_secret',  # gitleaks:allow - fake fixture id
                  'install_command': 'curl -fsSL https://slashinfra.com/install-node.sh | sudo sh -s -- --token sjt_k3m9p2x0ab_secret',
                  'expires_ms': 1767226500000}
        def route(method, path, body):
            if path == '/pools/own/tokens' and method == 'POST':
                return 201, {}, answer
            if path == '/nodes':
                return 200, {}, [node]
            if path == '/nodes/own-a1b2c3/drain':
                return 200, {}, {**node, 'status': 'draining'}
            if path == '/nodes/own-a1b2c3/revoke':
                return 200, {}, {**node, 'status': 'revoked', 'revoke_reason': 'retired'}
            return 404, {}, error_body('not_found')
        self.server.route = route
        # The install command carries the join token: it is printed once, on stdout.
        token = self.run_cli('org', 'node', 'token', 'own', '--ttl', '15m')
        self.assertEqual(token.stdout, answer['install_command'].encode() + b'\n')
        self.assertIn(b'the token is shown once', token.stderr)
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'ttl_s': 900})
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'node', 'token', 'own').stdout), answer)
        self.assertEqual(json.loads(self.server.requests[-1][3]), {})
        listing = self.run_cli('org', 'node', 'list').stdout.decode()
        for cell in ['name', 'pool', 'status', 'version', 'machines', 'heartbeat', 'own-a1b2c3',
                     'pool_0123456789', 'active', '0.1.0', '1970-01-01 00:00:00Z']:
            self.assertIn(cell, listing)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'node', 'list').stdout), [node])
        self.assertEqual(self.run_cli('org', 'node', 'drain', 'own-a1b2c3').stdout, b'own-a1b2c3 is draining\n')
        self.assertEqual(self.run_cli('org', 'node', 'revoke', 'own-a1b2c3', '--reason', 'retired').stdout,
                         b'own-a1b2c3 is revoked\n')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'reason': 'retired'})
        self.run_cli('org', 'node', 'revoke', 'own-a1b2c3', code=2)
        self.run_cli('org', 'node', 'revoke', 'own-a1b2c3', '--reason', 'stolen', code=2)
        self.server.route = lambda *args: (400, {}, error_body('invalid_reason'))
        self.assertIn(b'error: The reason is not valid. (invalid_reason)',
                      self.run_cli('org', 'node', 'revoke', 'own-a1b2c3', '--reason', 'retired', code=1).stderr)
        self.server.route = lambda *args: (403, {}, error_body('forbidden_permission'))
        self.assertIn(b'error: The credential does not have this permission. (forbidden_permission)',
                      self.run_cli('org', 'node', 'drain', 'own-a1b2c3', code=3).stderr)

    def test_databases(self):
        database = {'id': ID, 'name': 'app', 'project': 'proj_0123456789', 'branches': ['main'],
                    'connection': {'wss': 'wss://' + WSPROXY_PORT + '-' + ID + '.slashinfra.dev/v1?address=127.0.0.1:5432',
                                   'forward': 'si svm port forward ' + ID + ' 5432', 'user': 'user', 'password': 'first-password'},
                    'rpo': 'last checkpoint (<= 60 s or 512 MiB of writes); dev/preview only'}
        branch = {**database, 'id': '9876543210', 'name': 'dev', 'database': 'app', 'branches': ['main', 'dev'],
                  'connection': {**database['connection']}}
        def password_connection(name):
            password = 'new-password' if name == 'main' else 'dev-password'
            return {'connection': {**database['connection'], 'password': password}}
        def route(method, path, body):
            if path == '/databases' and method == 'POST':
                return 201, {}, database
            if path == '/databases':
                return 200, {}, [database]
            if path == '/databases/app/branches' and method == 'POST':
                return 201, {}, branch
            if path == '/databases/app/branches/main/password':
                return 200, {}, password_connection('main')
            if path == '/databases/app/branches/dev/password':
                return 200, {}, password_connection('dev')
            if path == '/databases/app/backups' and method == 'POST':
                return 201, {}, {'id': '01JCK3AAAAAAAAAAAAAAAAAAAA', 'name': 'app-backup', 'cron': '0 3 * * *',
                                 'timezone': 'UTC', 'action': {'type': 'snapshot', 'keep': 7}, 'concurrency': 'skip',
                                 'enabled': True, 'next_at': 1767225600000, 'created_ms': 0}
            if path == '/databases/app/backups':
                return 200, {}, [{'id': 'snap1', 'project': 'proj_0123456789', 'name': 'backup-1', 'state': 'ready',
                                  'kind': 'backup', 'error': None, 'source': ID, 'created_ms': 0, 'expires_ms': None,
                                  'logical_bytes': 2097152, 'stored_bytes': 1048576, 'used_by': []}]
            if path == '/databases/app/branches/dev' and method == 'DELETE':
                return 204, {}, b''
            if path.startswith('/svms?') and 'label.si.db=app' in path and 'label.si.branch=dev' in path:
                return 200, {}, {'svms': [{'id': '9876543210', 'name': 'db-app-dev',
                                           'labels': {'si.db': 'app', 'si.branch': 'dev'}}],
                                 'next_cursor': None}
            if path == '/databases/app' and method == 'DELETE':
                return 204, {}, b''
            if path == '/databases/app':
                return 200, {}, {**database, 'connection': {k: v for k, v in database['connection'].items() if k not in ('password', 'url')}}
            return 404, {}, error_body('not_found')
        self.server.route = route
        created = self.run_cli('org', 'db', 'create', 'app', '--size', '512', '--pool', 'platform', '--project', 'staging')
        self.assertEqual(self.server.requests[-1][:2], ('POST', '/databases'))
        self.assertEqual(json.loads(self.server.requests[-1][3]),
                         {'name': 'app', 'size': 512, 'pool': 'platform', 'project': 'staging'})
        self.run_cli('org', 'db', 'create', 'app', '--size', '1536')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'name': 'app', 'size': 1536})
        for size in ['0', '511', '1000', '16385', '512.5']:
            self.run_cli('org', 'db', 'create', 'app', '--size', size, code=2)
        created_text = created.stdout.decode()
        for line in ['id:', 'name:        app', 'branches:    main', 'user:        user',
                     'password:    first-password', 'wss:', 'forward:', 'rpo:']:
            self.assertIn(line, created_text)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'db', 'create', 'app').stdout), database)
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'name': 'app'})
        listing = self.run_cli('org', 'db', 'ls').stdout.decode()
        for cell in ['name', 'id', 'branches', 'user', 'app', 'main']:
            self.assertIn(cell, listing)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'db', 'ls').stdout), [database])
        shown = self.run_cli('org', 'db', 'get', 'app').stdout.decode()
        self.assertIn('wss:', shown)
        self.assertNotIn('first-password', shown)
        self.assertNotIn('password:', shown)
        self.assertNotIn('url:', shown)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'db', 'get', 'app').stdout)['id'], ID)
        dev = self.run_cli('org', 'db', 'branch', 'app', 'dev', '--from', 'main')
        for line in ['name:        dev', 'database:    app', 'password:    first-password']:
            self.assertIn(line, dev.stdout.decode())
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'name': 'dev', 'from': 'main'})
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'db', 'branch', 'app', 'dev').stdout)['name'], 'dev')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'name': 'dev'})
        backups = self.run_cli('org', 'db', 'backup', 'app').stdout.decode()
        for cell in ['id', 'name', 'state', 'stored', 'created', 'snap1', 'backup-1', 'ready', '1.0 MiB']:
            self.assertIn(cell, backups)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'db', 'backup', 'app').stdout)[0]['id'], 'snap1')
        self.assertEqual(self.run_cli('org', 'db', 'backup', 'app', '--cron', '0 3 * * *', '--keep', '7').stdout, b'app-backup\n')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'cron': '0 3 * * *', 'keep': 7})
        self.run_cli('org', 'db', 'backup', 'app', '--cron', '0 3 * * *', code=2)
        self.run_cli('org', 'db', 'backup', 'app', '--keep', '7', code=2)
        self.assertEqual(self.run_cli('org', 'db', 'password', 'app').stdout, b'new-password\n')
        self.assertEqual(urllib.parse.urlsplit(self.server.requests[-1][1]).path, '/databases/app/branches/main/password')
        self.assertEqual(self.run_cli('org', 'db', 'password', 'app', 'dev').stdout, b'dev-password\n')
        self.assertEqual(urllib.parse.urlsplit(self.server.requests[-1][1]).path, '/databases/app/branches/dev/password')
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'db', 'password', 'app').stdout), password_connection('main'))
        self.assertIn(b'deleted database app', self.run_cli('org', 'db', 'rm', 'app').stderr)
        self.assertEqual((self.server.requests[-1][0], urllib.parse.urlsplit(self.server.requests[-1][1]).path),
                         ('DELETE', '/databases/app'))
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'db', 'rm', 'app').stdout),
                         {'id': 'app', 'name': 'app', 'deleted': True})
        refused = self.run_cli('org', 'db', 'rm', 'app', '--branch', 'dev', code=2)
        self.assertIn(b'confirmation_required', refused.stderr)
        self.assertIn(b'Deleting needs --yes without a terminal.', refused.stderr)
        self.assertIn(b'next: si org db rm app --branch dev --yes', refused.stderr)
        self.assertIn(b'deleted branch dev',
                      self.run_cli('org', 'db', 'rm', 'app', '--branch', 'dev', '--yes').stderr)
        self.assertEqual((self.server.requests[-1][0], urllib.parse.urlsplit(self.server.requests[-1][1]).path),
                         ('DELETE', '/databases/app/branches/dev'))
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'db', 'rm', 'app', '--branch', 'dev',
                                                 '--yes').stdout),
                         {'id': '9876543210', 'name': 'dev', 'deleted': True})
        self.assertIn(b'error: Nothing exists at this address. (not_found)',
                      self.run_cli('org', 'db', 'get', 'missing', code=4).stderr)
        self.server.route = lambda *args: (404, {}, error_body('project_not_found'))
        self.assertEqual(self.run_cli('--project', 'missing', 'org', 'db', 'ls', code=4).stderr,
                         b'error: This project does not exist. (project_not_found)\n'
                         b'  fix: The project "missing" is not in your organization.\n'
                         b'  next: si org project ls\n'
                         b'  docs: ' + (ERRORS_PAGE + 'project_not_found').encode() + b'\n')
        self.server.route = lambda *args: (403, {}, error_body('forbidden_permission'))
        self.assertIn(b'error: The credential does not have this permission. (forbidden_permission)',
                      self.run_cli('org', 'db', 'create', 'app', code=3).stderr)

    def test_audit(self):
        import time
        now = int(time.time() * 1000)
        recent = {'id': 'audit1', 'actor': 'user:alice', 'action': 'project.create', 'target': 'project:proj_1',
                  'ip': '203.0.113.9', 'at_ms': now - 60000, 'details': {'name': 'staging'}}
        older = {'id': 'audit2', 'actor': 'key:abc', 'action': 'pool.update', 'target': 'pool:own',
                 'ip': None, 'at_ms': now - 7200000, 'details': {}}
        def route(method, path, body):
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)
            if query.get('cursor') == ['cursor-2']:
                return 200, {}, {'entries': [older], 'next_cursor': None}
            return 200, {}, {'entries': [recent], 'next_cursor': 'cursor-2'}
        self.server.route = route
        def queries():
            return [urllib.parse.parse_qs(urllib.parse.urlsplit(request[1]).query) for request in self.server.requests]
        self.server.requests.clear()
        listing = self.run_cli('org', 'audit', '--action', 'project.create').stdout.decode()
        self.assertEqual(queries(), [{'action': ['project.create']},
                                     {'action': ['project.create'], 'cursor': ['cursor-2']}])
        for cell in ['at', 'actor', 'action', 'target', 'ip', 'user:alice', 'project.create',
                     'project:proj_1', '203.0.113.9']:
            self.assertIn(cell, listing)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'audit').stdout), [recent, older])
        self.assertEqual(queries()[-2:], [{}, {'cursor': ['cursor-2']}])
        self.server.requests.clear()
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'audit', '--actor', 'user:alice').stdout), [recent, older])
        self.assertEqual(queries(), [{'actor': ['user:alice']},
                                     {'actor': ['user:alice'], 'cursor': ['cursor-2']}])
        # --from and --to are the epochs the server filters on, also on the next page.
        self.server.requests.clear()
        started = int(time.time() * 1000)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'audit', '--from', '7d', '--to', '1h').stdout), [recent, older])
        finished = int(time.time() * 1000)
        for query in queries():
            self.assertIn(int(query['from'][0]), range(started - 604800000, finished - 604800000 + 1))
            self.assertIn(int(query['to'][0]), range(started - 3600000, finished - 3600000 + 1))
            self.assertLessEqual(abs((int(query['to'][0]) - int(query['from'][0])) - (604800000 - 3600000)), 1000)
        self.assertEqual([{key: value for key, value in query.items() if key not in ('from', 'to')} for query in queries()],
                         [{}, {'cursor': ['cursor-2']}])
        # The four filters are ANDed into the same request.
        self.server.requests.clear()
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'audit', '--action', 'project.create',
                                                 '--actor', 'user:alice', '--from', '1h', '--to', '1m').stdout),
                         [recent, older])
        first = queries()[0]
        self.assertEqual({'action': first['action'], 'actor': first['actor']},
                         {'action': ['project.create'], 'actor': ['user:alice']})
        self.assertLessEqual(abs((int(first['to'][0]) - int(first['from'][0])) - (3600000 - 60000)), 1000)
        # A bad duration is a usage error before any request, and the error names its flag.
        self.server.requests.clear()
        for flag, duration in [('--from', '1w'), ('--from', '0'), ('--from', 'soon'),
                               ('--to', '1w'), ('--to', '0'), ('--to', 'soon')]:
            with self.subTest(flag=flag, duration=duration):
                failed = self.run_cli('org', 'audit', flag, duration, code=2)
                self.assertIn(flag.encode(), failed.stderr)
                self.assertEqual(self.server.requests, [])
        self.server.route = lambda *args: (200, {}, {'entries': [], 'next_cursor': None})
        self.assertEqual(self.run_cli('org', 'audit').stderr, b'no audit rows\n')
        self.server.route = lambda *args: (403, {}, error_body('forbidden_permission'))
        self.assertIn(b'error: The credential does not have this permission. (forbidden_permission)',
                      self.run_cli('org', 'audit', code=3).stderr)
