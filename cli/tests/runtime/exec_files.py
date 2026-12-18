import json
import os
import pathlib
import select
import shlex
import socket
import subprocess
import threading
import time
import urllib

from .fixture import (
    AGENT_PATH,
    BINARY,
    ERRORS_PAGE,
    ERROR_MESSAGES,
    HOME,
    ID,
    api_error,
    error_body,
    run,
    spawn,
)


class ExecFilesMixin:
    def test_exec_bytes_status_and_query(self):
        self.server.route = lambda *args: (200, {'X-Exit-Code': '7'}, b'\x00output\xff')
        self.assertEqual(self.run_cli('svm', 'exec', ID, '--cwd', '/tmp/a b', '--env', 'FOO=one=two', '--env', 'BAR=', '--', 'printf', '%s', 'a&b', input=b'input\x00', code=7).stdout, b'\x00output\xff')
        method,path,headers,body = self.server.requests[-1]
        self.assertEqual(body,b'input\x00')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(path).query), {'arg':['printf','%s','a&b'],'cwd':['/tmp/a b'],'env':['FOO=one=two','BAR=']})
        self.assertEqual(method,'POST')
        self.server.route = lambda *args: (200, {}, b'output')
        self.assertIn(b'did not report an exit code', self.run_cli('svm', 'exec',ID,'--','true',code=1).stderr)

    def test_cwd_resolves_like_cp_and_names_a_missing_directory(self):
        def route(method, path, body):
            if method == 'POST' and path.startswith('/usr/bin/job?') and 'arg=wait' in path:
                return 200, {'X-Exit-Code': '0'}, b'done'
            if method == 'POST' and path.startswith('/usr/bin/job?'):
                return 200, {}, b'12\n'
            if method == 'POST' and path.startswith(('/usr/bin/env', '/bin/bash')):
                return 200, {'X-Exit-Code': '0'}, b''
            if method == 'PUT':
                return 200, {}, b''
            if path.endswith('.log'):
                offset = next((headers.get('range', 'bytes=0-') for _,p,headers,_ in reversed(self.server.requests) if p.endswith('.log')), 'bytes=0-')
                return (200, {}, b'agent result') if offset == 'bytes=0-' else (416, {}, b'')
            return 404, {}, error_body('not_found')
        self.server.route = route
        cwd_of = lambda path: urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get('cwd')
        for cwd, sent in [('site', HOME + '/site'), ('~/site', HOME + '/site'), ('~', HOME), ('/srv', '/srv')]:
            with self.subTest(command='exec', cwd=cwd):
                self.run_cli('svm', 'exec', ID, '--cwd', cwd, '--', 'pwd')
                self.assertEqual(cwd_of(self.server.requests[-1][1]), [sent])
        for cwd, sent in [('site', HOME + '/site'), ('~', HOME), ('/srv', '/srv')]:
            with self.subTest(command='job start', cwd=cwd):
                self.run_cli('svm', 'job', 'start', ID, '--cwd', cwd, '-c', 'pwd')
                self.assertEqual(cwd_of(self.server.requests[-1][1]), [sent])
        for cwd, sent in [('site', HOME + '/site'), ('~', HOME), ('/srv', '/srv')]:
            with self.subTest(command='agent run', cwd=cwd):
                self.run_cli('svm', 'agent', 'run', ID, '--agent', 'claude', '--cwd', cwd, '--', 'hi')
                started = next(body for method, path, _, body in reversed(self.server.requests)
                               if method == 'POST' and 'arg=-q' in path)
                argv = shlex.split(started.decode().split(' -- "$(cat ', 1)[0])
                self.assertEqual(argv, [AGENT_PATH, 'run', '--agent', 'claude', '--cwd', sent])
        def missing(method, path, body):
            cwd = cwd_of(path)[0]
            return 404, {'x-si-error': 'not_found'}, f'svm: cd: {cwd}: No such file or directory (not_found)\n'
        self.server.route = missing
        failed = self.run_cli('svm', 'exec', ID, '--cwd', '/srv', '--', 'pwd', code=2)
        self.assertEqual(failed.stderr,
                         f'error: no directory /srv in the SVM; its home is {HOME} (invalid_arguments)\n'
                         '  fix: run si svm exec --help\n'
                         '  docs: https://slashinfra.com/docs/cli/svm.md\n'.encode())
        failed = self.run_cli('svm', 'job', 'start', ID, '--cwd', 'site', '-c', 'pwd', code=2)
        self.assertEqual(failed.stderr,
                         f'error: no directory {HOME}/site in the SVM; its home is {HOME} (invalid_arguments)\n'
                         '  fix: run si svm job start --help\n'
                         '  docs: https://slashinfra.com/docs/cli/svm.md\n'.encode())

    def test_exec_leaves_an_open_socket_stdin_unread(self):
        # A CI runner or a service manager can hand si a standard input that never ends: exec sends at once instead of waiting for its end.
        self.server.route = lambda *args: (200, {'X-Exit-Code': '0'}, b'done')
        held, given = socket.socketpair()
        self.addCleanup(held.close)
        try:
            process = run([BINARY, 'svm', 'exec', ID, '--', 'true'], stdin=given, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          env=self.environment, timeout=4)
        finally:
            given.close()
        self.assertEqual((process.returncode, process.stdout), (0, b'done'), process.stderr.decode())
        self.assertEqual(self.server.requests[-1][3], b'')
        # A pipe is still the command's input.
        self.assertEqual(self.run_cli('svm', 'exec', ID, '--', 'cat', input=b'piped', piped=True).stdout, b'done')
        self.assertEqual(self.server.requests[-1][3], b'piped')

    def test_svc(self):
        self.run_cli('svm', 'default', ID)
        rows = [{'name': 'web', 'state': 'running', 'pid': 12, 'restarts': 0, 'port': 3000,
                 'command': ['python3', '-m', 'http.server'], 'dir': '/srv', 'env': {'A': '1'}, 'needs': ['db']}]
        def route(method, path, body):
            args = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get('arg', [])
            if args[:1] == ['ls']:
                return 200, {'X-Exit-Code': '0'}, json.dumps(rows)
            if args[:1] == ['get']:
                return 200, {'X-Exit-Code': '0'}, json.dumps(rows[0])
            if args[:1] == ['logs']:
                return 200, {'X-Exit-Code': '0'}, b'log line\n'
            if args[:1] == ['rm']:
                return 200, {'X-Exit-Code': '0'}, b'web removed\n'
            if args[:1] == ['stop'] and args[1:] == ['web'] and getattr(self, '_stop_missing', False):
                return 200, {'X-Exit-Code': '3'}, b'not running\n'
            return 200, {'X-Exit-Code': '0'}, b'web running\n'
        self.server.route = route
        output = self.run_cli('svm', 'service', 'ls')
        self.assertEqual(output.stdout.decode().splitlines()[0].split(), ['name', 'state', 'pid', 'restarts', 'port'])
        self.assertEqual(output.stdout.decode().splitlines()[1].split(), ['web', 'running', '12', '0', '3000'])
        method, path, _, body = self.server.requests[-1]
        self.assertEqual((method, urllib.parse.urlsplit(path).path, body), ('POST', '/usr/bin/svc', b''))
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(path).query), {'arg': ['ls', '--json']})
        self.assertEqual(json.loads(self.run_cli('svm', 'service', 'ls', ID, '--json', piped=True).stdout), rows)
        self.assertEqual(self.run_cli('svm', 'service', 'get', ID, 'web').stdout.decode().splitlines()[1].split(),
                         ['web', 'running', '12', '0', '3000'])
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'service', 'get', ID, 'web').stdout), rows[0])
        # the old leading-SVM form stays accepted
        self.run_cli('svm', 'service', ID, 'start', 'web')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['start', 'web']})
        self.run_cli('svm', 'service', 'start', ID, 'web')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['start', 'web']})
        self.run_cli('svm', 'service', 'add', ID, 'web', '--port', '3000', '--needs', 'db', '--dir', '/srv', '--env', 'A=1',
                     '--', 'python3', '-m', 'http.server')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query),
                         {'arg': ['add', 'web', '--port', '3000', '--needs', 'db', '--dir', '/srv', '--env', 'A=1',
                                  '--', 'python3', '-m', 'http.server']})
        self.run_cli('svm', 'service', 'logs', 'web')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['logs', 'web']})
        self.assertEqual(self.run_cli('svm', 'service', 'logs', 'web').stdout, b'log line\n')
        self.run_cli('svm', 'service', ID, 'logs', 'web', '-f')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['logs', 'web', '-f']})
        self.run_cli('svm', 'service', ID, 'restart', 'web')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['restart', 'web']})
        self.run_cli('svm', 'service', ID, 'rm', 'web')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query), {'arg': ['rm', 'web']})
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'service', ID, 'rm', 'web').stdout),
                         {'id': ID, 'name': 'web', 'deleted': True})
        self._stop_missing = True
        self.assertEqual(self.run_cli('svm', 'service', ID, 'stop', 'web', code=3).stdout, b'not running\n')

    def test_usage_errors(self):
        for args in [['svm','exec',ID],['svm','exec',ID,'-c','true','--','true'],['svm','exec',ID,'--timeout','0','--','true'],['svm','cp','a','b'],['svm','cp','-r','-',ID+':x'],['svm','job','wait',ID,'bad']]:
            with self.subTest(args=args):
                error = json.loads(self.run_cli('--json',*args,code=2).stderr)
                self.assertIsInstance(error['error'],str)
                self.assertGreater(len(error['error']),10)

    def test_file_transfers(self):
        self.server.route = lambda *args: (200,{},b'download\x00\xff')
        self.assertEqual(self.run_cli('svm', 'cp',ID+':a b','-').stdout,b'download\x00\xff')
        self.assertEqual(self.server.requests[-1][1],HOME + '/a%20b')
        self.assertEqual({key.lower():value for key,value in self.server.requests[-1][2].items()}.get('accept'),'application/json')
        self.run_cli('svm', 'cp','-',ID+':x',input=b'upload\x00')
        self.assertEqual(self.server.requests[-1][3],b'upload\x00')
        # The gate answers a client that does not ask for JSON with plain text, which would read as an internal error.
        self.assertEqual({key.lower():value for key,value in self.server.requests[-1][2].items()}.get('accept'),'application/json')
        path = pathlib.Path(self.home.name)/'file with spaces'
        self.run_cli('svm', 'cp',ID+':file',str(path))
        self.assertEqual(path.read_bytes(),b'download\x00\xff')
        self.server.route = lambda *args: (403,{},error_body('forbidden'))
        self.assertIn(b'error: This request is not allowed. (forbidden)',self.run_cli('svm', 'cp',ID+':file','-',code=3).stderr)
        # A command asks `/bin/bash` for the plain result: `Accept: application/json` would switch it to the JSON result format.
        self.server.route = lambda *args: (200,{'X-Exit-Code':'0'},b'')
        self.run_cli('svm', 'exec',ID,'-c','true')
        self.assertNotEqual({key.lower():value for key,value in self.server.requests[-1][2].items()}.get('accept'),'application/json')

    def test_copy_into_a_directory_keeps_the_file_name(self):
        def route(method, path, body):
            if path.startswith('/svms/'): return 200, {}, {'id': ID, 'name': 'web', 'state': 'running'}
            return (201, {}, b'') if method == 'PUT' else (200, {}, b'remote bytes')
        self.server.route = route
        local = pathlib.Path(self.home.name)
        (local/'a.md').write_bytes(b'notes')
        self.run_cli('svm', 'cp', 'a.md', 'web:/dir/', cwd=local)
        self.assertEqual(self.server.requests[-1][:2], ('PUT', '/dir/a.md'))
        self.assertEqual(self.server.requests[-1][3], b'notes')
        self.run_cli('svm', 'cp', 'web:/f', '.', cwd=local)
        self.assertEqual(self.server.requests[-1][:2], ('GET', '/f'))
        self.assertEqual((local/'f').read_bytes(), b'remote bytes')
        self.run_cli('svm', 'cp', 'web:/f', 'out/', cwd=local)
        self.assertEqual((local/'out'/'f').read_bytes(), b'remote bytes')
        before = len(self.server.requests)
        refused = self.run_cli('svm', 'cp', '-', 'web:/tmp/', input=b'hi', code=2)
        self.assertEqual(refused.stderr,
                         b'error: a copy from stdin needs a file name, such as build-1:/tmp/hi.txt (invalid_arguments)\n'
                         b'  fix: run si svm cp --help\n'
                         b'  docs: https://slashinfra.com/docs/cli/svm.md\n')
        self.assertEqual(len(self.server.requests), before)

    def test_copy_into_an_existing_directory_keeps_the_name(self):
        local = pathlib.Path(self.home.name)
        (local/'a.md').write_bytes(b'notes')
        refused = (409, {}, error_body('is_a_directory'))
        self.copy_route(lambda method, path, body: refused if path in ('/dir', '/dir/') else (201, {}, b''))
        for target, puts in [('/dir', ['/dir', '/dir/a.md']), ('/f', ['/f'])]:
            with self.subTest(target=target):
                self.server.requests.clear()
                self.run_cli('svm', 'cp', 'a.md', 'web:' + target, cwd=local)
                self.assertEqual([(path, body) for method, path, _, body in self.server.requests if method == 'PUT'],
                                 [(path, b'notes') for path in puts])
        refused_stdin = self.run_cli('svm', 'cp', '-', 'web:/dir', input=b'hi', code=2)
        self.assertEqual(refused_stdin.stderr,
                         b'error: a copy from stdin needs a file name, such as build-1:/tmp/hi.txt (invalid_arguments)\n'
                         b'  fix: run si svm cp --help\n'
                         b'  docs: https://slashinfra.com/docs/cli/svm.md\n')

    def test_copy_of_a_remote_directory_needs_recursive(self):
        local = pathlib.Path(self.home.name)
        self.copy_route(lambda method, path, body: (200, {'Content-Type': 'application/json'}, [{'name': 'a', 'type': 'file'}]))
        refused = self.run_cli('svm', 'cp', 'web:/d', 'out.txt', code=1, cwd=local)
        self.assertEqual(refused.stderr,
                         b'error: web:/d is a directory; copy it with si svm cp -r (cli_error)\n'
                         b'  fix: retry; if it repeats, run si feedback "web:/d is a directory; copy it with si svm cp -r"\n'
                         b'  docs: https://slashinfra.com/docs/reference/errors.md#cli_error\n')
        self.assertFalse((local/'out.txt').exists())

    def test_recursive_upload_nests_in_an_existing_directory(self):
        local = pathlib.Path(self.home.name)
        (local/'site').mkdir()
        (local/'site'/'index.html').write_bytes(b'<p>')
        self.copy_route(lambda method, path, body: (201, {}, b''))
        for source, nesting in [('./site', 'if [ -d "$dest" ]; then dest="$dest"/\'site\'; fi; '), ('.', '')]:
            with self.subTest(source=source):
                self.server.requests.clear()
                self.run_cli('svm', 'cp', '-r', source, 'web:/x', cwd=local)
                archive = next(path for method, path, _, _ in self.server.requests if method == 'PUT')
                command = next(urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)['arg'][1]
                               for method, path, _, _ in self.server.requests if path.startswith('/bin/bash'))
                self.assertEqual(command, f"dest='/x'; {nesting}mkdir -p \"$dest\" && tar -xzf '{archive}' -C \"$dest\"; code=$?; rm -f '{archive}'; exit $code")

    def test_recursive_download_nests_in_an_existing_directory(self):
        import io, tarfile
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode='w:gz') as tree:
            info = tarfile.TarInfo('./test.txt')
            info.size = len(b'tree bytes')
            tree.addfile(info, io.BytesIO(b'tree bytes'))
        self.copy_route(lambda method, path, body: (200, {'Content-Type': 'application/gzip', 'Accept-Ranges': 'bytes'}, buffer.getvalue()))
        local = pathlib.Path(self.home.name)
        (local/'existing').mkdir()
        for destination, landed in [('existing', local/'existing'/'x'/'test.txt'), ('fresh', local/'fresh'/'test.txt')]:
            with self.subTest(destination=destination):
                self.run_cli('svm', 'cp', '-r', 'web:/x', destination, cwd=local)
                self.assertEqual(landed.read_bytes(), b'tree bytes')

    def test_copy_names_the_local_path_and_shows_examples(self):
        refused = self.run_cli('svm', 'cp', './missing.md', ID + ':/tmp/', code=1, cwd=self.home.name)
        self.assertEqual(refused.stderr,
                         b'error: ./missing.md: no such file or directory (invalid_arguments)\n'
                         b'  fix: Check the local path.\n'
                         b'  docs: https://slashinfra.com/docs/cli/svm.md\n')
        self.assertEqual(self.server.requests, [])
        help = self.run_cli('svm', 'cp', '--help').stdout.decode()
        self.assertIn('The SVM side is <svm>:<path>, as in scp.', help)
        self.assertIn('echo hi | si svm cp - build-1:/tmp/hi.txt', help)
        usage = self.run_cli('svm', 'cp', 'a', 'b', code=2)
        self.assertEqual(usage.stderr.decode(),
                         f'error: one side must be an SVM path, such as build-1:{HOME}/; got "a" and "b". In zsh write ${{SVM}}:path: $SVM:s is a zsh modifier (invalid_arguments)\n'
                         '  fix: run si svm cp --help\n'
                         '  docs: https://slashinfra.com/docs/cli/svm.md\n')

    def test_copy_without_a_colon_names_both_operands(self):
        refused = self.run_cli('svm', 'cp', 'index.html', 'hello-world-3', code=2)
        self.assertIn(b'got "index.html" and "hello-world-3"', refused.stderr)
        self.assertIn(b'In zsh write ${SVM}:path: $SVM:s is a zsh modifier', refused.stderr)

    def test_copy_remote_home_tilde_is_the_guest_home(self):
        self.copy_route(lambda method, path, body: (200, {}, b'bytes'))
        self.assertEqual(self.run_cli('svm', 'cp', 'web:~/.config/a', '-').stdout, b'bytes')
        self.assertEqual(self.server.requests[-1][1], HOME + '/.config/a')

    def test_copy_missing_remote_paths_name_the_path(self):
        def route(method, path, body):
            if path == '/svms/web': return 200, {}, {'id': ID, 'name': 'web', 'state': 'running'}
            return 404, {'Content-Type': 'application/json'}, error_body('not_found')
        self.server.route = route
        local = pathlib.Path(self.home.name)
        (local/'a.md').write_bytes(b'notes')
        upload = self.run_cli('svm', 'cp', 'a.md', f'web:{HOME}/.config/bash', cwd=local, code=1)
        upload_message = f'web:{HOME}/.config/bash: no such directory; create it with si svm exec web -- mkdir -p {HOME}/.config'
        self.assertEqual(upload.stderr,
                         f'error: {upload_message} (cli_error)\n'
                         f'  fix: retry; if it repeats, run si feedback "{upload_message}"\n'
                         '  docs: https://slashinfra.com/docs/reference/errors.md#cli_error\n'.encode())
        download = self.run_cli('svm', 'cp', f'web:{HOME}/.config/bash', '.', cwd=local, code=1)
        download_message = f'web:{HOME}/.config/bash: no such file'
        self.assertEqual(download.stderr,
                         f'error: {download_message} (cli_error)\n'
                         f'  fix: retry; if it repeats, run si feedback "{download_message}"\n'
                         '  docs: https://slashinfra.com/docs/reference/errors.md#cli_error\n'.encode())

    def test_jobs(self):
        def route(method,path,body):
            if method == 'GET' and path == '/svms/web':
                return 200, {}, {'id': ID, 'name': 'web', 'host': 'web-k4m2.slashinfra.dev', 'state': 'running'}
            return 200,{'X-Exit-Code':'0'},b'12\n' if urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get('arg') == ['-q'] else b'job output\n'
        self.server.route = route
        started = self.run_cli('svm', 'job','start',ID,'-c','echo test','--env','FOO=job', stderr_pty=True)
        self.assertEqual(started.stdout,b'12\n')
        self.assertEqual(started.stderr,b'job 12 started; si svm job logs 12 -f follows it, si svm job wait 12 waits for it\n')
        self.assertEqual(self.server.requests[-1][3],b'echo test')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query).get('env'),['FOO=job'])
        quiet = self.run_cli('svm', 'job','start',ID,'-c','echo test')
        self.assertEqual((quiet.stdout, quiet.stderr), (b'12\n', b''))
        piped = self.run_cli('svm', 'job','start',ID,'-c','echo test', piped=True)
        self.assertEqual((piped.stdout, piped.stderr), (b'12\n', b''))
        as_json = self.run_cli('svm', 'job','start',ID,'-c','echo test','--json')
        self.assertEqual((json.loads(as_json.stdout), as_json.stderr), ({'svm': ID, 'job': 12}, b''))
        named_json = self.run_cli('svm', 'job','start','web','-c','echo test','--json')
        self.assertEqual((json.loads(named_json.stdout), named_json.stderr), ({'svm': 'web', 'job': 12}, b''))
        for command in ['ls','kill','wait','logs']:
            args = ['svm','job',command,ID] + ([] if command == 'ls' else ['12'])
            self.assertEqual(self.run_cli(*args).stdout,b'job output\n')
        self.server.route = lambda *args: (200,{'X-Exit-Code':'9'},b'failed\n')
        self.assertEqual(self.run_cli('svm', 'job','wait',ID,'12',code=9).stdout,b'failed\n')

    def test_followed_job_log_exits_zero_and_remote_failures(self):
        def route(method,path,body):
            if 'arg=wait' in path: return 200,{'X-Exit-Code':'9'},b'failed'
            latest = self.server.requests[-1][2].get('range','bytes=0-')
            return (200,{},b'log bytes') if latest == 'bytes=0-' else (416,{},b'')
        self.server.route = route
        self.assertEqual(self.run_cli('svm', 'job','logs',ID,'12','--follow').stdout,b'log bytes')
        for status,code,expected in [(403,'forbidden',3),(404,'not_found',4),(429,'too_many_requests',75),(503,'svm_unreachable',75)]:
            with self.subTest(status=status):
                self.server.route = lambda *args: (status,{'Retry-After':'0'},error_body(code))
                self.assertIn(('error: '+ERROR_MESSAGES[code]+' ('+code+')').encode(),self.run_cli('svm', 'ls',code=expected).stderr)

    def test_followed_log_failure_returns_while_job_runs(self):
        def route(method,path,body):
            if 'arg=wait' in path:
                threading.Event().wait(.1)
                return 200,{'X-Timeout':'1'},b''
            return 404, {'x-si-error': 'svm_not_found'}, b'This SVM does not exist. (svm_not_found)\n'
        self.server.route=route
        self.assertIn(b'error: This SVM does not exist. (svm_not_found)\n'
                      b'  fix: No SVM has the id "' + ID.encode() + b'" in this project.\n'
                      b'  next: si svm ls\n',
                      self.run_cli('svm', 'job','logs',ID,'12','--follow',code=4).stderr)

    def test_followed_log_flushes_partial_output_before_job_end(self):
        output_seen=threading.Event()
        def route(method,path,body):
            if 'arg=wait' in path:
                if output_seen.wait(timeout=2): return 200,{'X-Exit-Code':'0'},b'done'
                return 500,{},b'partial output was not delivered'
            offset=self.server.requests[-1][2].get('range','bytes=0-')
            return (200,{},b'partial') if offset=='bytes=0-' else (416,{},b'')
        self.server.route=route
        child=spawn([BINARY,'svm','job','logs',ID,'12','--follow'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=self.environment)
        self.addCleanup(lambda: child.kill() if child.poll() is None else None)
        ready,_,_=select.select([child.stdout],[],[],3)
        self.assertEqual(ready,[child.stdout],'partial log output must arrive while the job runs')
        self.assertEqual(os.read(child.stdout.fileno(),7),b'partial')
        output_seen.set()
        _,error=child.communicate(timeout=4)
        self.assertEqual(child.returncode,0,error)

    def test_limit_hints(self):
        self.server.route = lambda *args: (409, {}, {'error': 'You have reached the limit of SVMs.', 'code': 'svm_limit'})
        hint = 'run si svm ls, then si svm rm <svm>'
        self.assertEqual(self.run_cli('svm', 'create', '--fork', ID, '--name', 'x', code=5).stderr,
                         api_error('svm_limit', fix=hint, message='You have reached the limit of SVMs.'))
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'create', '--fork', ID, '--name', 'x', code=5).stderr),
                         {'error': 'You have reached the limit of SVMs.', 'code': 'svm_limit', 'fix': hint,
                          'docs': ERRORS_PAGE + 'svm_limit'})

    def test_limits_and_binary_stream_errors(self):
        self.assertIn(b'1 MiB limit',self.run_cli('svm', 'exec',ID,'--','cat',input=b'x'*(1024*1024+1),code=1).stderr)
        path = pathlib.Path(self.home.name)/'large'
        with path.open('wb') as file: file.truncate(95*1024*1024+1)
        self.assertIn(b'95 MiB limit',self.run_cli('svm', 'cp',str(path),ID+':large',code=1).stderr)
        self.server.route = lambda *args: (200,{'X-Exit-Code':'not-a-number'},b'output')
        self.assertIn(b'invalid exit code',self.run_cli('svm', 'exec',ID,'--','true',code=1).stderr)

    def test_agent_sessions_and_run(self):
        session = {'session':'session-1','agent':'codex','state':'done','name':'agent-ab12',
                   'cwd':'/tmp','updated_ms':int(time.time()*1000)-12*60*1000}
        started = []
        def route(method,path,body):
            if method == 'POST' and 'arg=-q' in path:
                started.append(body)
                return 200,{},b'12\n'
            if path.startswith(AGENT_PATH + '?'):
                return 200,{'X-Exit-Code':'0'},json.dumps([session])+'\n'
            if method == 'PUT': return 200,{},b''
            if 'arg=wait' in path:
                return 200,{'X-Exit-Code':'3'},b'done'
            offset = next((headers.get('range', 'bytes=0-') for _,p,headers,_ in reversed(self.server.requests) if p.endswith('.log')), 'bytes=0-')
            if offset != 'bytes=0-': return 416,{},b''
            return 200,{},b'agent: no agent session unknown; run agent sessions\n' if b'unknown' in started[-1] else b'agent result'
        self.server.route = route
        def job_argv():
            # The script is <argv> -- "$(cat <prompt path>)"; shlex splits only the argv.
            return shlex.split(started[-1].decode().split(' -- "$(cat ',1)[0])
        self.assertEqual(json.loads(self.run_cli('svm', 'agent','sessions',ID,'--json').stdout),[session])
        listing = self.run_cli('svm', 'agent','sessions',ID)
        self.assertIn(b'SESSION',listing.stdout)
        self.assertIn(b'agent-ab12',listing.stdout)
        self.assertIn(b'12 min ago',listing.stdout)
        self.assertEqual(self.run_cli('svm', 'agent','run',ID,'--agent','codex','--','prompt text',code=3).stdout,b'agent result')
        self.assertEqual(job_argv(),[AGENT_PATH,'run','--agent','codex'])
        uploads = [body for method,_,_,body in self.server.requests if method == 'PUT']
        self.assertEqual(uploads,[b'prompt text'])
        self.assertEqual(self.run_cli('svm', 'agent','send',ID,'session-1','--','more',code=3).stdout,b'agent result')
        self.assertEqual(job_argv(),[AGENT_PATH,'send','session-1'])
        for agent in ['claude','opencode']:
            self.assertEqual(self.run_cli('svm', 'agent','run',ID,'--agent',agent,'--','-',input=b'piped prompt',code=3).stdout,b'agent result')
            self.assertEqual(job_argv(),[AGENT_PATH,'run','--agent',agent])
        self.run_cli('svm', 'agent','run',ID,'--agent','claude','--json','--','prompt text',code=3)
        self.assertEqual(job_argv(),[AGENT_PATH,'run','--agent','claude','--json'])
        self.assertEqual(json.loads(self.run_cli('svm', 'agent','sessions',ID,'--agent','claude','--json').stdout),[])
        self.assertIn(b'no agent sessions',self.run_cli('svm', 'agent','sessions',ID,'--agent','claude').stderr)
        unknown = self.run_cli('svm', 'agent','send',ID,'unknown','--','message',code=3)
        self.assertIn(b'no agent session unknown',unknown.stdout)
        # attach resolves the session to its terminal name, then needs an interactive terminal.
        self.assertIn(b'needs an interactive terminal',self.run_cli('svm', 'agent','attach',ID,'session-1',code=1).stderr)
        self.assertIn(b'no matching agent session',self.run_cli('svm', 'agent','attach',ID,'unknown',code=1).stderr)
        self.server.route = lambda *args: (200,{'X-Exit-Code':'2'},'store failed')
        self.assertIn(b'could not list the agent sessions',self.run_cli('svm', 'agent','sessions',ID,code=1).stderr)

    def test_recursive_roundtrip(self):
        import io, tarfile
        directory = pathlib.Path(self.home.name)/'source'
        directory.mkdir()
        (directory/'test.txt').write_bytes(b'tree bytes')
        archive = b''
        def route(method,path,body):
            nonlocal archive
            if method == 'PUT': archive = body
            if method == 'GET': return 200,{},archive
            return 200,{'X-Exit-Code':'0'},b''
        self.server.route = route
        self.run_cli('svm', 'cp','-r',str(directory),ID+':tree')
        with tarfile.open(fileobj=io.BytesIO(archive)) as tree:
            self.assertEqual(tree.extractfile('./test.txt').read(),b'tree bytes')
        destination = pathlib.Path(self.home.name)/'destination'
        self.run_cli('svm', 'cp','-r',ID+':tree',str(destination))
        self.assertEqual((destination/'test.txt').read_bytes(),b'tree bytes')
