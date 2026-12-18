import json
import urllib

from .fixture import ID


class ServicesMixin:
    def test_service_grammar(self):
        def route(method, path, body):
            args = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get('arg', [])
            if args[:1] == ['ls']:
                return 200, {'X-Exit-Code': '0'}, json.dumps([])
            return 200, {'X-Exit-Code': '0'}, b''
        self.server.route = route
        self.run_cli('svm', 'default', ID)
        self.run_cli('svm', 'service', 'ls', ID)
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['ls', '--json']})
        self.run_cli('svm', 'service', ID, 'ls')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['ls', '--json']})
        self.run_cli('svm', 'service', 'add', ID, 'web', '--port', '3000', '--', 'npm', 'start')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query),
                         {'arg': ['add', 'web', '--port', '3000', '--', 'npm', 'start']})
        self.run_cli('svm', 'service', 'logs', 'web')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['logs', 'web']})
        self.run_cli('svm', 'service', ID, 'logs', 'web')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['logs', 'web']})
        before = len(self.server.requests)
        failed = self.run_cli('--json', 'svm', 'service', ID, 'ls', 'other', code=2)
        body = json.loads(failed.stderr)
        self.assertEqual(body['code'], 'invalid_arguments')
        self.assertEqual(body['fix'], 'Name the SVM once, after the verb.')
        self.assertEqual(body['next'], 'si --json svm service ls other')
        self.assertIn(ID, body['error'])
        self.assertIn('other', body['error'])
        self.assertEqual(len(self.server.requests), before)
        refused = self.run_cli('svm', 'service', ID, 'logs', 'other', 'web', code=2)
        self.assertIn(b'Name the SVM once, after the verb.', refused.stderr)
        self.assertIn(b'next: si svm service logs other web', refused.stderr)
        self.assertEqual(len(self.server.requests), before)

    def test_terminal_grammar(self):
        def route(method, path, body):
            args = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get('arg', [])
            if args[:1] == ['ls']:
                return 200, {'X-Exit-Code': '0'}, json.dumps([])
            if args[:1] == ['new']:
                return 200, {'X-Exit-Code': '0'}, json.dumps({'name': 'dev'})
            return 200, {'X-Exit-Code': '0'}, b''
        self.server.route = route
        self.run_cli('svm', 'default', ID)
        self.run_cli('svm', 'terminal', 'ls', ID)
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['ls', '--json', '--all']})
        self.run_cli('svm', 'terminal', ID, 'ls')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['ls', '--json', '--all']})
        self.run_cli('svm', 'terminal', 'new', ID, '--name', 'dev', '--', 'npm', 'run', 'dev')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query),
                         {'arg': ['new', '--name', 'dev', '--', 'npm', 'run', 'dev']})
        self.run_cli('svm', 'terminal', 'read', 'dev')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['read', 'dev']})
        self.run_cli('svm', 'terminal', 'read', ID, 'dev')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['read', 'dev']})
        self.run_cli('svm', 'terminal', ID, 'read', 'dev')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['read', 'dev']})
        before = len(self.server.requests)
        failed = self.run_cli('--json', 'svm', 'terminal', ID, 'ls', 'other', code=2)
        body = json.loads(failed.stderr)
        self.assertEqual(body['code'], 'invalid_arguments')
        self.assertEqual(body['fix'], 'Name the SVM once, after the verb.')
        self.assertEqual(body['next'], 'si --json svm terminal ls other')
        self.assertIn(ID, body['error'])
        self.assertIn('other', body['error'])
        self.assertEqual(len(self.server.requests), before)
        self.run_cli('svm', 'terminal', ID, 'read', 'other', 'dev', code=2)
        self.assertEqual(len(self.server.requests), before)

    def test_help_usage_shows_service_and_svm(self):
        help = self.run_cli('svm', '--help').stdout.decode()
        self.assertIn('service', help)
        self.assertNotIn(' svc ', help)
        for command, usage in [('svm service ls', '[SVM]'), ('svm service start', '[SVM]'), ('svm service add', '[SVM]'),
                               ('svm terminal ls', '[SVM]'), ('svm terminal read', '[SVM]')]:
            with self.subTest(command=command):
                lines = self.run_cli(*command.split(), '--help').stdout.decode().splitlines()
                line = next(line for line in lines if line.startswith('Usage:'))
                self.assertIn(f'si {command} [OPTIONS] {usage}', line)
        self.assertNotIn('\n  svc', self.run_cli('svm', 'service', '--help').stdout.decode())

    def test_service_json_rows_and_table(self):
        rows = [
            {'name': 'web', 'state': 'running', 'pid': 12, 'restarts': 0, 'port': 3000,
             'command': ['npm', 'start'], 'dir': None, 'env': {}, 'needs': []},
            {'name': 'db', 'state': 'stopped', 'pid': None, 'restarts': 0, 'port': None,
             'command': ['postgres'], 'dir': None, 'env': {}, 'needs': []},
        ]
        def route(method, path, body):
            args = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get('arg', [])
            if args[:2] == ['ls', '--json']:
                return 200, {'X-Exit-Code': '0'}, json.dumps(rows)
            if args[:1] == ['get']:
                if args[1] == 'missing':
                    return 200, {'X-Exit-Code': '3'}, b'no service missing; svc ls shows the services\n'
                return 200, {'X-Exit-Code': '0'}, json.dumps(rows[0])
            return 200, {'X-Exit-Code': '0'}, b''
        self.server.route = route
        listing = self.run_cli('svm', 'service', 'ls', ID)
        self.assertEqual(listing.stdout,
                         b'name  state    pid  restarts  port\n'
                         b'web   running  12   0         3000\n'
                         b'db    stopped  -    0         -\n')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query),
                         {'arg': ['ls', '--json']})
        self.assertEqual(json.loads(self.run_cli('svm', 'service', 'ls', ID, '--json', piped=True).stdout), rows)
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'service', 'ls', ID).stdout), rows)
        record = self.run_cli('svm', 'service', 'get', ID, 'web')
        self.assertEqual(record.stdout,
                         b'name  state    pid  restarts  port\n'
                         b'web   running  12   0         3000\n')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query),
                         {'arg': ['get', 'web', '--json']})
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'service', 'get', ID, 'web').stdout), rows[0])
        self.assertEqual(json.loads(self.run_cli('svm', 'service', 'get', ID, 'web', '--json', piped=True).stdout), rows[0])
        missing = self.run_cli('svm', 'service', 'get', ID, 'missing', code=3)
        self.assertEqual(missing.stdout, b'no service missing; svc ls shows the services\n')

    def test_service_mutations_and_rm_json(self):
        record = {'name': 'web', 'state': 'running', 'pid': 12, 'restarts': 0, 'port': 3000,
                  'command': ['npm', 'start'], 'dir': None, 'env': {}, 'needs': []}
        def route(method, path, body):
            args = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get('arg', [])
            if args[:1] == ['get']:
                return 200, {'X-Exit-Code': '0'}, json.dumps(record)
            if args[:1] == ['rm']:
                return 200, {'X-Exit-Code': '0'}, b'web removed\n'
            if args[:1] == ['add']:
                return 200, {'X-Exit-Code': '0'}, b'web\n'
            return 200, {'X-Exit-Code': '0'}, b'web running\n'
        self.server.route = route
        for verb, arguments, expected in [
            ('start', ['start', ID, 'web'], ['start', 'web']),
            ('stop', ['stop', ID, 'web'], ['stop', 'web']),
            ('restart', ['restart', ID, 'web'], ['restart', 'web']),
            ('add', ['add', ID, 'web', '--port', '3000', '--', 'npm', 'start'],
             ['add', 'web', '--port', '3000', '--', 'npm', 'start']),
        ]:
            with self.subTest(verb=verb):
                before = len(self.server.requests)
                output = self.run_cli('--json', 'svm', 'service', *arguments)
                self.assertEqual(json.loads(output.stdout), record)
                self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[before][1]).query),
                                 {'arg': expected})
                self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query),
                                 {'arg': ['get', 'web', '--json']})
        text = self.run_cli('svm', 'service', 'rm', ID, 'web')
        self.assertEqual(text.stdout, b'web removed\n')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['rm', 'web']})
        deleted = self.run_cli('--json', 'svm', 'service', 'rm', ID, 'web')
        self.assertEqual(json.loads(deleted.stdout), {'id': ID, 'name': 'web', 'deleted': True})
        self.assertEqual(json.loads(self.run_cli('svm', 'service', 'rm', ID, 'web', '--json', piped=True).stdout),
                         {'id': ID, 'name': 'web', 'deleted': True})

    def test_svm_stop_help_wake_note(self):
        help = self.run_cli('svm', 'stop', '--help').stdout.decode()
        self.assertIn("A request to the SVM's address or an open port wakes it again, so check a stopped SVM through si svm ls, not by curl.\n", help)
