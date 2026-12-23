from .fixture import ID, error_body


class ErrorsMixin:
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
        self.assertEqual(self.run_cli('svm', 'create', '--name', 'new').stdout.strip(), ID.encode())
        self.assertEqual(len(posts), 2)

        unavailable = []
        def refused(method, path, body):
            if method == 'GET' and path.startswith('/projects/'):
                return 200, {}, {}
            unavailable.append((method, path, body))
            return 503, {'Retry-After': '0'}, error_body('svm_unreachable')
        self.server.route = refused
        self.run_cli('svm', 'create', '--name', 'new', code=75)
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
        self.assertEqual(self.run_cli('svm', 'exec', ID, '--', 'true').stdout, b'ok\n')
        self.assertEqual(len(execs), 2)

        refused_exec = []
        def refused_exec_route(*args):
            refused_exec.append(args)
            return 503, {'Retry-After': '0'}, error_body('svm_unreachable')
        self.server.route = refused_exec_route
        self.run_cli('svm', 'exec', ID, '--', 'true', code=75)
        self.assertEqual(len(refused_exec), 1)
