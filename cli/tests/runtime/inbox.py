import json
import pathlib

from .fixture import (
    ID,
    error_body,
)


class InboxMixin:
    def test_inbox(self):
        self.server.route = lambda *args: (200, {}, {'enabled': False, 'address': ID + '@slashinfra.dev', 'allowed_senders': None, 'webhook_url': None})
        self.assertEqual(self.run_cli('svm', 'inbox', ID).stdout, ('address:  %s@slashinfra.dev\nenabled:  no\nsenders:  any\nwebhook:  -\n' % ID).encode())
        self.assertEqual(self.server.requests[-1][1], '/svms/' + ID + '/inbox')
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'inbox', ID).stdout)['enabled'], False)
        self.server.route = lambda *args: (200, {}, {'svms': [], 'next_cursor': None})
        self.assertIn(b'no SVM yet; run si svm create', self.run_cli('svm', 'inbox', code=2).stderr)
        self.server.route = lambda *args: (200, {}, {'enabled': True, 'address': ID + '@slashinfra.dev', 'allowed_senders': ['ada@example.com', 'bob@example.com'], 'webhook_url': None})
        self.assertIn(b'senders:  ada@example.com, bob@example.com', self.run_cli('svm', 'inbox', ID).stdout)
        self.server.route = lambda *args: (200, {}, {'enabled': True, 'address': ID + '@slashinfra.dev', 'allowed_senders': [], 'webhook_url': None})
        self.assertIn(b'senders:  none', self.run_cli('svm', 'inbox', ID).stdout)
        self.server.route = lambda *args: (200, {}, {'enabled': True, 'address': ID + '@slashinfra.dev', 'webhook_url': None})
        self.assertIn(b'inbox enabled', self.run_cli('svm', 'inbox', 'enable', ID).stdout)
        method, path, _, body = self.server.requests[-1]
        self.assertEqual((method, path, json.loads(body)), ('PUT', '/svms/' + ID + '/inbox', {'enabled': True}))
        self.assertIn(b'inbox disabled', self.run_cli('svm', 'inbox', 'disable', ID).stdout)
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'enabled': False})
        self.server.route = lambda *args: (403, {}, error_body('inbox_not_allowed'))
        self.assertIn(b'error: Your plan does not include inboxes. (inbox_not_allowed)', self.run_cli('svm', 'inbox', 'enable', ID, code=3).stderr)
        def senders_route(method, path, body):
            if method == 'GET':
                return 200, {}, {'enabled': True, 'address': ID + '@slashinfra.dev', 'allowed_senders': None, 'webhook_url': None}
            return 200, {}, {'enabled': True, 'address': ID + '@slashinfra.dev', 'allowed_senders': json.loads(body)['allowed_senders'], 'webhook_url': None}
        self.server.route = senders_route
        self.assertIn(b'senders:  ada@example.com, bob@example.com', self.run_cli('svm', 'inbox', 'senders', ID, '--allow', 'ada@example.com', '--allow', 'bob@example.com').stdout)
        method, path, _, body = self.server.requests[-1]
        self.assertEqual((method, path, json.loads(body)), ('PUT', '/svms/' + ID + '/inbox', {'enabled': True, 'allowed_senders': ['ada@example.com', 'bob@example.com']}))
        self.assertIn(b'senders:  none', self.run_cli('svm', 'inbox', 'senders', ID, '--none').stdout)
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'enabled': True, 'allowed_senders': []})
        self.assertIn(b'senders:  any', self.run_cli('svm', 'inbox', 'senders', ID).stdout)
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'enabled': True, 'allowed_senders': None})
        self.run_cli('svm', 'inbox', 'senders', ID, '--none', '--allow', 'ada@example.com', code=2)
        self.server.route = lambda *args: (400, {}, error_body('invalid_sender'))
        self.assertIn(b'error: A sender address is not valid. (invalid_sender)', self.run_cli('svm', 'inbox', 'senders', ID, '--allow', 'not-an-address', code=1).stderr)
        self.server.route = lambda *args: (200, {}, {'enabled': False, 'address': ID + '@slashinfra.dev', 'allowed_senders': None, 'webhook_url': 'https://example.com/hook', 'webhook_secret': 'whsec_1'})
        output = self.run_cli('svm', 'inbox', 'webhook', ID, 'https://example.com/hook').stdout
        self.assertIn(b'https://example.com/hook', output)
        self.assertIn(b'whsec_1', output)
        put = [request for request in self.server.requests if request[0] == 'PUT'][-1]
        self.assertEqual(json.loads(put[3]), {'enabled': False, 'webhook_url': 'https://example.com/hook'})
        self.run_cli('svm', 'inbox', 'webhook', ID, '--remove')
        put = [request for request in self.server.requests if request[0] == 'PUT'][-1]
        self.assertEqual(json.loads(put[3]), {'enabled': False, 'webhook_url': None})
        self.assertIn(b'webhook removed', self.run_cli('svm', 'inbox', 'webhook', ID, '--remove').stdout)
        self.run_cli('svm', 'inbox', 'webhook', ID, code=2)
        self.run_cli('svm', 'inbox', 'webhook', ID, 'https://example.com', '--remove', code=2)

    def test_inbox_wake(self):
        def route(method, path, body):
            if method == 'GET':
                return 200, {}, {'enabled': True, 'address': ID + '@slashinfra.dev', 'allowed_senders': None, 'webhook_url': None, 'wake': False}
            request = json.loads(body)
            return 200, {}, {'enabled': request['enabled'], 'address': ID + '@slashinfra.dev', 'wake': request['wake']}
        self.server.route = route
        self.assertEqual(self.run_cli('svm', 'inbox', 'wake', ID, 'on').stdout, b'wake on\n')
        method, path, _, body = self.server.requests[-1]
        self.assertEqual((method, path, json.loads(body)), ('PUT', '/svms/' + ID + '/inbox', {'enabled': True, 'wake': True}))
        # The PUT keeps the enabled value that the command read first.
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'inbox', 'wake', ID, 'off').stdout),
                         {'enabled': True, 'address': ID + '@slashinfra.dev', 'wake': False})
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'enabled': True, 'wake': False})
        self.assertEqual(self.run_cli('svm', 'inbox', 'wake', ID, 'off').stdout, b'wake off\n')
        # The default SVM applies when the command names none.
        self.run_cli('svm', 'default', ID)
        self.server.requests.clear()
        self.assertEqual(self.run_cli('svm', 'inbox', 'wake', 'on').stdout, b'wake on\n')
        self.assertEqual(self.server.requests[-1][1], '/svms/' + ID + '/inbox')
        self.server.requests.clear()
        self.run_cli('svm', 'inbox', 'wake', ID, 'maybe', code=2)
        self.assertEqual(self.server.requests, [])

    def test_inbox_telegram(self):
        self.run_cli('svm', 'default', ID)
        token = '123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11'
        connected = {'connected': True, 'bot_username': 'build_1_bot', 'allowed_users': ['123456789'],
                     'pair_code': 'k3m9q2x7', 'pair_expires_ms': 1767229200000}
        def route(method, path, body):
            if method == 'PUT' and path.endswith('/telegram'):
                return 200, {}, {'bot_username': 'build_1_bot', 'pair_code': 'k3m9q2x7'}
            if method == 'DELETE':
                return 204, {}, b''
            if path.endswith('/pair'):
                return 200, {}, {'pair_code': 'newcode1', 'expires_ms': 1767229200000}
            if path.endswith('/users'):
                return 200, {}, connected
            return 404, {}, error_body('not_found')
        self.server.route = route
        file = pathlib.Path(self.home.name) / 'bot-token'
        file.write_text(token + '\n')
        output = self.run_cli('svm', 'inbox', 'telegram', ID, 'connect', '--token-file', str(file))
        self.assertEqual(self.server.requests[-1][:2], ('PUT', '/svms/' + ID + '/inbox/telegram'))
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'bot_token': token})
        self.assertEqual(output.stdout, b'bot:        @build_1_bot\npair code:  k3m9q2x7\nsend /start k3m9q2x7 to the bot within ten minutes\n')
        self.assertNotIn(token.encode(), output.stdout + output.stderr)
        # The token comes from standard input when no file is named, and is never an argument.
        piped = self.run_cli('svm', 'inbox', 'telegram', 'connect', input=(token + '\r\n').encode())
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'bot_token': token})
        self.assertNotIn(token.encode(), piped.stdout + piped.stderr)
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'inbox', 'telegram', 'connect', input=token.encode()).stdout),
                         {'bot_username': 'build_1_bot', 'pair_code': 'k3m9q2x7'})
        self.run_cli('svm', 'inbox', 'telegram', ID, 'connect', input=b'', code=2)
        self.run_cli('svm', 'inbox', 'telegram', ID, 'connect', '--token-file', str(pathlib.Path(self.home.name) / 'missing'), code=1)
        self.assertIn(b'telegram disconnected', self.run_cli('svm', 'inbox', 'telegram', ID, 'disconnect').stderr)
        self.assertEqual(self.server.requests[-1][:2], ('DELETE', '/svms/' + ID + '/inbox/telegram'))
        # The default SVM applies when the command names none.
        self.run_cli('svm', 'inbox', 'telegram', 'disconnect')
        self.assertEqual(self.server.requests[-1][:2], ('DELETE', '/svms/' + ID + '/inbox/telegram'))
        paired = self.run_cli('svm', 'inbox', 'telegram', ID, 'pair')
        self.assertEqual(self.server.requests[-1][:2], ('POST', '/svms/' + ID + '/inbox/telegram/pair'))
        self.assertIn(b'pair code: newcode1', paired.stdout)
        self.assertIn(b'expires:   2026-01-01 01:00:00Z', paired.stdout)
        self.assertEqual(self.run_cli('svm', 'inbox', 'telegram', ID, 'users', '123456789').stdout, b'users: 123456789\n')
        self.assertEqual(self.server.requests[-1][:2], ('PUT', '/svms/' + ID + '/inbox/telegram/users'))
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'allowed_users': ['123456789']})
        self.run_cli('svm', 'inbox', 'telegram', ID, 'users', '1', '2')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'allowed_users': ['1', '2']})
        self.run_cli('svm', 'inbox', 'telegram', ID, 'users')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'allowed_users': []})
        self.server.route = lambda *args: (409, {}, error_body('not_connected'))
        self.assertIn(b'error: No bot is connected. (not_connected)', self.run_cli('svm', 'inbox', 'telegram', ID, 'pair', code=1).stderr)
        self.server.route = lambda *args: (400, {}, error_body('invalid_user'))
        self.assertIn(b'error: A user id is not valid. (invalid_user)', self.run_cli('svm', 'inbox', 'telegram', ID, 'users', 'not-a-number', code=1).stderr)
