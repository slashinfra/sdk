import json
import pathlib
import socket
import subprocess
import threading
import urllib

from .fixture import (
    BINARY,
    ID,
    accept_websocket,
    error_body,
    exact,
    frame,
    read_frame,
    run,
    spawn,
)


class PortsForwardMixin:
    def test_ports(self):
        self.server.route = lambda *args: (200, {}, [{'port': 3000, 'access': 'authenticated', 'url': None}])
        self.assertEqual(json.loads(self.run_cli('svm', 'port', 'ls', ID, '--json').stdout)[0]['port'], 3000)
        self.assertIn('3000', self.run_cli('svm', 'port', 'ls', ID).stdout.decode())
        self.assertEqual(self.server.requests[-1][1], '/svms/' + ID + '/ports')
        self.server.route = lambda *args: (200, {}, {'port': 3000, 'access': 'public'})
        self.assertEqual(json.loads(self.run_cli('svm', 'port', 'open', ID, '3000', '--public', '--json').stdout)['access'], 'public')
        method, path, _, body = self.server.requests[-1]
        self.assertEqual((method, path, json.loads(body)), ('PUT', '/svms/' + ID + '/ports/3000', {'access': 'public'}))
        public_url = 'https://3000-' + ID + '.slashinfra.dev/'
        self.server.route = lambda method, path, body: ((200, {}, {'url': public_url, 'expires_at': None})
                                                        if path.endswith('/url') else
                                                        (200, {}, {'port': 3000, 'access': 'public', 'url': public_url}))
        self.assertEqual(json.loads(self.run_cli('svm', 'port', 'open', ID, '3000', '--public', '--json').stdout),
                         {'port': 3000, 'access': 'public', 'url': public_url})
        opened = self.run_cli('svm', 'port', 'open', ID, '3000', '--public')
        self.assertEqual(opened.stdout, (public_url + '\n').encode())
        self.assertEqual(opened.stderr, b'port 3000: public\n')
        linked = self.run_cli('svm', 'port', 'url', ID, '3000')
        self.assertEqual(linked.stdout, opened.stdout)
        self.assertEqual(json.loads(self.run_cli('svm', 'port', 'url', ID, '3000', '--json').stdout),
                         {'url': public_url, 'expires_at': None})
        self.server.route = lambda *args: (200, {}, {'port': 3000, 'access': 'authenticated'})
        self.assertIn(b'the API did not return a URL', self.run_cli('svm', 'port', 'open', ID, '3000', code=1).stderr)
        self.server.route = lambda *args: (403, {}, error_body('public_ports_not_allowed'))
        self.assertIn(b'error: Your plan does not include public ports. (public_ports_not_allowed)', self.run_cli('svm', 'port', 'open', ID, '3000', '--public', code=3).stderr)
        self.server.route = lambda *args: (200, {}, {'url': 'https://3000-' + ID + '.slashinfra.dev/?si_access=t', 'expires_at': 0})
        self.assertEqual(self.run_cli('svm', 'port', 'url', ID, '3000', '--ttl', '7d').stdout.decode().strip(), 'https://3000-' + ID + '.slashinfra.dev/?si_access=t')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'ttl_s': 604800})
        self.run_cli('svm', 'port', 'url', ID, '3000', '--project', 'staging')
        self.assertEqual(urllib.parse.urlsplit(self.server.requests[-1][1]).path, '/svms/' + ID + '/ports/3000/url')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)['project'], ['staging'])
        self.server.route = lambda *args: (200, {}, {'port': 3000, 'access': 'authenticated'})
        self.run_cli('svm', 'port', 'rotate', ID, '3000')
        self.assertEqual(self.server.requests[-1][1], '/svms/' + ID + '/ports/3000/rotate')
        self.server.route = lambda *args: (204, {}, b'')
        self.run_cli('svm', 'port', 'close', ID, '3000')
        self.assertEqual((self.server.requests[-1][0], self.server.requests[-1][1]), ('DELETE', '/svms/' + ID + '/ports/3000'))
        self.run_cli('svm', 'port', 'url', ID, '0', code=2)
        self.run_cli('svm', 'port', 'url', ID, '3000', '--ttl', '1w', code=2)

    def test_forward(self):
        import signal, time

        closed = []
        def echo(stream, expected_port, failures):
            try:
                with stream:
                    stream.settimeout(3)
                    accept_websocket(stream, b'/_/forward/' + expected_port, failures)
                    while True:
                        opcode, payload = read_frame(stream)
                        if opcode == 8:
                            closed.append(expected_port)
                            return
                        if opcode == 2: stream.sendall(frame(2, payload))
            except BaseException as error: failures.append(error)

        def serve(listener, expected_port, failures):
            try:
                while True:
                    stream, _ = listener.accept()
                    threading.Thread(target=echo, args=(stream, expected_port, failures), daemon=True).start()
            except OSError:
                return

        def free_port():
            probe = socket.socket()
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
            probe.close()
            return port

        failures = []
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        listener.listen(8)
        listener.settimeout(3)
        self.addCleanup(listener.close)
        threading.Thread(target=serve, args=(listener, b'3000', failures), daemon=True).start()
        local = free_port()
        environment = {**self.environment, 'SI_TEST_SVM_ORIGIN': 'http://127.0.0.1:' + str(listener.getsockname()[1])}
        child = spawn([BINARY, 'svm', 'port', 'forward', ID, '3000:' + str(local)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment)
        self.addCleanup(lambda: child.kill() if child.poll() is None else None)

        clients = []
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            try:
                clients.append(socket.create_connection(('127.0.0.1', local), timeout=1))
                break
            except OSError: time.sleep(.02)
        self.assertEqual(len(clients), 1, 'the forward must listen on the local port')
        second = socket.create_connection(('127.0.0.1', local), timeout=1)
        clients.append(second)
        with clients[0], clients[1]:
            request = b'GET / HTTP/1.1\r\nHost: app\r\n\r\n'
            clients[0].sendall(request)
            self.assertEqual(exact(clients[0], len(request)), request)
            clients[1].sendall(b'\x00raw tcp\xff')
            self.assertEqual(exact(clients[1], 9), b'\x00raw tcp\xff')
        # Each client's close reaches the server before the interrupt, which may end the process with a close still unsent.
        while len(closed) < 2 and not failures and time.monotonic() < deadline + 3: time.sleep(.01)
        self.assertEqual((closed, failures), ([b'3000', b'3000'], []))
        child.send_signal(signal.SIGINT)
        _, error = child.communicate(timeout=4)
        self.assertEqual(child.returncode, 0, error)
        self.assertIn(b'127.0.0.1:' + str(local).encode() + b' -> SVM ' + ID.encode() + b':3000', error)
        if failures: raise failures[0]

        busy = socket.socket()
        busy.bind(('127.0.0.1', 0))
        busy.listen(1)
        self.addCleanup(busy.close)
        message = self.run_cli('svm', 'port', 'forward', ID, '3000:' + str(busy.getsockname()[1]), code=1).stderr
        self.assertIn(b'local port ' + str(busy.getsockname()[1]).encode() + b' is in use', message)
        self.run_cli('svm', 'port', 'forward', ID, '0', code=2)
        self.run_cli('svm', 'port', 'forward', ID, '3000:70000', code=2)

        refusal = socket.socket()
        refusal.bind(('127.0.0.1', 0))
        refusal.listen(1)
        refusal.settimeout(3)
        self.addCleanup(refusal.close)
        def reject():
            body = b'nothing listens on port 3000 in this SVM\n'
            stream, _ = refusal.accept()
            with stream:
                stream.recv(4096)
                stream.sendall(b'HTTP/1.1 503 Service Unavailable\r\nContent-Length: ' + str(len(body)).encode() + b'\r\nConnection: close\r\n\r\n' + body)
        threading.Thread(target=reject, daemon=True).start()
        local = free_port()
        environment = {**self.environment, 'SI_TEST_SVM_ORIGIN': 'http://127.0.0.1:' + str(refusal.getsockname()[1])}
        child = spawn([BINARY, 'svm', 'port', 'forward', ID, '3000:' + str(local)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment)
        self.addCleanup(lambda: child.kill() if child.poll() is None else None)
        deadline = time.monotonic() + 3
        while True:
            try:
                probe = socket.create_connection(('127.0.0.1', local), timeout=1)
                probe.close()
                break
            except OSError:
                if time.monotonic() > deadline: raise
                time.sleep(.02)
        time.sleep(.3)
        child.send_signal(signal.SIGINT)
        _, error = child.communicate(timeout=4)
        self.assertEqual(child.returncode, 0, error)
        self.assertIn(b'nothing listens on port 3000 in this SVM', error)

    def test_forward_stdio_resolves_named_hosts(self):
        cache = pathlib.Path(self.home.name)/'cache.json'
        for host, template_host, expected_path in [
            ('devbox.slashinfra.dev', ID + '.slashinfra.dev', '/svms/devbox'),
            ('devbox-dev.slashinfra.dev', ID + '-dev.slashinfra.dev', '/svms/devbox'),
        ]:
            with self.subTest(host=host):
                if cache.exists(): cache.unlink()
                self.server.route = lambda method, path, body, record_host=template_host: (
                    (200, {}, {'id': ID, 'name': 'web', 'host': record_host}) if path.startswith('/svms/web') else
                    (200, {}, {'id': ID, 'name': 'devbox'}) if path.startswith('/svms/devbox') else
                    (200, {}, {'id': ID, 'state': 'running', 'created_ms': 0}))
                self.run_cli('svm', 'default', 'web')
                self.server.requests.clear()
                listener = socket.socket()
                listener.bind(('127.0.0.1', 0))
                listener.listen(1)
                listener.settimeout(3)
                self.addCleanup(listener.close)
                failures = []
                def server():
                    try:
                        stream, _ = listener.accept()
                        with stream:
                            stream.settimeout(3)
                            accept_websocket(stream, b'/_/forward/22', failures)
                            stream.sendall(frame(8, b'\x03\xe8'))
                    except BaseException as error: failures.append(error)
                threading.Thread(target=server, daemon=True).start()
                environment = {**self.environment, 'SI_TEST_SVM_ORIGIN': 'http://127.0.0.1:' + str(listener.getsockname()[1])}
                process = run([BINARY, 'svm', 'port', 'forward', '--stdio', host, '22'], input=b'', stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=environment, timeout=4)
                if failures: raise failures[0]
                self.assertEqual(process.returncode, 0, process.stderr)
                self.assertEqual([request[1].split('?')[0] for request in self.server.requests if request[1].startswith('/svms/')],
                                 [expected_path])
        # A name host under a saved template that names no SVM keeps the host form in the G3 fix.
        if cache.exists(): cache.unlink()
        self.server.route = lambda *args: (200, {}, {'id': ID, 'name': 'web', 'host': ID + '.slashinfra.dev'})
        self.run_cli('svm', 'default', 'web')
        self.server.route = lambda *args: (404, {}, error_body('svm_not_found'))
        self.server.requests.clear()
        failed = self.run_cli('--json', 'svm', 'exec', 'unknown.slashinfra.dev', '--', 'true', code=4)
        self.assertEqual([request[1].split('?')[0] for request in self.server.requests if request[1].startswith('/svms/')],
                         ['/svms/unknown'])
        body = json.loads(failed.stderr)
        self.assertEqual(body['code'], 'svm_not_found')
        self.assertEqual(body['fix'], 'unknown.slashinfra.dev is not an SVM address; addresses are <name>-<tail>.slashinfra.dev.')
        self.assertEqual(body['next'], 'si svm ls')

    def test_forward_stdio(self):
        downlink = bytes(value % 256 for value in range(200 * 1024))
        uplink = b'\x00from stdin\xff' * 4096
        # The second command line is the one that `si ssh setup` of 0.9 wrote into ~/.ssh/config: it must keep carrying ssh.
        cases = [(command, host) for command in (['svm', 'port', 'forward'], ['port', 'forward'])
                 for host in (ID + '.slashinfra.dev', 'quiet-otter-k4m2.slashinfra.dev')]
        for command, host in cases:
            with self.subTest(command=' '.join(command), host=host):
                received = []
                failures = []
                listener = socket.socket()
                listener.bind(('127.0.0.1', 0))
                listener.listen(1)
                listener.settimeout(3)
                self.addCleanup(listener.close)
                def server():
                    try:
                        stream, _ = listener.accept()
                        with stream:
                            stream.settimeout(3)
                            accept_websocket(stream, b'/_/forward/22', failures)
                            stream.sendall(frame(2, downlink))
                            while True:
                                opcode, payload = read_frame(stream)
                                if opcode == 8: break
                                if opcode == 2: received.append(payload)
                            stream.sendall(frame(8, b'\x03\xe8'))
                    except BaseException as error: failures.append(error)
                threading.Thread(target=server, daemon=True).start()
                environment = {**self.environment, 'SI_TEST_SVM_ORIGIN': 'http://127.0.0.1:' + str(listener.getsockname()[1])}
                process = run([BINARY, *command, '--stdio', host, '22'], input=uplink, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment, timeout=4)
                if failures: raise failures[0]
                self.assertEqual(process.returncode, 0, process.stderr)
                self.assertEqual(process.stdout, downlink, 'standard output must carry the remote bytes byte for byte')
                self.assertEqual(b''.join(received), uplink, 'standard input must reach the SVM in order')
        self.assertEqual([request[1] for request in self.server.requests if request[1].startswith('/svms/')],
                         ['/svms/' + host for _, host in cases],
                         'a typed host without a saved template resolves once through the API')

        for args in [['svm', 'port', 'forward', '--stdio', ID, '3000', '8000'], ['--json', 'svm', 'port', 'forward', '--stdio', ID, '3000'], ['svm', 'port', 'forward', '--stdio', ID, '3000:8000']]:
            with self.subTest(args=args):
                self.run_cli(*args, code=2)

        refusal = socket.socket()
        refusal.bind(('127.0.0.1', 0))
        refusal.listen(1)
        refusal.settimeout(3)
        self.addCleanup(refusal.close)
        def reject():
            stream, _ = refusal.accept()
            with stream:
                stream.recv(4096)
                body = b'nothing listens on port 22 in this SVM\n'
                stream.sendall(b'HTTP/1.1 503 Service Unavailable\r\nContent-Length: ' + str(len(body)).encode() + b'\r\nConnection: close\r\n\r\n' + body)
        threading.Thread(target=reject, daemon=True).start()
        environment = {**self.environment, 'SI_TEST_SVM_ORIGIN': 'http://127.0.0.1:' + str(refusal.getsockname()[1])}
        process = run([BINARY, 'svm', 'port', 'forward', '--stdio', ID, '22'], input=b'', stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment, timeout=4)
        self.assertEqual(process.returncode, 1, process.stderr)
        self.assertIn(b'nothing listens on port 22 in this SVM', process.stderr)
        self.assertEqual(process.stdout, b'')
