import json
import pathlib
import tempfile
import urllib.parse

from .fixture import (
    ID,
    MESSAGE_A,
    MESSAGE_B,
    error_body,
    message_envelope,
    message_summaries,
    svm_detail,
)


class InboxMixin:
    def detail(self, **inbox_overrides):
        inbox = {
            'address': ID + '@slashinfra.dev', 'enabled': True, 'allowed_senders': None,
            'wake': True, 'webhook_url': None, 'new': 0,
            'telegram': {'connected': False, 'bot_username': None, 'allowed_users': [],
                         'pair_code': None, 'pair_expires_ms': None},
        }
        inbox.update(inbox_overrides)
        return svm_detail(inbox=inbox, name='web')

    def test_inbox(self):
        self.server.route = lambda *args: (200, {}, self.detail(enabled=False))
        self.assertEqual(
            self.run_cli('svm', 'inbox', ID).stdout,
            (f'address   {ID}@slashinfra.dev\n'
             'email     off\n'
             'senders   any\n'
             'wake      on\n'
             'webhook   none\n'
             'telegram  not connected\n'
             'new       0\n'
             'email is off; turn it on: si svm inbox enable web\n').encode())
        self.assertEqual(self.server.requests[-1][1], '/svms/' + ID)
        body = json.loads(self.run_cli('--json', 'svm', 'inbox', ID).stdout)
        self.assertEqual(body, {
            'svm': 'web', 'address': ID + '@slashinfra.dev', 'enabled': False,
            'allowed_senders': None, 'wake': True, 'webhook_url': None,
            'telegram': {'connected': False, 'bot_username': None, 'allowed_users': [],
                         'pair_code': None, 'pair_expires_ms': None},
            'new': 0,
        })
        self.server.route = lambda *args: (200, {}, {'svms': [], 'next_cursor': None})
        self.assertIn(b'no SVM yet; run si svm create', self.run_cli('svm', 'inbox', code=2).stderr)
        self.server.route = lambda *args: (200, {}, self.detail(allowed_senders=['ada@example.com', 'bob@example.com']))
        self.assertIn(b'senders   ada@example.com, bob@example.com', self.run_cli('svm', 'inbox', ID).stdout)
        self.server.route = lambda *args: (200, {}, self.detail(allowed_senders=[]))
        self.assertIn(b'senders   none', self.run_cli('svm', 'inbox', ID).stdout)
        self.server.route = lambda *args: (200, {}, self.detail(wake=False, webhook_url='https://example.com/hook',
                                                               telegram={'connected': True, 'bot_username': 'build_1_bot',
                                                                         'allowed_users': [], 'pair_code': None,
                                                                         'pair_expires_ms': None}, new=3))
        shown = self.run_cli('svm', 'inbox', ID).stdout
        for line in [b'wake      off\n', b'webhook   https://example.com/hook\n',
                     b'telegram  connected\n', b'new       3\n', b'email     on\n']:
            self.assertIn(line, shown)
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
        rotated = {'enabled': True, 'wake': True, 'address': ID + '@slashinfra.dev', 'allowed_senders': None,
                   'webhook_url': 'https://example.com/hook', 'webhook_secret': 'whsec_2',
                   'telegram': {'connected': False, 'bot_username': None, 'allowed_users': [],
                                'pair_code': None, 'pair_expires_ms': None}}
        self.server.route = lambda *args: (200, {}, rotated)
        output = self.run_cli('svm', 'inbox', 'webhook', ID, '--rotate').stdout
        self.assertEqual(output, b'webhook: https://example.com/hook\n'
                                 b'secret:  whsec_2 (shown once; store it now)\n')
        self.assertEqual(self.server.requests[-1][:2],
                         ('POST', '/svms/' + ID + '/inbox/webhook/rotate'))
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'inbox', 'webhook', ID, '--rotate').stdout),
                         rotated)
        self.run_cli('svm', 'inbox', 'webhook', ID, 'https://example.com', '--rotate', code=2)
        self.run_cli('svm', 'inbox', 'webhook', ID, '--remove', '--rotate', code=2)
        self.server.route = lambda *args: (403, {}, error_body('inbox_not_allowed'))
        self.assertIn(b'error: Your plan does not include inboxes. (inbox_not_allowed)',
                      self.run_cli('svm', 'inbox', 'webhook', ID, '--rotate', code=3).stderr)

    def test_inbox_messages(self):
        summaries = message_summaries()
        raw = b'From: alice@example.com\r\n\r\nPlease pay by Friday.\r\n'
        attachment = b'PDFDATA'
        def route(method, path, body):
            parsed = urllib.parse.urlsplit(path)
            local_path = parsed.path.replace('/svms/self/', '/svms/web/').replace(f'/svms/{ID}/', '/svms/web/')
            if method == 'GET' and path.startswith('/svms?'):
                return 200, {}, {'svms': [], 'next_cursor': None}
            if method == 'GET' and local_path == '/svms/web':
                return 200, {}, svm_detail()
            if method == 'GET' and local_path == '/svms/web/messages':
                return 200, {}, {'messages': summaries}
            if method == 'GET' and local_path.startswith('/svms/web/messages/'):
                if local_path.endswith('/raw'):
                    return 200, {'Content-Type': 'message/rfc822'}, raw
                if '/attachments/' in local_path:
                    return 200, {'Content-Type': 'application/pdf'}, attachment
                message_id = local_path.rsplit('/', 1)[-1]
                return 200, {}, message_envelope(message_id)
            if method == 'POST' and local_path.endswith('/ack'):
                return 204, {}, b''
            if method == 'POST' and local_path.endswith('/reply'):
                return 204, {}, b''
            if method == 'POST' and local_path == '/svms/worker-1/messages':
                return 201, {}, {'id': MESSAGE_A}
            return 404, {}, error_body('not_found')
        self.server.route = route

        listing = self.run_cli('svm', 'inbox', 'ls', 'web')
        self.assertEqual(listing.stdout.decode(), (
            'ID                          CHANNEL   FROM               SUBJECT            RECEIVED\n'
            f'{MESSAGE_A}  email     alice@example.com  Invoice for March  2026-01-01T00:00:00Z\n'
            f'{MESSAGE_B}  telegram  tg:123456789       (no subject)       2026-01-01T00:01:00Z\n'))
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query),
                         {'all': ['false'], 'limit': ['50']})
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'inbox', 'ls', 'web').stdout), summaries)
        self.run_cli('svm', 'inbox', 'ls', 'web', '--all', '--limit', '10', '--project', 'staging')
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)
        self.assertEqual(query, {'all': ['true'], 'limit': ['10'], 'project': ['staging']})
        self.run_cli('svm', 'inbox', 'ls', 'web', '--limit', '0', code=2)
        self.run_cli('svm', 'inbox', 'ls', 'web', '--limit', '201', code=2)
        self.server.route = lambda method, path, body: (200, {}, {'messages': []})
        self.assertEqual(self.run_cli('svm', 'inbox', 'ls', 'web').stdout, b'')
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'inbox', 'ls', 'web').stdout), [])
        self.server.route = route

        # A long subject is cut to 60 characters with an ellipsis.
        long = {**summaries[0], 'subject': 'x' * 70}
        self.server.route = lambda method, path, body: (200, {}, {'messages': [long]})
        row = self.run_cli('svm', 'inbox', 'ls', 'web').stdout.decode().splitlines()[1]
        subject_cell = row.split('  ')[4]
        self.assertEqual(len(subject_cell), 60)
        self.assertTrue(subject_cell.endswith('…'))
        self.server.route = route

        # read prints the envelope and --json returns the API record.
        read = self.run_cli('svm', 'inbox', 'read', 'web', MESSAGE_A)
        self.assertEqual(read.stdout.decode(), (
            'From: Alice Example <alice@example.com>\n'
            'To: web-rg3x@slashinfra.dev\n'
            'Date: 2026-01-01T00:00:00Z\n'
            'Subject: Invoice for March\n'
            'Channel: email\n'
            f'ID: {MESSAGE_A}\n'
            'Attachment: report.pdf (application/pdf, 1024 bytes) #0\n'
            '\n'
            'Please pay by Friday.\n'))
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'inbox', 'read', 'web', MESSAGE_A).stdout), message_envelope(MESSAGE_A))
        # A lone id uses the default SVM; inside an SVM it reads this SVM.
        self.run_cli('svm', 'inbox', 'read', MESSAGE_A, code=2)
        self.run_cli('svm', 'default', 'web')
        self.assertEqual(self.run_cli('svm', 'inbox', 'read', MESSAGE_A).stdout, read.stdout)
        self.run_cli('svm', 'default', '--clear')
        inside = {'SI_API_KEY': '', 'SI_TEST_SVM_IDENTITY_PATH': self.identity()}
        self.server.requests.clear()
        self.assertEqual(self.run_cli('svm', 'inbox', 'read', MESSAGE_A, environment=inside).stdout, read.stdout)
        self.assertEqual(self.server.requests[-1][1], f'/svms/self/messages/{MESSAGE_A}')
        self.server.requests.clear()
        self.assertEqual(self.run_cli('svm', 'inbox', 'ls', environment=inside).stdout, listing.stdout)
        self.assertEqual(urllib.parse.urlsplit(self.server.requests[-1][1]).path, '/svms/self/messages')
        self.assertNotIn('project=', self.server.requests[-1][1])

        # get saves the raw message and each attachment.
        with tempfile.TemporaryDirectory() as directory:
            saved = self.run_cli('svm', 'inbox', 'get', 'web', MESSAGE_A, '--dir', directory)
            eml = pathlib.Path(directory) / (MESSAGE_A + '.eml')
            pdf = pathlib.Path(directory) / '0-report.pdf'
            self.assertEqual(saved.stdout.decode(), f'{eml}\n{pdf}\n')
            self.assertEqual(eml.read_bytes(), raw)
            self.assertEqual(pdf.read_bytes(), attachment)
            answer = json.loads(self.run_cli('--json', 'svm', 'inbox', 'get', 'web', MESSAGE_A, '--dir', directory).stdout)
            self.assertEqual(answer, {'id': MESSAGE_A, 'dir': directory, 'files': [str(eml), str(pdf)]})

        # ack acknowledges each id and prints nothing.
        self.server.requests.clear()
        acked = self.run_cli('svm', 'inbox', 'ack', 'web', MESSAGE_A, MESSAGE_B)
        self.assertEqual((acked.stdout, acked.stderr), (b'', b''))
        self.assertEqual([(request[0], request[1]) for request in self.server.requests], [
            ('POST', f'/svms/web/messages/{MESSAGE_A}/ack'),
            ('POST', f'/svms/web/messages/{MESSAGE_B}/ack'),
        ])
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'inbox', 'ack', 'web', MESSAGE_A).stdout),
                         {'acked': [MESSAGE_A]})
        self.run_cli('svm', 'inbox', 'ack', 'web', code=2)

        # reply sends the text and prints nothing.
        replied = self.run_cli('--json', 'svm', 'inbox', 'reply', 'web', MESSAGE_B, '--text', 'On it.')
        self.assertEqual(json.loads(replied.stdout), {'replied': MESSAGE_B})
        method, path, _, body = self.server.requests[-1]
        self.assertEqual((method, path, json.loads(body)),
                         ('POST', f'/svms/web/messages/{MESSAGE_B}/reply', {'text': 'On it.'}))
        self.assertEqual(self.run_cli('svm', 'inbox', 'reply', 'web', MESSAGE_B, '--text', 'On it.').stdout, b'')
        self.run_cli('svm', 'inbox', 'reply', 'web', MESSAGE_B, code=2)
        self.run_cli('svm', 'inbox', 'reply', 'web', MESSAGE_B, '--text', 'x', '--file', 'y', code=2)

        # send posts the text, file input and subject, and prints the new id.
        sent = self.run_cli('svm', 'inbox', 'send', 'worker-1', '--text', 'hi', '--subject', 'Build')
        self.assertEqual(sent.stdout, (MESSAGE_A + '\n').encode())
        method, path, _, body = self.server.requests[-1]
        self.assertEqual((method, path, json.loads(body)),
                         ('POST', '/svms/worker-1/messages', {'text': 'hi', 'subject': 'Build'}))
        self.run_cli('svm', 'inbox', 'send', 'worker-1', '--file', '-', input=b'from stdin')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'text': 'from stdin'})
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'inbox', 'send', 'worker-1', '--text', 'hi').stdout),
                         {'id': MESSAGE_A})
        self.run_cli('svm', 'inbox', 'send', 'worker-1', code=2)
        self.run_cli('svm', 'inbox', 'send', 'worker-1', '--text', 'x', '--file', '-', code=2)

        # Inside an SVM without a name argument, the email-off hint has no SVM.
        off = self.detail(enabled=False)
        self.server.route = lambda *args: (200, {}, off)
        shown = self.run_cli('svm', 'inbox', environment=inside).stdout
        self.assertIn(b'email is off; turn it on: si svm inbox enable\n', shown)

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
