import json
import urllib

from .fixture import ID, error_body


class ServicesMixin:
    def test_service_grammar(self):
        self.server.route = lambda *args: (200, {'X-Exit-Code': '0'}, b'')
        self.run_cli('use', ID)
        self.run_cli('svm', 'service', 'ls', ID)
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['ls']})
        self.run_cli('svm', 'service', ID, 'ls')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['ls']})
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
        self.assertEqual(body['next'], 'si svm service <verb> <SVM> ...')
        self.assertIn(ID, body['error'])
        self.assertIn('other', body['error'])
        self.assertEqual(len(self.server.requests), before)
        refused = self.run_cli('svm', 'service', ID, 'logs', 'other', 'web', code=2)
        self.assertIn(b'Name the SVM once, after the verb.', refused.stderr)
        self.assertIn(b'si svm service <verb> <SVM> ...', refused.stderr)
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
        self.run_cli('use', ID)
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
        self.assertEqual(body['next'], 'si svm terminal <verb> <SVM> ...')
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
