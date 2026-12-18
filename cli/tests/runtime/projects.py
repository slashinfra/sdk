import json
import pathlib
import urllib

from .fixture import (
    ERRORS_PAGE,
    ID,
    error_body,
)


class ProjectsMixin:
    def test_svm_list_wait_and_project(self):
        row = {'id': ID, 'name': 'web', 'compute_mode': 'shared', 'memory_mib': 2048, 'cpu_millis': 1000,
               'state': 'running', 'created_ms': 0}
        other = {**row, 'id': '9876543210', 'name': 'api'}
        pages = [{'svms': [row], 'next_cursor': 'cursor-2'}, {'svms': [other], 'next_cursor': None}]
        def route(method, path, body):
            if path.startswith('/svms?'):
                query = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)
                return 200, {}, pages[1] if query.get('cursor') == ['cursor-2'] else pages[0]
            if path.startswith('/svms/web/wait'):
                return 200, {}, {**row, 'generation': 3}
            return 200, {}, {**row, 'generation': 3}
        self.server.route = route
        # A list follows next_cursor to its end; --json prints the rows of every page.
        listing = json.loads(self.run_cli('svm', 'ls', '--json').stdout)
        self.assertEqual([item['id'] for item in listing], [ID, '9876543210'])
        first, second = [request for request in self.server.requests if request[1].startswith('/svms?')]
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(first[1]).query), {})
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(second[1]).query), {'cursor': ['cursor-2']})
        # si svm ls is the same list.
        self.server.requests.clear()
        self.assertEqual([item['id'] for item in json.loads(self.run_cli('svm', 'ls', '--json').stdout)], [ID, '9876543210'])
        # Labels are ANDed as label.<key>=<value> pairs; --project and SI_PROJECT are the project query.
        self.assertIn(b'web', self.run_cli('svm', 'ls', '--label', 'app=web', '--label', 'tier=api').stdout)
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query),
                         {'label.app': ['web'], 'label.tier': ['api'], 'cursor': ['cursor-2']})
        self.run_cli('svm', 'ls', '--project', 'staging')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)['project'], ['staging'])
        self.environment['SI_PROJECT'] = 'from-env'
        self.addCleanup(self.environment.pop, 'SI_PROJECT', None)
        self.run_cli('svm', 'ls')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)['project'], ['from-env'])
        self.assertIn(b'--label takes KEY=VALUE', self.run_cli('svm', 'ls', '--label', 'broken', code=2).stderr)
        # A name resolves in the projection: wait names the state, generation, timeout and project.
        self.server.requests.clear()
        self.assertEqual(self.run_cli('svm', 'wait', 'web', '--state', 'running', '--generation', '3',
                                      '--timeout', '5', '--project', 'staging').stdout, b'running\n')
        method, path, _, _ = self.server.requests[-1]
        self.assertEqual((method, urllib.parse.urlsplit(path).path), ('GET', '/svms/web/wait'))
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(path).query),
                         {'state': ['running'], 'generation': ['3'], 'timeout_s': ['5'], 'project': ['staging']})
        self.assertEqual(json.loads(self.run_cli('svm', 'wait', 'web', '--state', 'running', '--generation', '3',
                                                 '--json').stdout)['generation'], 3)
        self.server.route = lambda *args: (409, {}, error_body('generation_moved'))
        self.assertIn(b'error: The SVM changed during the wait. (generation_moved)', self.run_cli('svm', 'wait', 'web', '--state', 'running',
                                                        '--generation', '2', code=1).stderr)
        self.server.route = lambda *args: (408, {}, error_body('wait_timeout'))
        self.assertIn(b'error: The state did not change in time. (wait_timeout)', self.run_cli('svm', 'wait', 'web', '--state', 'stopped',
                                                    '--generation', '3', code=124).stderr)
        self.run_cli('svm', 'wait', 'web', '--state', 'asleep', '--generation', '3', code=2)
        self.run_cli('svm', 'wait', 'web', '--state', 'running', '--generation', '0', code=2)
        self.run_cli('svm', 'wait', 'web', '--state', 'running', '--generation', '3', '--timeout', '61', code=2)

    def test_project_flag_scopes_every_project_command(self):
        def route(method, path, body):
            resource = urllib.parse.urlsplit(path).path
            if resource == '/svms':
                return 200, {}, {'svms': [], 'next_cursor': None}
            if resource in ['/profiles', '/secrets', '/snapshots', '/databases', '/svms/' + ID + '/schedules', '/svms/' + ID + '/ports']:
                return 200, {}, []
            if resource == '/svms/' + ID + '/inbox':
                return 200, {}, {'enabled': False, 'address': 'box@slashinfra.dev', 'webhook_url': None}
            if resource == '/svms/' + ID:
                return 200, {}, {'sleep': {'mode': 'auto'}}
            if resource == '/svms/' + ID + '/sleep':
                return 200, {}, {'mode': 'auto'}
            return 201, {}, {}
        self.server.route = route
        # Every read of a project-scoped route carries the project as its query.
        for command in [['svm', 'ls'], ['org', 'profile', 'ls'], ['org', 'secret', 'ls'], ['svm', 'snapshot', 'ls'],
                        ['svm', 'schedule', 'ls', ID], ['svm', 'port', 'ls', ID], ['svm', 'inbox', ID],
                        ['svm', 'sleep', ID], ['org', 'db', 'ls']]:
            with self.subTest(command=command):
                self.run_cli(*command, '--project', 'staging')
                self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query),
                                 {'project': ['staging']})
        # A create carries the project in its body, where the route reads it.
        for command, input in [(['svm', 'create', '--project', 'staging'], b''),
                               (['org', 'profile', 'create', 'dev', '--project', 'staging'], b''),
                               (['org', 'secret', 'create', 'token', '--project', 'staging'], b'value'),
                               (['org', 'db', 'create', 'app', '--project', 'staging'], b'')]:
            with self.subTest(command=command):
                self.run_cli(*command, input=input)
                self.assertEqual(json.loads(self.server.requests[-1][3])['project'], 'staging')

    def test_projects(self):
        projects = [{'id': 'proj_0123456789', 'name': 'default', 'created_ms': 0},
                    {'id': 'proj_9876543210', 'name': 'staging', 'created_ms': 0}]
        def route(method, path, body):
            if path == '/projects' and method == 'POST':
                return 201, {}, {'id': 'proj_9876543210', 'name': json.loads(body)['name'], 'created_ms': 0}
            if path == '/projects':
                return 200, {}, projects
            if path == '/projects/staging' and method == 'GET':
                return 200, {}, projects[1]
            if path == '/projects/staging' and method == 'PATCH':
                return 200, {}, {**projects[1], 'name': json.loads(body)['name']}
            if path == '/projects/staging' and method == 'DELETE':
                return 204, {}, b''
            if path == '/projects/default' and method == 'DELETE':
                return 409, {}, error_body('default_project')
            return 404, {}, error_body('project_not_found')
        self.server.route = route
        self.assertEqual(self.run_cli('org', 'project', 'create', 'staging').stdout, b'staging\n')
        self.assertEqual((self.server.requests[-1][0], self.server.requests[-1][1]), ('POST', '/projects'))
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'name': 'staging'})
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'project', 'create', 'staging').stdout)['id'], 'proj_9876543210')
        listing = self.run_cli('org', 'project', 'ls').stdout.decode()
        self.assertEqual(self.server.requests[-1][:2], ('GET', '/projects'))
        for cell in ['id', 'name', 'created', 'proj_0123456789', 'default', 'staging', '1970-01-01 00:00:00Z']:
            self.assertIn(cell, listing)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'project', 'ls').stdout), projects)
        shown = self.run_cli('org', 'project', 'get', 'staging').stdout.decode()
        self.assertEqual(self.server.requests[-1][:2], ('GET', '/projects/staging'))
        for cell in ['id', 'name', 'created', 'proj_9876543210', 'staging', '1970-01-01 00:00:00Z']:
            self.assertIn(cell, shown)
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'project', 'get', 'staging').stdout),
                         projects[1])
        self.assertEqual(self.run_cli('org', 'project', 'rename', 'staging', 'prod').stdout, b'prod\n')
        method, path, _, body = self.server.requests[-1]
        self.assertEqual((method, path, json.loads(body)), ('PATCH', '/projects/staging', {'name': 'prod'}))
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'project', 'rename', 'staging', 'prod').stdout)
                         ['name'], 'prod')
        self.assertIn(b'deleted project staging', self.run_cli('org', 'project', 'rm', 'staging').stderr)
        self.assertEqual((self.server.requests[-1][0], self.server.requests[-1][1]), ('DELETE', '/projects/staging'))
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'project', 'rm', 'staging').stdout),
                         {'id': 'staging', 'name': 'staging', 'deleted': True})
        self.assertIn(b'error: The default project cannot be changed. (default_project)', self.run_cli('org', 'project', 'rm', 'default', code=1).stderr)
        # A missing permission is the API's 403 with its code, not a login failure.
        self.server.route = lambda *args: (403, {}, error_body('forbidden_permission'))
        self.assertIn(b'error: The credential does not have this permission. (forbidden_permission)',
                      self.run_cli('org', 'project', 'create', 'blocked', code=3).stderr)
        # An unknown project is the API's 404 with its code.
        self.server.route = lambda *args: (404, {}, error_body('project_not_found'))
        error = self.run_cli('--project', 'missing', 'svm', 'ls', code=4).stderr
        self.assertEqual(error,
                         b'error: This project does not exist. (project_not_found)\n'
                         b'  fix: The project "missing" is not in your organization.\n'
                         b'  next: si org project ls\n'
                         b'  docs: ' + (ERRORS_PAGE + 'project_not_found').encode() + b'\n')
        usage = {'project': 'proj_9876543210', 'from_ms': 1796083200000, 'to_ms': 1798675200000,
                 'totals': {'running_ms': 1800000, 'shared_cpu_milli_s': 450000,
                            'dedicated_cpu_milli_s': 3600000, 'shared_memory_mib_s': 1843200,
                            'dedicated_memory_mib_s': 7372800, 'disk_mib_ms': 9216000000,
                            'ingress_bytes': 1048576, 'storage_byte_s': 3686400000000},
                 'plan': {}, 'svms': []}
        self.server.route = lambda *args: (200, {}, usage)
        printed = self.run_cli('org', 'usage', '--from', '2026-12-01', '--to', '2026-12-31T00:00:00Z',
                              '--project', 'staging').stdout.decode()
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)
        self.assertEqual(query, {'from': ['1796083200000'], 'to': ['1798675200000'], 'project': ['staging']})
        self.assertEqual(printed, (
            'period                  2026-12-01T00:00:00Z to 2026-12-31T00:00:00Z\n'
            'running_ms              1800000\n'
            'shared_cpu_milli_s      450000\n'
            'dedicated_cpu_milli_s   3600000\n'
            'shared_memory_mib_s     1843200\n'
            'dedicated_memory_mib_s  7372800\n'
            'disk_mib_ms             9216000000\n'
            'ingress_bytes           1048576\n'
            'storage_byte_s          3686400000000\n'))
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'usage').stdout), usage)
        self.server.requests.clear()
        self.run_cli('org', 'usage', '--from', 'not-a-time', code=2)
        self.assertEqual(self.server.requests, [])

    def test_project_rules(self):
        rules = [{'from': {'role': 'orchestrator'}, 'to': {'role': 'worker'}, 'role': 'member'}]
        def route(method, path, body):
            if path == '/projects/staging/access-rules' and method == 'PUT':
                return 200, {}, json.loads(body)
            if path == '/projects/staging/access-rules':
                return 200, {}, {'rules': rules}
            return 404, {}, error_body('project_not_found')
        self.server.route = route
        printed = self.run_cli('org', 'project', 'rules', 'staging').stdout.decode()
        self.assertEqual(json.loads(printed), {'rules': rules})
        # Both surfaces print the answer as pretty JSON.
        self.assertEqual(printed, json.dumps(json.loads(printed), indent=2) + '\n')
        self.assertEqual(self.server.requests[-1][:2], ('GET', '/projects/staging/access-rules'))
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'project', 'rules', 'staging').stdout), {'rules': rules})
        updated = [{'from': {}, 'to': {}, 'role': 'viewer'}]
        file = pathlib.Path(self.home.name) / 'rules.json'
        file.write_text(json.dumps({'rules': updated}))
        printed = self.run_cli('org', 'project', 'rules', 'staging', '--set', str(file)).stdout.decode()
        self.assertEqual(json.loads(printed), {'rules': updated})
        method, path, _, body = self.server.requests[-1]
        self.assertEqual((method, path, json.loads(body)), ('PUT', '/projects/staging/access-rules', {'rules': updated}))
        # - reads the same object from standard input.
        self.run_cli('org', 'project', 'rules', 'staging', '--set', '-', input=json.dumps({'rules': rules}).encode())
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'rules': rules})
        # Invalid JSON is a local error that names the file; nothing is sent.
        self.server.requests.clear()
        file.write_text('not json')
        failed = self.run_cli('org', 'project', 'rules', 'staging', '--set', str(file), code=1)
        self.assertIn(str(file).encode() + b' is not JSON: ', failed.stderr)
        self.assertEqual(self.server.requests, [])
