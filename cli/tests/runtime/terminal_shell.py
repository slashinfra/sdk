import json
import os
import re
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
        listing = self.run_cli('svm','terminal',ID,'ls')
        lines = listing.stdout.decode().splitlines()
        self.assertEqual(lines[0].split(), ['NAME','COMMAND','STATE','DETACHED'])
        self.assertEqual(lines[1].split(), ['dev','claude','running','12','min'])
        self.assertEqual(lines[2].split(), ['web','bash','-l','running','-'])
        self.assertEqual(json.loads(self.run_cli('--json','svm','terminal',ID,'ls').stdout),terminals)
        self.assertEqual(self.run_cli('svm','terminal',ID,'new','--name','dev','--','npm','run','dev').stdout,b'dev\n')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)['arg'],
                         ['new','--name','dev','--','npm','run','dev'])
        self.assertEqual(json.loads(self.run_cli('--json','svm','terminal',ID,'new','--name','dev').stdout),{'name':'dev'})
        self.assertEqual(self.run_cli('svm','terminal',ID,'read','dev','--lines','5').stdout,b'screen text\n')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)['arg'],
                         ['read','dev','--lines','5'])
        self.run_cli('svm','terminal',ID,'send','dev','hello world')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)['arg'],
                         ['send','dev','hello world'])
        self.run_cli('svm','terminal',ID,'keys','dev','ctrl+c','enter')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)['arg'],
                         ['keys','dev','ctrl+c','enter'])
        self.run_cli('svm','terminal',ID,'kill','dev')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)['arg'],['kill','dev'])
        self.run_cli('svm','terminal',ID,'rm','dev')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.server.requests[-1][1]).query)['arg'],['rm','dev'])
        missing = self.run_cli('svm','terminal',ID,'rm','missing',code=3)
        self.assertEqual(missing.stdout,b'terminal: no terminal "missing"\n')
        self.server.route = lambda *args: (200,{'X-Exit-Code':'1'},b'terminal: no such command "bogus"\n')
        self.assertEqual(self.run_cli('svm','terminal',ID,'kill','dev',code=1).stdout,b'terminal: no such command "bogus"\n')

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
        server.terminals = [{'name':'shell-old','command':['claude'],'state':'running','exit_code':None,
                             'labels':{},'created_ms':0,'detached_ms':int(time.time()*1000)-12*60*1000}]
        clear = b'\x1b[2J'
        def websocket(connection):
            read_frame(connection)
            # The real attach: capability queries, a mode set, then the full-screen repaint that clears the screen.
            connection.sendall(frame(1, b'\x1b]10;?\x1b\\\x1b]11;?\x1b\\\x1b]12;?\x1b\\\x1b[16t\x1b[c'))
            connection.sendall(frame(1, b'\x1b[?1004h'))
            connection.sendall(frame(1, b'\x1b[H' + clear + b'$ '))
            connection.sendall(frame(8, struct.pack('!H', 1000)))
        server.on_websocket = websocket
        master, slave, before, child = self.shell_pty(origin, None, [], program=False)
        _, error = child.communicate(timeout=10)
        self.assertEqual(child.returncode, 0, error)
        ready,_,_ = select.select([master],[],[],1)
        output = os.read(master,65536) if ready else b''
        line = (ID + ' has 1 detached shell: shell-old (claude, 12 min); si shell ' + ID + ' --name shell-old resumes it').encode()
        self.assert_notice_above_prompt(output, line, clear)
        listing = self.shell_terminal_args(server, 'ls')
        self.assertEqual(listing[0], ['ls','--json','--all'])
        created = self.shell_terminal_args(server, 'new')
        self.assertEqual(len(created), 1)
        name = created[0][2]
        self.assertRegex(name, r'^shell-[a-z0-9]{4}$')
        self.assertEqual(created[0], ['new','--name',name,'--label','origin=si-shell'])
        self.assertEqual(server.paths, ['/bin/terminal?name=' + name])
        self.assertEqual([args[0] for args in self.shell_terminal_args(server, 'kill') + self.shell_terminal_args(server, 'rm')],
                         ['kill','rm'])
        self.assertTrue(all(name in args for args in self.shell_terminal_args(server, 'kill') + self.shell_terminal_args(server, 'rm')))
        self.assertEqual(terminal_mode(slave), before)

    def test_shell_persistent_lists_detached_shells(self):
        server, origin = self.shell_server()
        now = int(time.time()*1000)
        server.terminals = [
            {'name':'shell-a','command':['bash'],'state':'running','exit_code':None,'labels':{},'created_ms':0,'detached_ms':now-60_000},
            {'name':'shell-b','command':['bash'],'state':'running','exit_code':None,'labels':{},'created_ms':0,'detached_ms':now-2*3_600_000},
            {'name':'shell-c','command':['bash'],'state':'running','exit_code':None,'labels':{},'created_ms':0,'detached_ms':now-3*60_000},
            {'name':'shell-d','command':['bash'],'state':'running','exit_code':None,'labels':{},'created_ms':0,'detached_ms':now-4*60_000},
        ]
        clear = b'\x1b[2J'
        def websocket(connection):
            read_frame(connection)
            connection.sendall(frame(1, b'\x1b]10;?\x1b\\\x1b]11;?\x1b\\\x1b]12;?\x1b\\\x1b[16t\x1b[c'))
            connection.sendall(frame(1, b'\x1b[?1004h'))
            connection.sendall(frame(1, b'\x1b[H' + clear + b'$ '))
            connection.sendall(frame(8, struct.pack('!H', 1000)))
        server.on_websocket = websocket
        master, _, _, child = self.shell_pty(origin, None, [], program=False)
        _, error = child.communicate(timeout=10)
        self.assertEqual(child.returncode, 0, error)
        ready,_,_ = select.select([master],[],[],1)
        output = os.read(master,65536) if ready else b''
        line = (ID + ' has 4 detached shells: shell-a (bash, 1 min), shell-c (bash, 3 min), '
                'shell-d (bash, 4 min), and 1 more; si shell ' + ID + ' --name <name> resumes one').encode()
        self.assert_notice_above_prompt(output, line, clear)

    def assert_notice_above_prompt(self, output, line, clear):
        # The repaint leaves the cursor after the prompt: the notice goes into new lines at the top and the cursor returns to the prompt.
        placed = re.search(rb'\x1b7\x1b\[H\x1b\[(\d+)L' + re.escape(line) + rb'\x1b8\x1b\[(\d+)B', output)
        self.assertIsNotNone(placed, output)
        self.assertEqual(placed.group(1), placed.group(2))
        self.assertGreater(placed.start(), output.index(clear + b'$ '))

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
        created = self.shell_terminal_args(server, 'new')
        name = created[0][2]
        self.assertEqual(server.paths, ['/bin/terminal?name=' + name, '/bin/terminal?name=' + name])
        self.assertEqual(self.shell_terminal_args(server, 'new'), created)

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
                cleanup = [args for _,_,args,_ in server.requests if args[:1] in (['kill'],['rm'])]
                if cleaned:
                    self.assertEqual([args[0] for args in cleanup], ['kill','rm'])
                    self.assertTrue(all(args[1] == name for args in cleanup))
                else:
                    self.assertEqual(cleanup, [])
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
        name = self.shell_terminal_args(server, 'new')[0][2]
        self.assertIn(('terminal ' + name + ' is still running on ' + ID + '; si shell ' + ID + ' --name ' + name + ' resumes it').encode(), error)
        self.assertEqual(self.shell_terminal_args(server, 'kill'), [])
        self.assertEqual(self.shell_terminal_args(server, 'rm'), [])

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
                name = self.shell_terminal_args(server, 'new')[0][2]
                self.assertEqual([args for args in self.shell_terminal_args(server, 'kill')], [['kill',name]])
                self.assertEqual([args for args in self.shell_terminal_args(server, 'rm')], [['rm',name]])
