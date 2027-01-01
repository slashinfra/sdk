import errno
import base64
import fcntl
import hashlib
import http.server
import json
import os
import pathlib
import platform
import pty
import re
import socket
import socketserver
import struct
import subprocess
import tempfile
import termios
import threading
import time
import unittest
import urllib.parse

BINARY = os.environ['SI_TEST_BINARY']
ID = '0123456789'
VERSION = subprocess.check_output([BINARY, '--version'], text=True).strip()
TARGET = ('darwin' if platform.system() == 'Darwin' else 'linux') + '-' + ('arm64' if platform.machine() in ['arm64', 'aarch64'] else 'x64')
USER_AGENT = 'si/' + VERSION + ' (' + TARGET + ')'

# A new session keeps si away from the terminal that runs the tests, so it reads the pty a
# test hands it, or the 80x24 fallback, and the terminal size never depends on the runner.
def spawn(arguments, **options):
    return subprocess.Popen(arguments, start_new_session=True, **options)

def run(arguments, **options):
    return subprocess.run(arguments, start_new_session=True, **options)

def svm_rows():
    return [
        {'id': ID, 'name': 'web', 'compute_mode': 'shared', 'memory_mib': 2048, 'cpu_millis': 1000,
         'state': 'running', 'created_ms': 0},
        {'id': '9876543210', 'name': 'api', 'compute_mode': 'shared', 'memory_mib': 2048, 'cpu_millis': 1000,
         'state': 'stopped', 'created_ms': 0},
    ]

def svm_detail(**overrides):
    record = {
        'id': ID, 'name': 'web', 'state': 'running',
        'host': 'web-rg3x.slashinfra.dev',
        'url': 'https://web-rg3x.slashinfra.dev/bin/bash',
        'project': 'proj_8m2k4q7x1z', 'region': 'eu',
        'compute_mode': 'shared', 'memory_mib': 4096, 'cpu_millis': 2000,
        'guest_vcpus': 2, 'disk_mib': 51200,
        'created_ms': 0, 'state_changed_ms': 0, 'generation': 1,
        'image': 'default', 'expires_at': 1797760800000,
        'env': {}, 'egress': {'filtering': False, 'allowed_domains': []},
        'secret_injections': [], 'readiness': None, 'concurrency': 64,
        'inbox': {
            'address': 'web-rg3x@slashinfra.dev', 'enabled': True,
            'allowed_senders': None, 'wake': True, 'webhook_url': None,
            'telegram': {'connected': False, 'bot_username': None, 'allowed_users': [],
                         'pair_code': None, 'pair_expires_ms': None},
            'new': 2,
        },
        'ports': [
            {'port': 3000, 'access': 'public', 'address': 'https://3000-web-rg3x.slashinfra.dev'},
            {'port': 8080, 'access': 'authenticated', 'address': 'https://8080-web-rg3x.slashinfra.dev'},
        ],
        'permissions': [{'permissions': ['svms:read', 'svms:exec'], 'to': {'role': 'worker'}}],
        'sleep': {'mode': 'timer', 'after_s': 3600},
        'toolsets': ['node', 'python'],
        'github': None,
        'labels': {'app': 'web', 'tier': 'api'},
    }
    record.update(overrides)
    return record

MESSAGE_A = '01JCK3DDDDDDDDDDDDDDDDDDDD'
MESSAGE_B = '01JCK3EEEEEEEEEEEEEEEEEEEE'


def message_summaries():
    return [
        {'id': MESSAGE_A, 'channel': 'email', 'sender': 'alice@example.com',
         'sender_name': 'Alice Example', 'subject': 'Invoice for March',
         'received_at': 1767225600000, 'acked': False, 'attachments': 1},
        {'id': MESSAGE_B, 'channel': 'telegram', 'sender': 'tg:123456789',
         'sender_name': 'Ada', 'subject': None,
         'received_at': 1767225660000, 'acked': False, 'attachments': 0},
    ]


def message_envelope(message_id=MESSAGE_A):
    if message_id == MESSAGE_B:
        return {
            'id': MESSAGE_B, 'channel': 'telegram', 'received_at': 1767225660000,
            'sender': 'tg:123456789', 'sender_name': 'Ada', 'recipients': [],
            'tag': None, 'subject': None, 'text': 'Build finished.', 'html': None,
            'thread_id': '123456789', 'in_reply_to': None, 'attachments': [],
            'auth': {'spf': None, 'dkim': None, 'dmarc': None},
        }
    return {
        'id': MESSAGE_A, 'channel': 'email', 'received_at': 1767225600000,
        'sender': 'alice@example.com', 'sender_name': 'Alice Example',
        'recipients': ['web-rg3x@slashinfra.dev'], 'tag': None,
        'subject': 'Invoice for March', 'text': 'Please pay by Friday.', 'html': None,
        'thread_id': None, 'in_reply_to': None,
        'attachments': [{'index': 0, 'name': 'report.pdf', 'type': 'application/pdf', 'size': 1024}],
        'auth': {'spf': 'pass', 'dkim': 'pass', 'dmarc': 'pass'},
    }

# The messages of the codes that these fixtures answer: the CLI prints the catalog message and the code.
ERROR_MESSAGES = {
    'cli_outdated': 'si 0.1.0 is older than the minimum 0.9.0; run si update',
    'connection_not_found': 'This connection does not exist.',
    'connection_not_active': 'This connection needs reconnecting.',
    'connection_conflict': 'This connection conflicts with another rule for the same host.',
    'connection_in_use': 'This connection is in use.',
    'default_project': 'The default project cannot be changed.',
    'forbidden': 'This request is not allowed.',
    'forbidden_permission': 'The credential does not have this permission.',
    'generation_moved': 'The SVM changed during the wait.',
    'github_conflict': 'Another rule already sends a credential to GitHub.',
    'inbox_not_allowed': 'Your plan does not include inboxes.',
    'invalid_compute_mode': 'The compute mode is not valid.',
    'invalid_memory': 'The memory is not valid.',
    'invalid_reason': 'The reason is not valid.',
    'invalid_request': 'A field of the request is not valid.',
    'invalid_sender': 'A sender address is not valid.',
    'invalid_sleep': 'The sleep policy is not valid.',
    'invalid_ssh_key': 'The SSH key is not valid.',
    'invalid_toolset': 'The toolset is not valid.',
    'invalid_user': 'A user id is not valid.',
    'is_a_directory': 'The path is a directory; name a file in it.',
    'key_exists': 'This SSH key is already added.',
    'name_taken': 'This name is already used.',
    'not_connected': 'No bot is connected.',
    'not_found': 'Nothing exists at this address.',
    'pool_in_use': 'This pool is in use.',
    'profile_not_found': 'This profile does not exist.',
    'project_not_found': 'This project does not exist.',
    'public_ports_not_allowed': 'Your plan does not include public ports.',
    'schedule_limit': 'You have reached the limit of schedules.',
    'schedule_too_frequent': 'The schedule runs too often.',
    'sleep_shared_auto': 'Shared SVMs sleep in auto mode only.',
    'snapshot_in_use': 'This snapshot is in use.',
    'ssh_key_not_found': 'This SSH key does not exist.',
    'ssh_keys_fork': 'A fork keeps the keys of its source.',
    'storage_check_failed': 'The bucket did not pass its checks.',
    'svm_limit': 'Your plan does not include more SVMs.',
    'invalid_limit': "The limit is not valid.",
    'svm_unreachable': 'This SVM is not answering.',
    'mailbox_full': 'The mailbox is full.',
    'message_not_found': 'This message does not exist.',
    'payment_required': 'The plan needs an upgrade.',
    'reply_unsupported': 'Only a Telegram message can be answered.',
    'too_many_requests': 'Too many requests. Try again soon.',
    'toolset_missing': 'This SVM has no agents toolset.',
    'unauthorized': 'Sign in or send a valid API key.',
    'unknown_provider': 'This provider is not supported.',
    'provider_unavailable': 'This provider is not available.',
    'provider_refused': 'The provider refused these credentials.',
    'finish_refused': 'This connection setup cannot be finished here.',
    'setup_expired': 'This connection setup has expired.',
    'not_available': 'This is not available yet.',
    'connection_exists': 'The organization already has a connection for this host.',
    'registry_auth': 'The registry refused the credentials.',
    'registry_unreachable': 'The registry did not answer.',
    'image_not_found': 'This image was not found in its registry.',
    'image_platform': 'This image has no linux/amd64 variant.',
    'image_unsupported': 'This image or tar cannot be used as an SVM root.',
    'image_too_large': 'This image is larger than the SVM disk.',
    'upload_not_found': 'This upload does not exist or has expired.',
    'upload_incomplete': 'This upload has not been written completely.',
    'upload_mismatch': 'The uploaded file does not match its hash.',
    'not_supported_by_image': "This SVM's image does not support this feature.",
    'unknown_user': 'This user does not exist in the SVM.',
    'wait_timeout': 'The state did not change in time.',
}

def error_body(code, **extra):
    return json.dumps({'error': ERROR_MESSAGES[code], 'code': code, **extra}).encode()

ERRORS_PAGE = 'https://slashinfra.com/docs/reference/errors.md#'

def api_error(code, fix=None, prevent=None, docs=None, field=None, message=None):
    """The stderr of an API refusal: the message and code, then the fix, the permanent fix and the docs page."""
    text = 'error: ' + (message or ERROR_MESSAGES[code]) + ' (' + code + ')' + (' [field: ' + field + ']' if field else '')
    if fix: text += '\n  fix: ' + fix
    if prevent: text += '\n  prevent: ' + prevent
    return (text + '\n  docs: ' + (docs or ERRORS_PAGE + code) + '\n').encode()


def guest_names():
    # The guest names have one definition in src/guest.rs; home = cli/tests.
    path = pathlib.Path(__file__).resolve().parents[2] / 'src/guest.rs'
    pattern = re.compile(r'const ([A-Z_]+): &str = "([^"]*)";')
    return {name: value for name, value in pattern.findall(path.read_text())}

HOME = guest_names()['HOME']
TERMINAL_PATH = guest_names()['TERMINAL_PATH']
AGENT_PATH = guest_names()['AGENT_PATH']
# The port that the preview proxy puts in front of a host: a fixture value, not a CLI constant.
WSPROXY_PORT = '6543'

def exact(stream, count):
    data = b''
    while len(data) < count:
        chunk = stream.recv(count-len(data))
        if not chunk: raise RuntimeError('closed websocket')
        data += chunk
    return data

def read_frame(stream):
    first, second = exact(stream, 2)
    length = second & 127
    if length == 126: length = struct.unpack('!H', exact(stream, 2))[0]
    elif length == 127: length = struct.unpack('!Q', exact(stream, 8))[0]
    mask = exact(stream, 4)
    data = exact(stream, length)
    return first & 15, bytes(value ^ mask[index % 4] for index, value in enumerate(data))

def frame(opcode, payload):
    if len(payload) < 126: header = bytes([0x80 | opcode, len(payload)])
    elif len(payload) < 65536: header = bytes([0x80 | opcode, 126]) + struct.pack('!H', len(payload))
    else: header = bytes([0x80 | opcode, 127]) + struct.pack('!Q', len(payload))
    return header + payload

def accept_websocket(stream, expected_path, failures):
    headers = b''
    while b'\r\n\r\n' not in headers: headers += stream.recv(4096)
    lowered = headers.lower()
    if not headers.startswith(b'GET ' + expected_path + b' '): failures.append(headers)
    if b'authorization: bearer fixture-key' not in lowered: failures.append(headers)
    if b'x-si-authorization: bearer fixture-key' not in lowered: failures.append(headers)
    if b'user-agent: ' + USER_AGENT.lower().encode() + b'\r\n' not in lowered: failures.append(headers)
    key = next(line.split(b':', 1)[1].strip() for line in headers.split(b'\r\n') if line.lower().startswith(b'sec-websocket-key:'))
    accept = base64.b64encode(hashlib.sha1(key + b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
    stream.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ' + accept + b'\r\n\r\n')

def terminal_listener(port=0):
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(('127.0.0.1', port))
    listener.listen(4)
    listener.settimeout(3)
    return listener

def accept_terminal(listener):
    stream, _ = listener.accept()
    stream.settimeout(3)
    headers = b''
    while b'\r\n\r\n' not in headers: headers += stream.recv(4096)
    key = next(line.split(b':', 1)[1].strip() for line in headers.split(b'\r\n') if line.lower().startswith(b'sec-websocket-key:'))
    accept = base64.b64encode(hashlib.sha1(key + b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
    stream.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ' + accept + b'\r\n\r\n')
    return stream

def terminal_mode(descriptor):
    # A BSD kernel sets PENDIN whenever canonical mode is turned back on and clears it on the next read of the terminal; the
    # exiting CLI's stdin thread may not get that read in, so the bit says nothing about the mode the CLI restored.
    attributes = termios.tcgetattr(descriptor)
    attributes[3] &= ~termios.PENDIN
    return attributes

class LocalServer(http.server.ThreadingHTTPServer):
    # HTTPServer.server_bind names itself with socket.getfqdn, a reverse DNS lookup that waits 35 s on a host whose resolver does not
    # answer for the loopback address.
    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

class ShellHandler(http.server.BaseHTTPRequestHandler):
    """The SVM host of a persistent shell: the terminal program over POST, and /bin/terminal over WebSocket, on one port."""
    protocol_version = 'HTTP/1.1'
    def log_message(self, *_): pass
    def reply(self, status, content, headers=None):
        if isinstance(content, (dict, list)): content = json.dumps(content).encode()
        if isinstance(content, str): content = content.encode()
        self.send_response(status)
        for key, value in (headers or {}).items(): self.send_header(key, value)
        self.send_header('Content-Length', str(len(content)))
        self.end_headers()
        self.wfile.write(content)
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        args = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('arg', [])
        self.server.requests.append((self.command, self.path, args, body))
        if args[:1] == ['-lc'] and self.server.cleanup_delay:
            time.sleep(self.server.cleanup_delay)
        if self.path.startswith(AGENT_PATH + '?') and args == ['sessions', '--json']:
            self.reply(200, self.server.agent_sessions, {'X-Exit-Code': '0'})
        elif args[:1] == ['ls']:
            self.reply(200, self.server.terminals, {'X-Exit-Code': '0'})
        elif args[:1] == ['new']:
            name = args[args.index('--name') + 1]
            command = args[args.index('--') + 1:] if '--' in args else []
            self.server.terminals.append({'name': name, 'command': command, 'state': 'running',
                                          'exit_code': None, 'labels': {}, 'created_ms': 0, 'detached_ms': None})
            self.reply(200, {'name': name}, {'X-Exit-Code': '0'})
        elif args[:1] == ['get']:
            terminal = next((terminal for terminal in self.server.terminals if terminal['name'] == args[1]), None)
            if terminal is None:
                self.reply(200, b'terminal: no terminal\n', {'X-Exit-Code': '3'})
            else:
                self.reply(200, terminal, {'X-Exit-Code': '0'})
        elif args[:1] == ['kill']:
            for terminal in self.server.terminals:
                if terminal['name'] == args[1]: terminal['state'] = 'exited'
            self.reply(200, b'', {'X-Exit-Code': '0'})
        elif args[:1] == ['rm']:
            self.server.terminals = [terminal for terminal in self.server.terminals if terminal['name'] != args[1]]
            self.reply(200, b'', {'X-Exit-Code': '0'})
        else:
            self.reply(200, b'', {'X-Exit-Code': '0'})
    def do_GET(self):
        if self.server.upgrade_refusal is not None:
            status, headers = self.server.upgrade_refusal
            self.send_response(status)
            for key, value in headers.items(): self.send_header(key, value)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        if self.headers.get('Upgrade', '').lower() != 'websocket':
            self.reply(404, b'')
            return
        key = (self.headers.get('Sec-WebSocket-Key') or '').encode()
        accept = base64.b64encode(hashlib.sha1(key + b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
        self.connection.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                                b'Sec-WebSocket-Accept: ' + accept + b'\r\n\r\n')
        self.server.paths.append(self.path)
        try:
            self.server.on_websocket(self.connection)
        except (OSError, ValueError):
            pass
        self.close_connection = True

class ShellServer(LocalServer):
    daemon_threads = True
    def __init__(self):
        super().__init__(('127.0.0.1', 0), ShellHandler)
        self.requests = []
        self.paths = []
        self.terminals = []
        self.agent_sessions = []
        self.on_websocket = lambda connection: None
        self.upgrade_refusal = None
        self.cleanup_delay = 0

def abort_connection(stream):
    # An RST makes the drop unmistakable instead of a graceful close handshake.
    stream.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii', 1, 0))

# The local modes that a full-screen TUI can leave on: a reset must turn each off on a lost connection and on exit.
TERMINAL_RESET = (
    b'\x1b[?1000l\x1b[?1001l\x1b[?1002l\x1b[?1003l\x1b[?1005l\x1b[?1006l\x1b[?1015l'
    b'\x1b[?1004l\x1b[?2004l\x1b[<u\x1b[=0;1u\x1b[?25h\x1b[?1049l\x1b[?1047l\x1b[?47l')

class Fixture(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *_): pass
    def do_GET(self): self.respond()
    def do_POST(self): self.respond()
    def do_PUT(self): self.respond()
    def do_PATCH(self): self.respond()
    def do_DELETE(self): self.respond()
    def reply(self, status, headers, content):
        if isinstance(content, (dict, list)): content = json.dumps(content).encode()
        if isinstance(content, str): content = content.encode()
        self.send_response(status)
        for key, value in headers.items(): self.send_header(key, value)
        self.send_header('Connection', 'close')
        self.close_connection = True
        self.send_header('Content-Length', str(len(content)))
        self.end_headers()
        self.wfile.write(content)
    def respond(self):
        body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        host = self.headers.get('Host') or ('127.0.0.1:' + str(self.server.server_port))
        origin = 'http://' + host
        path = urllib.parse.urlsplit(self.path).path
        if self.command == 'GET' and path == '/.well-known/oauth-protected-resource':
            self.reply(200, {}, {'resource': origin, 'authorization_servers': [origin]})
            return
        if self.command == 'GET' and path == '/.well-known/oauth-authorization-server':
            self.reply(200, {}, {'issuer': origin, 'token_endpoint': origin + '/oauth2/token',
                                 'revocation_endpoint': origin + '/oauth2/revoke',
                                 'device_authorization_endpoint': origin + '/device/code'})
            return
        if self.command == 'POST' and path == '/oauth2/token':
            fields = urllib.parse.parse_qs(body.decode())
            self.server.token_requests.append((path, {k.lower(): v for k, v in self.headers.items()}, fields))
            token = 'fixture-grant' if 'authorization_details' in fields else 'fixture-key'
            self.reply(200, {}, {'access_token': token, 'token_type': 'Bearer', 'expires_in': 900})
            return
        if self.command == 'POST' and path == '/oauth2/revoke':
            fields = urllib.parse.parse_qs(body.decode())
            self.server.revocations.append((path, {k.lower(): v for k, v in self.headers.items()}, fields))
            self.reply(200, {}, {})
            return
        self.server.requests.append((self.command, self.path, dict(self.headers), body))
        if not self.path.startswith('/device/') and self.headers.get('authorization') not in self.server.authorizations:
            self.send_error(401)
            return
        # A test that serves terminals sets server.on_websocket(path, connection); the connection closes when it returns.
        on_websocket = getattr(self.server, 'on_websocket', None)
        if self.headers.get('Upgrade', '').lower() == 'websocket' and on_websocket is not None:
            key = (self.headers.get('Sec-WebSocket-Key') or '').encode()
            accept = base64.b64encode(hashlib.sha1(key + b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
            self.connection.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                                    b'Sec-WebSocket-Accept: ' + accept + b'\r\n\r\n')
            on_websocket(self.path, self.connection)
            self.close_connection = True
            return
        status, headers, content = self.server.route(self.command, self.path, body)
        if isinstance(content, (dict, list)): content = json.dumps(content).encode()
        if isinstance(content, str): content = content.encode()
        self.send_response(status)
        for key, value in headers.items(): self.send_header(key, value)
        self.send_header('Connection', 'close')
        self.close_connection = True
        self.send_header('Content-Length', str(len(content)))
        self.end_headers()
        self.wfile.write(content)

class Capture(http.server.BaseHTTPRequestHandler):
    """The PostHog capture endpoint of a test: every POST is recorded and answered 200."""
    protocol_version = 'HTTP/1.1'
    def log_message(self, *_): pass
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        self.server.posts.append((self.path, dict(self.headers), body))
        self.server.received.set()
        if self.server.delay:
            time.sleep(self.server.delay)
        try:
            self.send_response(self.server.status)
            self.send_header('Content-Length', '0')
            self.send_header('Connection', 'close')
            self.end_headers()
        except (BrokenPipeError, ConnectionResetError):
            # The captured sender may have reached its timeout before this delayed answer.
            pass
        self.close_connection = True


class RuntimeFixture(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(remove_home, self.home)
        self.server = LocalServer(('127.0.0.1', 0), Fixture)
        self.server.requests = []
        self.server.token_requests = []
        self.server.revocations = []
        self.server.authorizations = {'Bearer fixture-key'}
        self.server.route = lambda method,path,body: (200, {}, {'id': ID, 'state': 'running', 'created_ms': 0})
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        origin = 'http://127.0.0.1:' + str(self.server.server_port)
        self.environment = {**os.environ, 'SI_CONFIG_DIR': self.home.name, 'SI_API_KEY': 'si_key_abcdefghijklmnopqrst.fixture-secret', 'SI_API_URL': origin, 'SI_TEST_SVM_ORIGIN': origin, 'SI_TEST_DOWNLOAD_ORIGIN': 'http://127.0.0.1:1', 'SI_TELEMETRY': '0', 'SI_TEST_SVM_IDENTITY_PATH': '/nonexistent/si-identity', 'NO_COLOR': '1'}
        # A fresh cache keeps the update notice out of these commands and keeps the background refresh off the network.
        (pathlib.Path(self.home.name)/'latest.json').write_text(json.dumps({'checked_at': int(time.time()), 'version': VERSION}))
        # The developer's environment and SSH session must not change the paths or the output that a test asserts.
        for name in ['SI_PROJECT', 'SI_JSON', 'SSH_CONNECTION', 'SSH_TTY', 'SI_TELEMETRY_URL', 'SI_FEEDBACK_SURVEY_ID', 'DO_NOT_TRACK', 'CI', 'SI_TIMING', 'SI_DIAG', 'CLAUDECODE', 'CURSOR_AGENT', 'CODEX_THREAD_ID', 'GEMINI_CLI']:
            self.environment.pop(name, None)

    def run_cli(self, *args, input=b'', code=0, piped=False, cwd=None, stderr_pty=False, environment=None, columns=None):
        env = {**self.environment, **(environment or {})}
        if piped:
            process = run([BINARY, *args], input=input, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=4, cwd=cwd)
        else:
            # Most assertions are the text of a terminal user; a pipe is the JSON surface, tested explicitly.
            master, slave = pty.openpty()
            if columns is not None:
                fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, columns, 0, 0))
            attributes = termios.tcgetattr(slave)
            attributes[1] &= ~termios.OPOST
            termios.tcsetattr(slave, termios.TCSANOW, attributes)
            stderr_master = stderr_slave = None
            if stderr_pty:
                stderr_master, stderr_slave = pty.openpty()
                stderr_attributes = termios.tcgetattr(stderr_slave)
                stderr_attributes[1] &= ~termios.OPOST
                termios.tcsetattr(stderr_slave, termios.TCSANOW, stderr_attributes)
            process = spawn([BINARY, *args], stdin=subprocess.PIPE if input else subprocess.DEVNULL,
                            stdout=slave, stderr=stderr_slave if stderr_pty else subprocess.PIPE, env=env, cwd=cwd)
            output = []
            error_output = []
            def drain():
                while True:
                    try: chunk = os.read(master, 65536)
                    except OSError: break
                    if not chunk: break
                    output.append(chunk)
            reader = threading.Thread(target=drain)
            reader.start()
            if stderr_pty:
                def drain_stderr():
                    while True:
                        try: chunk = os.read(stderr_master, 65536)
                        except OSError: break
                        if not chunk: break
                        error_output.append(chunk)
                stderr_reader = threading.Thread(target=drain_stderr)
                stderr_reader.start()
            def feed():
                try: process.stdin.write(input)
                except OSError: pass
                finally: process.stdin.close()
            writer = threading.Thread(target=feed) if input else None
            if writer: writer.start()
            if not stderr_pty:
                stderr = process.stderr.read()
                process.stderr.close()
            try:
                returncode = process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise
            finally:
                os.close(slave)
                if stderr_pty:
                    os.close(stderr_slave)
            reader.join(timeout=4)
            if stderr_pty:
                stderr_reader.join(timeout=4)
                os.close(stderr_master)
                stderr = b''.join(error_output)
            if writer: writer.join(timeout=4)
            os.close(master)
            process = subprocess.CompletedProcess([BINARY, *args], returncode, b''.join(output), stderr)
        if code is not None:
            self.assertEqual(process.returncode, code, process.stderr.decode())
        return process

    def complete(self, words, index, cwd=None, environment=None):
        variables = {**self.environment, 'COMPLETE': 'bash', '_CLAP_COMPLETE_INDEX': str(index),
                     '_CLAP_COMPLETE_COMP_TYPE': '9', '_CLAP_COMPLETE_SPACE': 'true', **(environment or {})}
        return run([BINARY, '--', *words], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=variables, timeout=3, cwd=cwd)

    def pty_process(self, arguments, origin, environment=None):
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        before = terminal_mode(slave)
        variables = {**self.environment, 'SI_TEST_SVM_ORIGIN': origin, **(environment or {})}
        child = spawn(arguments, stdin=slave, stdout=slave, stderr=subprocess.PIPE, env=variables)
        self.addCleanup(lambda: child.kill() if child.poll() is None else None)
        return master, slave, before, child

    def shell_pty(self, origin, environment, flags, program=True):
        arguments = [BINARY, 'svm', 'shell'] + (['--program', 'bash'] if program else []) + [*flags, ID]
        return self.pty_process(arguments, origin, environment)

    def capture_endpoint(self):
        server = LocalServer(('127.0.0.1', 0), Capture)
        server.posts = []
        server.received = threading.Event()
        server.status = 200
        server.delay = 0
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return 'http://127.0.0.1:' + str(server.server_port) + '/', server

    def telemetry_capture(self, **config):
        """Telemetry on, pointed at a local capture endpoint, with the notice already shown."""
        self.environment.pop('SI_TELEMETRY', None)
        url, server = self.capture_endpoint()
        self.environment['SI_TELEMETRY_URL'] = url
        (pathlib.Path(self.home.name)/'config.json').write_text(
            json.dumps({'api_url': self.environment['SI_API_URL'], **config}))
        return server

    def dead_endpoint(self):
        """An address whose connection is accepted and never answered: a send waits for its deadline."""
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        self.addCleanup(listener.close)
        return 'http://127.0.0.1:' + str(listener.getsockname()[1]) + '/'

    def copy_route(self, files):
        # `files` answers a file request by method and path; the SVM record and commands answer like the node.
        def route(method, path, body):
            if path.startswith('/svms/'): return 200, {}, {'id': ID, 'name': 'web', 'state': 'running'}
            if path.startswith('/bin/bash'): return 200, {'X-Exit-Code': '0'}, b''
            return files(method, path, body)
        self.server.route = route

    def shell_server(self):
        server = ShellServer()
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server, 'http://127.0.0.1:' + str(server.server_port)

    def shell_terminal_args(self, server, command):
        return [args for _,_,args,_ in server.requests if args[:1] == [command]]

# --- W2 ---
ERROR_MESSAGES["svm_not_found"] = "This SVM does not exist."

# --- W3 ---
def run_with_terminal_answer(arguments, environment, answer):
    import select
    master, slave = pty.openpty()
    process = spawn(arguments, stdin=slave, stdout=slave, stderr=slave, env=environment)
    os.close(slave)
    output = b''
    try:
        deadline = time.monotonic() + 3
        while b'[y/N]' not in output and time.monotonic() < deadline:
            ready, _, _ = select.select([master], [], [], max(0, deadline - time.monotonic()))
            if not ready:
                break
            output += os.read(master, 4096)
        os.write(master, answer)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            ready, _, _ = select.select([master], [], [], max(0, deadline - time.monotonic()))
            if not ready:
                break
            try:
                chunk = os.read(master, 4096)
            except OSError:
                break
            if not chunk:
                break
            output += chunk
        returncode = process.wait(timeout=3)
    finally:
        os.close(master)
        if process.poll() is None:
            process.kill()
            process.wait()
    return returncode, output


def remove_home(home):
    # A detached si child (the cleanup of a generated terminal) can still write its cache for a moment after the command exits.
    deadline = time.monotonic() + 3
    while True:
        try:
            home.cleanup()
            return
        except OSError as error:
            if error.errno != errno.ENOTEMPTY or time.monotonic() > deadline:
                raise
            time.sleep(.05)
