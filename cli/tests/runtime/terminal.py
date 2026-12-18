import fcntl
import json
import os
import pathlib
import platform
import ssl
import subprocess
import pty
import select
import socket
import struct
import termios
import threading
import time

from .fixture import (
    BINARY,
    ID,
    TERMINAL_RESET,
    abort_connection,
    accept_terminal,
    frame,
    read_frame,
    spawn,
    terminal_listener,
    terminal_mode,
)


class TerminalMixin:
    def test_terminal_pipe_refusal(self):
        self.assertIn(b'needs an interactive terminal',self.run_cli('svm', 'shell',ID,code=1).stderr)

    def test_terminal_websocket_and_restore(self):
        for columns,rows,expected_size in [(0,0,{"cols":80,"rows":24}),(111,33,{"cols":111,"rows":33})]:
            listener = terminal_listener()
            self.addCleanup(listener.close)
            received = []
            errors = []
            def websocket():
                try:
                    with accept_terminal(listener) as stream:
                        prompt=b'remote prompt> '
                        stream.sendall(frame(1, prompt))
                        received.append(read_frame(stream)[1])
                        received.append(read_frame(stream)[1])
                        abort_connection(stream)
                    with accept_terminal(listener) as stream:
                        received.append(read_frame(stream)[1])
                        stream.sendall(frame(2, b'terminal bytes'))
                        stream.sendall(frame(8, struct.pack('!H',1000)))
                except BaseException as error: errors.append(error)
            worker = threading.Thread(target=websocket,daemon=True)
            worker.start()
            master, slave = pty.openpty()
            fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack("HHHH",rows,columns,0,0))
            self.addCleanup(os.close,master)
            self.addCleanup(os.close,slave)
            before = terminal_mode(slave)
            environment = {**self.environment,'SI_TEST_SVM_ORIGIN':'http://127.0.0.1:'+str(listener.getsockname()[1])}
            child = spawn([BINARY,'svm','shell','--program','bash',ID],stdin=slave,stdout=slave,stderr=subprocess.PIPE,env=environment)
            self.addCleanup(lambda: child.kill() if child.poll() is None else None)
            prompt_output=b''
            # The deadlines bound polls, not the 1 s backoff: a loaded 3-core CI runner starts the CLI and its reconnect late.
            deadline=time.monotonic()+10
            while b'remote prompt> ' not in prompt_output and time.monotonic()<deadline:
                ready,_,_=select.select([master],[],[],max(0,deadline-time.monotonic()))
                if ready: prompt_output+=os.read(master,4096)
            self.assertIn(b'remote prompt> ',prompt_output,'terminal prompt must be visible before input')
            os.write(master,b'hello\n')
            _, error = child.communicate(timeout=10)
            worker.join(timeout=1)
            if errors: raise errors[0]
            self.assertEqual(child.returncode,0,error)
            self.assertIn(b'reconnecting in 1 s',error)
            self.assertEqual(json.loads(received[0]),expected_size)
            self.assertEqual(received[1],b'hello\n')
            self.assertEqual(json.loads(received[2]),expected_size)
            self.assertEqual(terminal_mode(slave),before)
            # The pty hands the child's writes to the master in the background: poll until the last one arrived, as for the prompt.
            output=b''
            deadline=time.monotonic()+10
            while TERMINAL_RESET not in output.partition(b'terminal bytes')[2] and time.monotonic()<deadline:
                ready,_,_=select.select([master],[],[],max(0,deadline-time.monotonic()))
                if ready: output+=os.read(master,4096)
            self.assertIn(b'terminal bytes',output)
            self.assertIn(TERMINAL_RESET,output.partition(b'terminal bytes')[2])

    def test_terminal_first_connect_fails(self):
        probe = socket.socket()
        probe.bind(('127.0.0.1',0))
        port = probe.getsockname()[1]
        probe.close()
        _, slave, before, child = self.shell_pty('http://127.0.0.1:'+str(port), None, [])
        _, error = child.communicate(timeout=5)
        self.assertEqual(child.returncode,1,error)
        self.assertIn(b'cannot reach 127.0.0.1: ',error)
        self.assertEqual(terminal_mode(slave),before)

    def test_terminal_reconnect_status_and_ctrl_c(self):
        listener = terminal_listener()
        self.addCleanup(listener.close)
        errors = []
        def websocket():
            try:
                with accept_terminal(listener) as stream:
                    read_frame(stream)
                    abort_connection(stream)
                listener.close()
            except BaseException as error: errors.append(error)
        worker = threading.Thread(target=websocket,daemon=True)
        worker.start()
        master, slave, before, child = self.shell_pty('http://127.0.0.1:'+str(listener.getsockname()[1]), None, [])
        prefix = b'\r\x1b[2Kconnection lost, reconnecting'
        output = b''
        # A poll deadline, not the backoff: a loaded CI runner reaches the second status line late.
        deadline = time.monotonic()+10
        while output.count(prefix)<2 and time.monotonic()<deadline:
            ready,_,_ = select.select([child.stderr],[],[],max(0,deadline-time.monotonic()))
            if ready:
                chunk = os.read(child.stderr.fileno(),4096)
                if not chunk: break
                output += chunk
        worker.join(timeout=1)
        if errors: raise errors[0]
        self.assertGreaterEqual(output.count(prefix),2,output)
        self.assertIn(b'Ctrl+C to quit',output)
        self.assertNotIn(b'\n',output[output.find(prefix):output.rfind(prefix)])
        os.write(master,b'\x03')
        child.wait(timeout=0.5)
        while True:
            chunk = os.read(child.stderr.fileno(),4096)
            if not chunk: break
            output += chunk
        self.assertEqual(child.returncode,130,output)
        self.assertEqual(terminal_mode(slave),before)

    def test_terminal_reconnect_resets_modes_and_kitty_ctrl_c(self):
        listener = terminal_listener()
        self.addCleanup(listener.close)
        modes = b'\x1b[?1003h\x1b[?1006h\x1b[?1004h\x1b[?2004h\x1b[>1u\x1b[?1049h'
        errors = []
        def websocket():
            try:
                with accept_terminal(listener) as stream:
                    read_frame(stream)
                    stream.sendall(frame(1, modes))
                    abort_connection(stream)
                listener.close()
            except BaseException as error: errors.append(error)
        worker = threading.Thread(target=websocket,daemon=True)
        worker.start()
        master, slave, before, child = self.shell_pty('http://127.0.0.1:'+str(listener.getsockname()[1]), None, [])
        output = b''
        deadline = time.monotonic()+10
        while TERMINAL_RESET not in output and time.monotonic()<deadline:
            ready,_,_ = select.select([master],[],[],max(0,deadline-time.monotonic()))
            if ready: output += os.read(master,4096)
        self.assertIn(modes, output)
        self.assertIn(TERMINAL_RESET, output)
        error = b''
        while b'Ctrl+C to quit' not in error and time.monotonic()<deadline:
            ready,_,_ = select.select([child.stderr],[],[],max(0,deadline-time.monotonic()))
            if ready:
                chunk = os.read(child.stderr.fileno(),4096)
                if not chunk: break
                error += chunk
        worker.join(timeout=1)
        if errors: raise errors[0]
        self.assertIn(b'connection lost, reconnecting', error)
        # The kitty keyboard protocol sends Ctrl+C as CSI 99;5u, not byte 0x03.
        os.write(master,b'\x1b[99;5u')
        child.wait(timeout=2)
        while True:
            chunk = os.read(child.stderr.fileno(),4096)
            if not chunk: break
            error += chunk
        self.assertEqual(child.returncode,130,error)
        self.assertEqual(terminal_mode(slave),before)

    def test_terminal_reconnect_resumes(self):
        listener = terminal_listener()
        self.addCleanup(listener.close)
        received = []
        errors = []
        def websocket():
            try:
                with accept_terminal(listener) as stream:
                    read_frame(stream)
                    abort_connection(stream)
                with accept_terminal(listener) as stream:
                    received.append(read_frame(stream)[1])
                    stream.sendall(frame(1, b'resumed'))
                    stream.sendall(frame(8, struct.pack('!H',1000)))
            except BaseException as error: errors.append(error)
        worker = threading.Thread(target=websocket,daemon=True)
        worker.start()
        master, slave, before, child = self.shell_pty('http://127.0.0.1:'+str(listener.getsockname()[1]), None, [])
        output = b''
        deadline = time.monotonic()+10
        while b'resumed' not in output and time.monotonic()<deadline:
            ready,_,_ = select.select([master],[],[],max(0,deadline-time.monotonic()))
            if ready: output += os.read(master,4096)
        self.assertIn(b'resumed',output)
        child.wait(timeout=10)
        worker.join(timeout=1)
        if errors: raise errors[0]
        self.assertEqual(child.returncode,0)
        self.assertIn(b'reconnected: the previous bash ended, this is a new one', child.stderr.read())
        self.assertEqual(json.loads(received[0]),{"cols":80,"rows":24})
        self.assertEqual(terminal_mode(slave),before)

    def test_terminal_reconnect_gives_up(self):
        listener = terminal_listener()
        self.addCleanup(listener.close)
        errors = []
        def websocket():
            try:
                with accept_terminal(listener) as stream:
                    read_frame(stream)
                    abort_connection(stream)
                listener.close()
            except BaseException as error: errors.append(error)
        worker = threading.Thread(target=websocket,daemon=True)
        worker.start()
        _, slave, before, child = self.shell_pty('http://127.0.0.1:'+str(listener.getsockname()[1]), {'SI_TEST_RECONNECT_GIVE_UP_S':'3'}, [])
        _, error = child.communicate(timeout=8)
        worker.join(timeout=1)
        if errors: raise errors[0]
        self.assertEqual(child.returncode,75,error)
        self.assertIn(b'connection lost:',error)
        self.assertEqual(terminal_mode(slave),before)

    def test_terminal_sleep_close_ends_without_reconnect(self):
        listener = terminal_listener()
        self.addCleanup(listener.close)
        errors = []
        def websocket():
            try:
                with accept_terminal(listener) as stream:
                    read_frame(stream)
                    stream.sendall(frame(8, struct.pack('!H',4001)+b'sleep'))
            except BaseException as error: errors.append(error)
        worker = threading.Thread(target=websocket,daemon=True)
        worker.start()
        _, slave, before, child = self.shell_pty('http://127.0.0.1:'+str(listener.getsockname()[1]), None, [])
        _, error = child.communicate(timeout=4)
        worker.join(timeout=1)
        if errors: raise errors[0]
        self.assertEqual(child.returncode,0,error)
        self.assertEqual(error,('\r\x1b[2Kidle session paused; si svm shell '+ID+' --program bash to resume it'
            ' (tip: add --keep-awake to prevent this)\n').encode())
        self.assertEqual(terminal_mode(slave),before)
        # The CLI has exited, so a reconnect would already be waiting in the backlog.
        listener.setblocking(False)
        with self.assertRaises(BlockingIOError): listener.accept()

    def test_terminal_silent_connection_reconnects(self):
        listener = terminal_listener()
        self.addCleanup(listener.close)
        errors = []
        done = threading.Event()
        def websocket():
            try:
                with accept_terminal(listener) as stream:
                    listener.close()
                    read_frame(stream)
                    done.wait(timeout=8)
            except BaseException as error: errors.append(error)
        worker = threading.Thread(target=websocket,daemon=True)
        worker.start()
        master, slave, before, child = self.shell_pty('http://127.0.0.1:'+str(listener.getsockname()[1]), {'SI_TEST_LIVENESS_S':'2'}, [])
        prefix = b'\r\x1b[2Kconnection lost, reconnecting'
        output = b''
        started = time.monotonic()
        deadline = started+5
        while prefix not in output and time.monotonic()<deadline:
            ready,_,_ = select.select([child.stderr],[],[],max(0,deadline-time.monotonic()))
            if ready:
                chunk = os.read(child.stderr.fileno(),4096)
                if not chunk: break
                output += chunk
        self.assertIn(prefix,output)
        self.assertGreaterEqual(time.monotonic()-started,2)
        os.write(master,b'\x03')
        child.wait(timeout=2)
        done.set()
        worker.join(timeout=1)
        if errors: raise errors[0]
        self.assertEqual(child.returncode,130,output)
        self.assertEqual(terminal_mode(slave),before)

    def test_terminal_keep_awake_sends_presence(self):
        for flags, expected in [(['--keep-awake'], True), ([], False)]:
            with self.subTest(flags=flags):
                listener = terminal_listener()
                self.addCleanup(listener.close)
                received = []
                errors = []
                def websocket():
                    try:
                        with accept_terminal(listener) as stream:
                            received.append(read_frame(stream))
                            deadline = time.monotonic()+3
                            while time.monotonic()<deadline:
                                stream.settimeout(max(0.01,deadline-time.monotonic()))
                                try: received.append(read_frame(stream))
                                except socket.timeout: break
                            stream.sendall(frame(8, struct.pack('!H',1000)))
                    except BaseException as error: errors.append(error)
                worker = threading.Thread(target=websocket,daemon=True)
                worker.start()
                _, _, _, child = self.shell_pty('http://127.0.0.1:'+str(listener.getsockname()[1]), {'SI_TEST_PRESENCE_S':'1'}, flags)
                _, error = child.communicate(timeout=6)
                worker.join(timeout=1)
                if errors: raise errors[0]
                self.assertEqual(child.returncode,0,error)
                self.assertEqual(json.loads(received[0][1]),{"cols":80,"rows":24})
                presence = (1, b'{"present":true}')
                if expected:
                    self.assertEqual(received[1],presence)
                    self.assertGreaterEqual(received.count(presence),2,received)
                else:
                    self.assertEqual(received[1:],[])

    def test_terminal_authentication_failure_restores_mode(self):
        self.server.route = lambda *args: (401,{},b'expired')
        master,slave=pty.openpty()
        self.addCleanup(os.close,master);self.addCleanup(os.close,slave)
        before=terminal_mode(slave)
        child=spawn([BINARY,'svm','shell','--program','bash',ID],stdin=slave,stdout=slave,stderr=subprocess.PIPE,env=self.environment)
        self.addCleanup(lambda: child.kill() if child.poll() is None else None)
        _,error=child.communicate(timeout=4)
        self.assertEqual(child.returncode,3,error)
        self.assertIn(b'key was revoked',error)
        self.assertEqual(terminal_mode(slave),before)

    def test_terminal_websocket_with_a_private_ca(self):
        directory = pathlib.Path(self.home.name)
        ca_key, ca_cert = directory / 'ca.key', directory / 'ca.crt'
        key, csr, cert, ext = directory / 'server.key', directory / 'server.csr', directory / 'server.crt', directory / 'ext.cnf'
        ext.write_text('subjectAltName=IP:127.0.0.1\nbasicConstraints=CA:FALSE\nkeyUsage=digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n')
        for arguments in (
            ['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', str(ca_key), '-out', str(ca_cert), '-days', '2', '-subj', '/CN=Test CA'],
            ['openssl', 'req', '-newkey', 'rsa:2048', '-nodes', '-keyout', str(key), '-out', str(csr), '-subj', '/CN=127.0.0.1'],
            ['openssl', 'x509', '-req', '-in', str(csr), '-CA', str(ca_cert), '-CAkey', str(ca_key), '-CAcreateserial', '-out', str(cert), '-days', '2', '-extfile', str(ext)],
        ):
            subprocess.run(arguments, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(cert), str(key))
        listener = terminal_listener()
        self.addCleanup(listener.close)
        errors = []
        def accept_tls():
            stream, _ = listener.accept()
            wrapped = context.wrap_socket(stream, server_side=True)
            wrapped.settimeout(3)
            return wrapped, _
        class TlsListener:
            def accept(self):
                return accept_tls()
        def websocket():
            try:
                with accept_terminal(TlsListener()) as stream:
                    stream.sendall(frame(1, b'tls prompt> '))
                    read_frame(stream)
                    stream.sendall(frame(2, b'tls bytes'))
                    stream.sendall(frame(8, struct.pack('!H', 1000)))
            except BaseException as error:
                errors.append(error)
        worker = threading.Thread(target=websocket, daemon=True)
        worker.start()
        origin = 'https://127.0.0.1:' + str(listener.getsockname()[1])
        _, _, _, child = self.pty_process([BINARY, 'svm', 'shell', '--program', 'bash', ID], origin, {'SSL_CERT_FILE': str(ca_cert)})
        _, error = child.communicate(timeout=10)
        worker.join(timeout=2)
        if platform.system() == 'Darwin':
            # macOS trusts the keychain only, as every other request of si: a CA that only SSL_CERT_FILE names is refused.
            self.assertNotEqual(child.returncode, 0, error)
            self.assertIsInstance(errors[0], ssl.SSLError)
            return
        if errors:
            raise errors[0]
        self.assertEqual(child.returncode, 0, error)
