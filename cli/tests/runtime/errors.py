import json

from .fixture import (
    ERRORS_PAGE,
    ERROR_MESSAGES,
    ID,
    api_error,
    error_body,
    svm_rows,
)

DEFAULT_FIX = 'Check the request and try again.'


class ErrorsMixin:
    def test_piped_commands_use_json(self):
        rows = svm_rows()
        self.server.route = lambda *args: (200, {}, {'svms': rows, 'next_cursor': None})
        listing = self.run_cli('ls', piped=True)
        self.assertEqual(json.loads(listing.stdout), rows)
        explicit = self.run_cli('ls', '--json', piped=True)
        self.assertEqual(listing.stdout, explicit.stdout)
        def route(method, path, body):
            if path.startswith('/svms?'):
                return 200, {}, {'svms': rows[:1], 'next_cursor': None}
            return 200, {'X-Exit-Code': '0'}, b'hi\n'
        self.server.route = route
        self.assertEqual(self.run_cli('exec', '--', 'echo', 'hi', piped=True).stdout, b'hi\n')

    def test_error_exit_codes(self):
        cases = [(401, 'unauthorized', 3), (404, 'not_found', 4), (402, 'payment_required', 5),
                 (409, 'svm_limit', 5), (400, 'invalid_limit', 1), (503, 'svm_unreachable', 75)]
        for status, code, expected in cases:
            with self.subTest(status=status, code=code):
                self.server.requests.clear()
                self.server.route = lambda *args: (status, {'Retry-After': '0'}, error_body(code))
                failed = self.run_cli('--json', 'whoami', code=expected)
                body = json.loads(failed.stderr)
                self.assertEqual(set(body), {'error', 'code', 'fix', 'docs'})
                self.assertEqual(body['error'], ERROR_MESSAGES[code])
                self.assertEqual(body['code'], code)
                self.assertEqual(body['docs'], ERRORS_PAGE + code)
                fixes = {'unauthorized': 'run `si login`, or set SI_API_KEY', 'svm_limit': 'run si ls, then si rm <svm>'}
                self.assertEqual(body['fix'], fixes.get(code, DEFAULT_FIX))
                if status == 503:
                    self.assertEqual(len(self.server.requests), 5)
        # A usage error of a command carries the same shape with the command's own fix and docs page.
        usage = self.run_cli('--json', 'ls', '--label', 'broken', code=2)
        body = json.loads(usage.stderr)
        self.assertEqual(set(body), {'error', 'code', 'fix', 'docs'})
        self.assertEqual(body['error'], '--label takes KEY=VALUE; run si ls --help')
        self.assertEqual(body['code'], 'invalid_arguments')
        self.assertEqual(body['fix'], 'write --label as KEY=VALUE, such as --label app=web.')
        self.assertEqual(body['docs'], 'https://slashinfra.com/docs/cli/ls')

    def test_svm_host_comes_from_the_api_url(self):
        self.environment.pop('SI_TEST_SVM_ORIGIN', None)
        host = 'localhost:' + str(self.server.server_port)
        def route(method, path, body):
            if method == 'GET' and path == '/svms/web':
                return 200, {}, {'id': ID, 'name': 'web', 'url': 'http://' + host + '/bin/bash'}
            return 200, {'X-Exit-Code': '0'}, b'hi\n'
        self.server.route = route
        self.assertEqual(self.run_cli('exec', 'web', '--', 'echo', 'hi').stdout, b'hi\n')
        method, path, headers, _ = self.server.requests[-1]
        self.assertEqual((method, path.split('?')[0]), ('POST', '/usr/bin/env'))
        self.assertEqual({key.lower(): value for key, value in headers.items()}.get('host'), host)

    def test_machine_404_names_the_svm(self):
        refusal = b'This SVM does not exist. (svm_not_found)\n'
        self.server.route = lambda *args: (404, {'x-si-error': 'svm_not_found'}, refusal)
        refused = self.run_cli('exec', ID, '--', 'true', code=4)
        self.assertIn(b'SVM ' + ID.encode() + b' not found; run si ls', refused.stderr)
        failed = self.run_cli('--json', 'exec', ID, '--', 'true', code=4)
        self.assertEqual(json.loads(failed.stderr),
                         {'error': 'SVM ' + ID + ' not found; run si ls', 'code': 'cli_error',
                          'fix': 'retry; if it repeats, run si feedback "SVM ' + ID + ' not found; run si ls"',
                          'docs': ERRORS_PAGE + 'cli_error'})
        # A path's 404 keeps the host's own code: only svm_not_found names the SVM.
        path_refusal = b'Nothing exists at this address. (not_found)\n'
        self.server.route = lambda *args: (404, {'x-si-error': 'not_found'}, path_refusal)
        refused = self.run_cli('exec', ID, '--', 'true', code=4)
        self.assertEqual(refused.stderr, api_error('not_found', fix=DEFAULT_FIX))

    def test_svm_host_text_refusal_names_its_code(self):
        # A command request cannot ask for JSON, so the host answers `<message> (<code>)` text with the code in x-si-error.
        refusal = b'No dedicated core is free right now. (dedicated_capacity)\n'
        for command in (('exec', ID, '--', 'true'), ('job', 'start', ID, '-c', 'true')):
            with self.subTest(command=command[0]):
                self.server.route = lambda *args: (409, {'x-si-error': 'dedicated_capacity', 'Content-Type': 'text/plain; charset=utf-8'}, refusal)
                failed = self.run_cli('--json', *command, code=1)
                body = json.loads(failed.stderr)
                self.assertEqual((body['error'], body['code']), ('No dedicated core is free right now.', 'dedicated_capacity'))
                text = self.run_cli(*command, code=1)
                self.assertEqual(text.stderr, api_error('dedicated_capacity', fix=DEFAULT_FIX, message='No dedicated core is free right now.'))
                self.server.route = lambda *args: (409, {'Content-Type': 'text/plain; charset=utf-8'}, refusal)
                bare = json.loads(self.run_cli('--json', *command, code=1).stderr)
                self.assertEqual(bare, {'error': 'the request failed (internal)', 'code': 'cli_error',
                                        'fix': 'retry; if it repeats, run si feedback "the request failed (internal)"',
                                        'docs': ERRORS_PAGE + 'cli_error'})

    def test_redirect_and_non_json_answers(self):
        origin = 'http://127.0.0.1:' + str(self.server.server_port)
        self.server.route = lambda *args: (302, {'Location': '/login'}, '<html>login</html>')
        refused = self.run_cli('whoami', code=1)
        self.assertEqual(refused.stderr,
                         b'error: The API answered with a redirect to ' + origin.encode() + b'. (unexpected_redirect)\n'
                         b'  fix: Check SI_API_URL: an access gate or another server answered instead of the SlashInfra API.\n'
                         b'  docs: https://slashinfra.com/docs/reference/cli\n')
        self.assertEqual([(method, path) for method, path, _, _ in self.server.requests], [('GET', '/whoami')])
        self.assertEqual(json.loads(self.run_cli('--json', 'whoami', code=1).stderr),
                         {'error': 'The API answered with a redirect to ' + origin + '.', 'code': 'unexpected_redirect',
                          'fix': 'Check SI_API_URL: an access gate or another server answered instead of the SlashInfra API.',
                          'docs': 'https://slashinfra.com/docs/reference/cli'})
        # A redirect without a usable Location still names the client code, not the body it did not read.
        self.server.route = lambda *args: (302, {}, '<html>login</html>')
        self.assertIn(b'error: The API answered with a redirect (HTTP 302) to no valid address. (unexpected_redirect)',
                      self.run_cli('whoami', code=1).stderr)
        # A 200 answer that is not JSON is the client's invalid_response, with its HTTP status and content type.
        self.server.route = lambda *args: (200, {'Content-Type': 'text/html'}, '<html>login</html>')
        refused = self.run_cli('whoami', code=1)
        self.assertEqual(refused.stderr,
                         b'error: The API answered HTTP 200 with a body that is not JSON (text/html). (invalid_response)\n'
                         b'  fix: Check the request and try again.\n'
                         b'  docs: https://slashinfra.com/docs/reference/errors#invalid_response\n')
        self.assertEqual(json.loads(self.run_cli('--json', 'whoami', code=1).stderr),
                         {'error': 'The API answered HTTP 200 with a body that is not JSON (text/html).',
                          'code': 'invalid_response', 'fix': DEFAULT_FIX,
                          'docs': 'https://slashinfra.com/docs/reference/errors#invalid_response'})
        # Body text of a refusal is capped so a gate's page cannot flood the terminal.
        self.server.route = lambda *args: (409, {'x-si-error': 'not_found', 'Content-Type': 'text/plain'}, 'x' * 300 + ' (not_found)')
        failed = json.loads(self.run_cli('--json', 'exec', ID, '--', 'true', code=4).stderr)
        self.assertEqual(failed['error'], 'x' * 200)
        self.assertEqual(failed['code'], 'not_found')

    def test_api_refusal_names_the_fix_the_permanent_fix_and_the_docs_page(self):
        # The body carries the immediate fix, the permanent fix and the docs page: they print on their own lines.
        page = 'https://slashinfra.com/docs/platform/grants'
        self.server.route = lambda *args: (403, {}, error_body('forbidden', fix='Mint a grant that covers the call.',
                                                               prevent='Mint grants that cover every method and path the client calls.', docs=page))
        refused = self.run_cli('svm', 'stop', ID, code=3)
        self.assertEqual(refused.stderr, api_error('forbidden', fix='Mint a grant that covers the call.', docs=page))
        self.assertNotIn(b'prevent', refused.stderr)
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'stop', ID, code=3).stderr),
                         {'error': ERROR_MESSAGES['forbidden'], 'code': 'forbidden', 'fix': 'Mint a grant that covers the call.',
                          'docs': page})
        # A body without a fix falls back to the CLI's generic fix; the docs row stays.
        self.server.route = lambda *args: (422, {}, error_body('invalid_memory'))
        self.assertEqual(self.run_cli('create', '--size', '4g', code=1).stderr, api_error('invalid_memory', fix=DEFAULT_FIX))
        self.assertEqual(json.loads(self.run_cli('--json', 'create', '--size', '4g', code=1).stderr),
                         {'error': ERROR_MESSAGES['invalid_memory'], 'code': 'invalid_memory', 'fix': DEFAULT_FIX,
                          'docs': ERRORS_PAGE + 'invalid_memory'})
        # A field prints after the code, as on every other surface.
        self.server.route = lambda *args: (422, {}, error_body('invalid_request', field='name'))
        self.assertEqual(self.run_cli('svm', 'stop', ID, code=1).stderr,
                         api_error('invalid_request', field='name', fix=DEFAULT_FIX))
        # The CLI's own command hint wins as the fix; the body's docs page stays.
        page = 'https://slashinfra.com/docs/platform/profiles'
        self.server.route = lambda *args: (404, {}, error_body('profile_not_found', fix='the body fix', docs=page))
        self.assertEqual(self.run_cli('org', 'profile', 'show', 'missing', code=4).stderr,
                         api_error('profile_not_found', fix='run si org profile ls', docs=page))
        self.assertEqual(json.loads(self.run_cli('--json', 'org', 'profile', 'show', 'missing', code=4).stderr)['fix'],
                         'run si org profile ls')

    def test_usage_error_appends_its_docs_page(self):
        refused = self.run_cli('create', '--size', '3g', code=2)
        self.assertEqual(
            refused.stderr.decode(),
            "error: invalid value '3g' for '--size <SIZE>': size is 2g, 4g, 8g or 16g (invalid_arguments)\n"
            "  fix: run si create --help\n"
            "  docs: https://slashinfra.com/docs/cli/create\n"
            "Usage: si create [OPTIONS]\n")
        body = json.loads(self.run_cli('--json', 'create', '--size', '3g', code=2).stderr)
        self.assertEqual(set(body), {'error', 'code', 'fix', 'docs'})
        self.assertEqual(body['error'], "invalid value '3g' for '--size <SIZE>': size is 2g, 4g, 8g or 16g")
        self.assertNotIn('Usage:', body['error'])
        self.assertEqual((body['code'], body['fix'], body['docs']),
                         ('invalid_arguments', 'run si create --help', 'https://slashinfra.com/docs/cli/create'))
        # Words that name no command link the start page and print the top-level usage line.
        refused = self.run_cli('nonsense', code=2)
        self.assertIn(b"(invalid_arguments)\n  fix: run si --help\n", refused.stderr)
        self.assertTrue(refused.stderr.endswith(
            b"  docs: https://slashinfra.com/docs/reference/cli\nUsage: si [OPTIONS] <COMMAND>\n"), refused.stderr)
        body = json.loads(self.run_cli('--json', 'nonsense', code=2).stderr)
        self.assertEqual(body, {'error': "unrecognized subcommand 'nonsense'", 'code': 'invalid_arguments',
                                'fix': 'run si --help', 'docs': 'https://slashinfra.com/docs/reference/cli'})

    def test_errors_share_one_shape(self):
        cases = [
            ('api', ('whoami',), (403, {}, error_body('forbidden'))),
            ('clap', ('create', '--size', '3g'), None),
            ('usage', ('ls', '--label', 'broken'), None),
            ('string', ('cp', 'missing-file', ID + ':/tmp/'), None),
            ('upstream', ('whoami',), (502, {'Content-Type': 'text/html'}, '<html>bad gateway</html>')),
        ]
        for name, args, route in cases:
            with self.subTest(kind=name):
                if route is not None:
                    self.server.route = lambda *args, reply=route: reply
                failed = self.run_cli('--json', *args, code=3 if name == 'api' else (2 if name in ('clap', 'usage') else 1))
                body = json.loads(failed.stderr)
                self.assertIn('error', body)
                for field in ('code', 'fix', 'docs'):
                    self.assertIsInstance(body.get(field), str, field)
                    self.assertTrue(body[field])
                self.assertNotIn('next', body)
                self.assertNotIn('prevent', body)
                if name == 'upstream':
                    self.assertEqual(body, {
                        'error': 'The service failed to answer (HTTP 502).', 'code': 'upstream_error',
                        'fix': 'retry in a few seconds', 'docs': ERRORS_PAGE + 'upstream_error'})
                if name == 'string':
                    self.assertEqual(body['code'], 'cli_error')
                    self.assertEqual(body['fix'],
                                     'retry; if it repeats, run si feedback "missing-file: no such file or directory"')
                    self.assertEqual(body['docs'], ERRORS_PAGE + 'cli_error')
        text = self.run_cli('whoami', code=1)
        self.assertRegex(text.stderr.decode(),
                         r'^error: The service failed to answer \(HTTP 502\)\. \(upstream_error\)\n'
                         r'  fix: retry in a few seconds\n'
                         r'  docs: https://slashinfra\.com/docs/reference/errors#upstream_error\n$')


    def test_rate_limit_and_unavailable_retries(self):
        posts = []
        def route(method, path, body):
            if method == 'POST' and path == '/svms':
                posts.append(path)
                if len(posts) == 1:
                    return 429, {'Retry-After': '0'}, error_body('too_many_requests')
                return 201, {}, {'id': ID, 'state': 'running', 'created_ms': 0}
            return 200, {}, {'id': ID, 'state': 'running', 'created_ms': 0}
        self.server.route = route
        self.assertEqual(self.run_cli('create', '--name', 'new').stdout.strip(), ID.encode())
        self.assertEqual(len(posts), 2)

        unavailable = []
        def refused(*args):
            unavailable.append(args)
            return 503, {'Retry-After': '0'}, error_body('svm_unreachable')
        self.server.route = refused
        self.run_cli('create', '--name', 'new', code=75)
        self.assertEqual(len(unavailable), 1)

        execs = []
        def exec_route(method, path, body):
            if path.startswith('/usr/bin/env'):
                execs.append(path)
                if len(execs) == 1:
                    return 429, {'Retry-After': '0'}, error_body('too_many_requests')
                return 200, {'X-Exit-Code': '0'}, b'ok\n'
            return 404, {}, b''
        self.server.route = exec_route
        self.assertEqual(self.run_cli('exec', ID, '--', 'true').stdout, b'ok\n')
        self.assertEqual(len(execs), 2)

        refused_exec = []
        def refused_exec_route(*args):
            refused_exec.append(args)
            return 503, {'Retry-After': '0'}, error_body('svm_unreachable')
        self.server.route = refused_exec_route
        self.run_cli('exec', ID, '--', 'true', code=75)
        self.assertEqual(len(refused_exec), 1)
