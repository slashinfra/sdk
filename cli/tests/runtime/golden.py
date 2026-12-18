"""Golden CLI cases: run with SI_GOLDEN_UPDATE=1 to rewrite each file from the current output."""
import os
import pathlib
import shlex

from .fixture import MESSAGE_A, error_body, message_envelope, message_summaries, svm_detail, svm_rows

GOLDEN_DIR = pathlib.Path(__file__).resolve().parents[1] / 'golden'


def parse_golden(text):
    lines = text.splitlines(keepends=True)
    command = lines[0][2:].rstrip('\n')
    exit_line = lines[1].rstrip('\n')
    assert exit_line.startswith('exit ')
    exit_code = int(exit_line.split()[1])
    assert lines[2] == '--- stdout\n'
    split = lines.index('--- stderr\n', 3)
    stdout = ''.join(lines[3:split])
    stderr = ''.join(lines[split + 1:])
    return command, exit_code, stdout, stderr


def format_golden(command, exit_code, stdout, stderr):
    return f'$ {command}\nexit {exit_code}\n--- stdout\n{stdout}--- stderr\n{stderr}'


class GoldenMixin:
    def test_golden_files(self):
        update = os.environ.get('SI_GOLDEN_UPDATE') == '1'
        files = sorted(GOLDEN_DIR.glob('*.txt'))
        self.assertTrue(files, 'no golden files')
        identity = pathlib.Path(self.home.name) / 'si-identity'
        identity.write_text('#!/bin/sh\n[ "$1" = "--audience" ] || exit 1\necho fixture-assertion\n')
        identity.chmod(0o755)
        self.golden_case = None
        def route(method, path, body):
            if path.startswith('/svms?'):
                return 200, {}, {'svms': svm_rows(), 'next_cursor': None}
            if method == 'GET' and path in ('/svms/web', '/svms/self'):
                if self.golden_case == 'email-off':
                    detail = svm_detail()
                    detail['inbox'] = {**detail['inbox'], 'enabled': False}
                    return 200, {}, detail
                if self.golden_case == 'empty':
                    return 200, {}, svm_detail(name=None, region=None, ports=[], permissions=[],
                                               toolsets=[], labels={}, github=None)
                return 200, {}, svm_detail()
            base_path = path.split('?', 1)[0]
            if method == 'GET' and base_path in ('/svms/web/messages', '/svms/self/messages'):
                messages = [] if self.golden_case == 'empty-messages' else message_summaries()
                return 200, {}, {'messages': messages}
            if method == 'GET' and (base_path.startswith('/svms/web/messages/') or base_path.startswith('/svms/self/messages/')):
                if base_path.endswith('/raw'):
                    return 200, {'Content-Type': 'message/rfc822'}, b'From: alice@example.com\r\n\r\nPlease pay by Friday.\r\n'
                if '/attachments/' in base_path:
                    return 200, {'Content-Type': 'application/pdf'}, b'PDFDATA'
                return 200, {}, message_envelope()
            if method == 'POST' and base_path.endswith('/ack'):
                return 204, {}, b''
            if method == 'POST' and base_path.endswith('/reply'):
                return 400, {}, error_body('reply_unsupported')
            if method == 'POST' and base_path.startswith('/svms/') and base_path.endswith('/messages'):
                return 201, {}, {'id': MESSAGE_A}
            if method == 'PUT' and path.startswith('/svms/'):
                return 200, {}, {'id': '0123456789', 'name': 'web', 'state': 'running', 'created_ms': 0}
            if method == 'GET' and path.startswith('/svms/'):
                return 200, {}, {'id': '0123456789', 'name': 'web', 'state': 'running', 'created_ms': 0}
            return 200, {}, {'id': '0123456789', 'state': 'running', 'created_ms': 0}
        self.server.route = route
        for file in files:
            with self.subTest(golden=file.name):
                command, exit_code, stdout, stderr = parse_golden(file.read_text())
                words = shlex.split(command)
                overrides = {}
                while words and '=' in words[0] and words[0].split('=', 1)[0].replace('_', '').isalnum() and words[0][0].isupper():
                    key, value = words.pop(0).split('=', 1)
                    overrides[key] = value.replace('@HOME@', self.home.name)
                self.golden_case = overrides.get('SI_TEST_GOLDEN_CASE')
                self.assertEqual(words.pop(0), 'si')
                if update:
                    result = self.run_cli(*words, code=None, piped=True, environment=overrides)
                    file.write_text(format_golden(command, result.returncode, result.stdout.decode(), result.stderr.decode()))
                else:
                    result = self.run_cli(*words, code=exit_code, piped=True, environment=overrides)
                    self.assertEqual(result.stdout.decode(), stdout, 'stdout')
                    self.assertEqual(result.stderr.decode(), stderr, 'stderr')
