import json
import os
import select
import signal
import struct
import threading
import time
import urllib

from .fixture import (
    BINARY,
    ID,
    TERMINAL_PATH,
    abort_connection,
    error_body,
    frame,
    read_frame,
    terminal_mode,
)


class TerminalShellMixin:
    def cleanup_requests(self, server):
        return [args for method, path, args, _ in server.requests if method == 'POST' and path.startswith('/bin/bash?') and args[:1] == ['-lc']]

    def wait_cleanup_request(self, server, name=None):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            for args in self.cleanup_requests(server):
                if name is None or args[-1] == name:
                    return args
            time.sleep(0.01)
        return None

    def assert_cleanup(self, server, name):
        args = self.wait_cleanup_request(server, name)
        self.assertIsNotNone(args, server.requests)
        self.assertIn('terminal kill "$1";', args[1])
        self.assertIn('terminal rm "$1"', args[1])
        self.assertEqual(args[-1], name)
        self.assertEqual(len(self.cleanup_requests(server)), 1)

    def test_svm_terminal_commands(self):
        terminals = [
            {'name':'dev','command':['claude'],'state':'running','exit_code':None,'labels':{},
             'created_ms':1,'detached_ms':int(time.time()*1000)-12*60*1000},
            {'name':'web','command':['bash','-l'],'state':'running','exit_code':None,'labels':{},
             'created_ms':2,'detached_ms':None},
        ]
        output = b''
        def route(method,path,body):
            args = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get('arg',[])
            if not path.startswith(TERMINAL_PATH + '?'):
                return 404,{},error_body('not_found')
            if args[:1] == ['ls']:
                return 200,{'X-Exit-Code':'0'},json.dumps(terminals)
            if args[:1] == ['new']:
                name = args[args.index('--name')+1] if '--name' in args else 'terminal-1'
                return 200,{'X-Exit-Code':'0'},json.dumps({'name':name})
            if args[:1] == ['read']:
                return 200,{'X-Exit-Code':'0'},b'screen text\n'
            if args[:2] == ['rm','missing']:
                return 200,{'X-Exit-Code':'3'},b'terminal: no terminal "missing"\n'
            return 200,{'X-Exit-Code':'0'},output
        self.server.route = route
        listing = self.run_cli('svm','terminal','ls',ID)
        lines = listing.stdout.decode().splitlines()
        self.assertEqual(lines[0].split(), ['NAME','COMMAND','STATE','DETACHED'])
        self.assertEqual(lines[1].split(), ['dev','claude','running','12','min'])
        self.assertEqual(lines[2].split(), ['web','bash','-l','running','-'])
        self.assertEqual(json.loads(self.run_cli('--json','svm','terminal','ls',ID).stdout),terminals)
        self.assertEqual(self.run_cli('svm','terminal','new',ID,'--name','dev','--','npm','run','dev').stdout,b'dev\n')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)['arg'],
                         ['new','--name','dev','--','npm','run','dev'])
        self.assertEqual(json.loads(self.run_cli('--json','svm','terminal','new',ID,'--name','dev').stdout),{'name':'dev'})
        self.assertEqual(self.run_cli('svm','terminal','read',ID,'dev','--lines','5').stdout,b'screen text\n')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)['arg'],
                         ['read','dev','--lines','5'])
        self.run_cli('svm','terminal','send',ID,'dev','hello world')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)['arg'],
                         ['send','dev','hello world'])
        self.run_cli('svm','terminal','keys',ID,'dev','ctrl+c','enter')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)['arg'],
                         ['keys','dev','ctrl+c','enter'])
        self.run_cli('svm','terminal','kill',ID,'dev')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)['arg'],['kill','dev'])
        self.run_cli('svm','terminal','rm',ID,'dev')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)['arg'],['rm','dev'])
        missing = self.run_cli('svm','terminal','rm',ID,'missing',code=3)
        self.assertEqual(missing.stdout,b'terminal: no terminal "missing"\n')
        self.server.route = lambda *args: (200,{'X-Exit-Code':'1'},b'terminal: no such command "bogus"\n')
        self.assertEqual(self.run_cli('svm','terminal','kill',ID,'dev',code=1).stdout,b'terminal: no such command "bogus"\n')

    def test_agent_attach_opens_the_session_terminal(self):
        server, origin = self.shell_server()
        server.agent_sessions = [{'session':'session-1','agent':'claude','state':'done','name':'agent-ab12',
                                  'cwd':'/tmp','updated_ms':1}]
        def websocket(connection):
            read_frame(connection)
            connection.sendall(frame(8, struct.pack('!H', 1000)))
        server.on_websocket = websocket
        _, _, _, child = self.pty_process([BINARY,'agent','attach',ID,'session-1'], origin)
        _, error = child.communicate(timeout=10)
        self.assertEqual(child.returncode, 0, error)
        self.assertEqual(server.paths, ['/bin/terminal?name=agent-ab12'])
        self.assertEqual([args for _,_,args,_ in server.requests if args[:1] in (['new'],['kill'],['rm'])], [])

    def test_shell_persistent_start_and_clean_exit(self):
        server, origin = self.shell_server()
        def websocket(connection):
            read_frame(connection)
            connection.sendall(frame(8, struct.pack('!H', 1000)))
        server.on_websocket = websocket
        _, slave, before, child = self.shell_pty(origin, None, [], program=False)
        _, error = child.communicate(timeout=10)
        self.assertEqual(child.returncode, 0, error)
        self.assertEqual(len(server.paths), 1)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(server.paths[0]).query)
        name = query['name'][0]
        self.assertRegex(name, r'^shell-[a-z0-9]{6}$')
        self.assertEqual(query['create'], ['1'])
        self.assertEqual(query['label'], ['origin=si-shell'])
        self.assertEqual(server.paths[0], '/bin/terminal?name=' + name + '&create=1&label=origin%3Dsi-shell')
        self.assertEqual([args for _,_,args,_ in server.requests if args[:1] == ['new']], [])
        self.assert_cleanup(server, name)
        self.assertEqual(terminal_mode(slave), before)

    def test_shell_generated_name_creates_without_listing(self):
        server, origin = self.shell_server()
        during = []
        def websocket(connection):
            read_frame(connection)
            during.extend((path, args) for _, path, args, _ in server.requests if path.startswith(TERMINAL_PATH))
            connection.sendall(frame(8, struct.pack('!H', 1000)))
        server.on_websocket = websocket
        _, _, _, child = self.shell_pty(origin, None, [], program=False)
        _, error = child.communicate(timeout=10)
        self.assertEqual(child.returncode, 0, error)
        self.assertEqual(during, [])
        self.assertEqual(len(server.paths), 1, server.paths)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(server.paths[0]).query)
        name = query['name'][0]
        self.assertRegex(name, r'^shell-[a-z0-9]{6}$')
        self.assertEqual(query['create'], ['1'])
        self.assertEqual(query['label'], ['origin=si-shell'])
        self.assertEqual(server.paths[0], '/bin/terminal?name=' + name + '&create=1&label=origin%3Dsi-shell')

    def test_shell_failed_first_connect_removes_the_generated_terminal(self):
        server, origin = self.shell_server()
        server.upgrade_refusal = (401, {'WWW-Authenticate': 'Bearer error="invalid_token"'})
        _, _, _, child = self.shell_pty(origin, None, [], program=False)
        _, error = child.communicate(timeout=10)
        self.assertEqual(child.returncode, 3, error)
        self.assertEqual(error,
                         b'error: not logged in or the key was revoked; run si login (cli_error)\n'
                         b'  fix: retry; if it repeats, run si feedback "not logged in or the key was revoked; run si login"\n'
                         b'  docs: https://slashinfra.com/docs/reference/errors#cli_error\n')
        args = self.wait_cleanup_request(server)
        self.assertIsNotNone(args, server.requests)
        name = args[-1]
        self.assertRegex(name, r'^shell-[a-z0-9]{6}$')
        self.assert_cleanup(server, name)

    def test_shell_persistent_reconnect_reattaches(self):
        server, origin = self.shell_server()
        seen = []
        def websocket(connection):
            read_frame(connection)
            seen.append(connection)
            if len(seen) == 1:
                abort_connection(connection)
                connection.close()
            else:
                connection.sendall(frame(8, struct.pack('!H', 1000)))
        server.on_websocket = websocket
        _, _, _, child = self.shell_pty(origin, None, [], program=False)
        _, error = child.communicate(timeout=12)
        self.assertEqual(child.returncode, 0, error)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(server.paths[0]).query)
        name = query['name'][0]
        self.assertRegex(name, r'^shell-[a-z0-9]{6}$')
        self.assertEqual(server.paths, ['/bin/terminal?name=' + name + '&create=1&label=origin%3Dsi-shell',
                                        '/bin/terminal?name=' + name])
        self.assertEqual([args for _,_,args,_ in server.requests if args[:1] == ['new']], [])

    def test_shell_persistent_named_terminals(self):
        for terminal, name, cleaned in [
            (None, 'dev', False),
            ({'name':'dev','command':['bash'],'state':'running','exit_code':None,'labels':{},'created_ms':0,'detached_ms':None}, 'dev', False),
            ({'name':'shell-ab12','command':['bash'],'state':'running','exit_code':None,
              'labels':{'origin':'si-shell'},'created_ms':0,'detached_ms':None}, 'shell-ab12', True),
            ({'name':'shell-user','command':['bash'],'state':'running','exit_code':None,
              'labels':{},'created_ms':0,'detached_ms':None}, 'shell-user', False),
        ]:
            with self.subTest(name=name, terminal=terminal):
                server, origin = self.shell_server()
                if terminal is not None:
                    server.terminals = [terminal]
                def websocket(connection):
                    read_frame(connection)
                    connection.sendall(frame(8, struct.pack('!H', 1000)))
                server.on_websocket = websocket
                _, _, _, child = self.shell_pty(origin, None, ['--name',name], program=False)
                _, error = child.communicate(timeout=10)
                self.assertEqual(child.returncode, 0, error)
                self.assertEqual(server.paths, ['/bin/terminal?name=' + name])
                self.assertEqual([args for _,_,args,_ in server.requests if args[:1] == ['new']], [])
                if cleaned:
                    self.assert_cleanup(server, name)
                else:
                    self.assertEqual(self.cleanup_requests(server), [])
        self.run_cli('shell','--name','dev','--program','bash',ID,code=2)

    def test_shell_persistent_gives_up_and_keeps_the_terminal(self):
        server, origin = self.shell_server()
        def websocket(connection):
            read_frame(connection)
            abort_connection(connection)
            connection.close()
            # A reconnect that fails (not one that reaches a fresh program) is what the 60 s limit gives up on.
            threading.Thread(target=server.shutdown, daemon=True).start()
            server.server_close()
        server.on_websocket = websocket
        _, _, _, child = self.shell_pty(origin, {'SI_TEST_RECONNECT_GIVE_UP_S':'1'}, [], program=False)
        _, error = child.communicate(timeout=12)
        self.assertEqual(child.returncode, 75, error)
        name = urllib.parse.parse_qs(urllib.parse.urlsplit(server.paths[0]).query)['name'][0]
        self.assertIn(('To return to this session: si shell ' + ID + ' --name ' + name + '\n').encode(), error)
        self.assertEqual(self.shell_terminal_args(server, 'kill'), [])
        self.assertEqual(self.shell_terminal_args(server, 'rm'), [])
        self.assertEqual(self.cleanup_requests(server), [])

    def test_shell_sleep_names_the_session_and_the_flag(self):
        for flags, tip in [([], ' (tip: add --keep-awake to prevent this)'), (['--keep-awake'], '')]:
            with self.subTest(flags=flags):
                server, origin = self.shell_server()
                def websocket(connection):
                    read_frame(connection)
                    connection.sendall(frame(8, struct.pack('!H', 4001) + b'sleep'))
                server.on_websocket = websocket
                _, _, _, child = self.shell_pty(origin, None, flags, program=False)
                _, error = child.communicate(timeout=10)
                self.assertEqual(child.returncode, 0, error)
                name = urllib.parse.parse_qs(urllib.parse.urlsplit(server.paths[0]).query)['name'][0]
                self.assertEqual(error.decode(), '\r\x1b[2Kidle session paused; si shell ' + ID + ' --name ' + name
                                 + ' to resume it' + tip + '\n')
                self.assertEqual(self.cleanup_requests(server), [])

    def test_shell_persistent_local_exit_ends_the_generated_terminal(self):
        for stop_signal, code in [(signal.SIGHUP, 1), (signal.SIGTERM, 1), (None, 130)]:
            with self.subTest(signal=stop_signal):
                server, origin = self.shell_server()
                dropped = threading.Event()
                def websocket(connection):
                    read_frame(connection)
                    abort_connection(connection)
                    connection.close()
                    dropped.set()
                server.on_websocket = websocket
                master, _, _, child = self.shell_pty(origin, None, [], program=False)
                error = b''
                deadline = time.monotonic()+10
                while b'Ctrl+C to quit' not in error and time.monotonic()<deadline:
                    ready,_,_ = select.select([child.stderr],[],[],max(0,deadline-time.monotonic()))
                    if ready:
                        chunk = os.read(child.stderr.fileno(),4096)
                        if not chunk: break
                        error += chunk
                self.assertTrue(dropped.wait(timeout=5))
                if stop_signal is None:
                    os.write(master,b'\x03')
                else:
                    child.send_signal(stop_signal)
                child.wait(timeout=5)
                while True:
                    chunk = os.read(child.stderr.fileno(),4096)
                    if not chunk: break
                    error += chunk
                self.assertEqual(child.returncode, code, error)
                name = urllib.parse.parse_qs(urllib.parse.urlsplit(server.paths[0]).query)['name'][0]
                self.assert_cleanup(server, name)

    def test_shell_cleanup_returns_before_the_server_answers(self):
        server, origin = self.shell_server()
        server.cleanup_delay = 3
        closed = []
        def websocket(connection):
            read_frame(connection)
            closed.append(time.monotonic())
            connection.sendall(frame(8, struct.pack('!H', 1000)))
        server.on_websocket = websocket
        _, _, _, child = self.shell_pty(origin, None, [], program=False)
        _, error = child.communicate(timeout=10)
        exited = time.monotonic()
        self.assertEqual(child.returncode, 0, error)
        self.assertTrue(closed)
        self.assertLess(exited - closed[0], 0.5)
        name = urllib.parse.parse_qs(urllib.parse.urlsplit(server.paths[0]).query)['name'][0]
        args = self.wait_cleanup_request(server, name)
        self.assertIsNotNone(args)
        self.assertEqual(len(self.cleanup_requests(server)), 1)
        self.assertEqual(args[-1], name)
