import fcntl
import gzip
import hashlib
import http.server
import json
import os
import pathlib
import platform
import pty
import select
import shutil
import socket
import socketserver
import subprocess
import tempfile
import termios
import threading
import time
import unittest

INSTALLED_VERSION = '0.5.0'
RELEASE_VERSION = '0.10.0'
NOTES = """### ⚠ BREAKING CHANGES

* **cli:** SVM commands moved under si svm and ssh setup under si setup

### Features

* **cli:** move SVM commands under si svm and ssh setup under si setup

### Bug Fixes

* **cli:** report an expired token as unauthorized"""
CHANGELOG = '## '+RELEASE_VERSION+'\n\n'+NOTES+'\n'

class LocalServer(http.server.ThreadingHTTPServer):
    # HTTPServer.server_bind names itself with socket.getfqdn, a reverse DNS lookup that waits 35 s on a host whose resolver does not
    # answer for the loopback address.
    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

class Updates(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.user_home = pathlib.Path(self.home.name)/'home'
        self.user_home.mkdir()
        self.directory = pathlib.Path(self.home.name).resolve()/'bin with spaces'
        self.directory.mkdir()
        self.binary = self.directory/'si'
        shutil.copy2(os.environ['SI_TEST_A'],self.binary)
        self.candidate = pathlib.Path(os.environ['SI_TEST_B']).read_bytes()
        self.target = ('darwin' if platform.system() == 'Darwin' else 'linux')+'-'+('arm64' if platform.machine() in ['arm64','aarch64'] else 'x64')
        self.artifact = {'path':'cli/v'+RELEASE_VERSION+'/si-'+self.target,'size':len(self.candidate),'sha256':hashlib.sha256(self.candidate).hexdigest()}
        self.manifest = {'schema_version':1,'version':RELEASE_VERSION,'targets':{self.target:self.artifact}}
        self.latest = (RELEASE_VERSION+'\n').encode()
        self.status = 200
        self.notes_status = 200
        self.notes_delay = 0
        # The installer prefers a gzip copy when checksums.txt lists one; a release without it serves the plain binary.
        self.compressed = None
        self.corrupt = False
        self.changelog = CHANGELOG.encode()
        self.requests = []
        self.block = None
        self.download = threading.Event()
        owner = self
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self,*_): pass
            def do_GET(self):
                owner.requests.append((self.path,dict(self.headers)))
                if self.path.startswith('/svms'):
                    data = json.dumps({'svms': [], 'next_cursor': None}).encode()
                    status = 200
                elif self.path == '/latest' and owner.status == 200:
                    self.send_response(302)
                    self.send_header('Location',owner.environment['SI_TEST_DOWNLOAD_ORIGIN']+'/tag/cli-v'+owner.latest.decode().strip())
                    self.end_headers()
                    return
                elif self.path.endswith('manifest.json'):
                    data = json.dumps(owner.manifest).encode()
                    status = owner.status
                elif self.path.endswith('/download/cli-v'+RELEASE_VERSION+'/changelog.md'):
                    if owner.notes_delay: time.sleep(owner.notes_delay)
                    data = owner.changelog
                    status = owner.notes_status
                elif self.path.endswith('checksums.txt'):
                    data = (hashlib.sha256(owner.candidate).hexdigest()+'  si-'+owner.target+'\n').encode()
                    if owner.compressed is not None: data += (hashlib.sha256(owner.compressed).hexdigest()+'  si-'+owner.target+'.gz\n').encode()
                    status = owner.status
                elif self.path.endswith('.gz') and owner.compressed is not None:
                    data = gzip.compress(b'other bytes',mtime=0) if owner.corrupt else owner.compressed
                    status = owner.status
                else:
                    data = owner.candidate
                    owner.download.set()
                    if owner.block: owner.block.wait(timeout=2)
                    status = owner.status
                if not self.path.startswith('/svms') and self.headers.get('Authorization'):
                    status = 401
                self.send_response(status)
                if owner.status == 302: self.send_header('Location','https://example.com/other')
                self.send_header('Content-Length',str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        self.server = LocalServer(('127.0.0.1',0),Handler)
        threading.Thread(target=self.server.serve_forever,kwargs={'poll_interval':.01},daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.environment = {**os.environ,'HOME':str(self.user_home),'SI_TEST_DOWNLOAD_ORIGIN':'http://127.0.0.1:'+str(self.server.server_port),'SI_CONFIG_DIR':'/dev/null/config','SI_API_KEY':'must-not-leak'}
    def update(self,code=0,binary=None):
        process = subprocess.run([str(binary or self.binary),'update','--json'],env=self.environment,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10)
        self.assertEqual(process.returncode,code,process.stderr.decode())
        return json.loads(process.stdout if code == 0 else process.stderr)
    def command(self,*arguments,code=0,binary=None):
        process = subprocess.run([str(binary or self.binary),'update',*arguments],env=self.environment,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10)
        self.assertEqual(process.returncode,code,process.stderr.decode())
        return process
    def check(self,as_json=False,code=0):
        return self.command('--check',*(['--json'] if as_json else []),code=code)
    def version(self,expected):
        self.assertEqual(subprocess.check_output([str(self.binary),'--version'],timeout=2).decode(),expected+'\n')
    def test_native_update_and_next_invocation(self):
        result = self.update()
        self.assertEqual(result,{'changed':True,'version_before':'0.5.0','version_after':'0.10.0','path':str(self.binary),'changes':NOTES})
        self.version('0.10.0')
        self.assertEqual(self.update(),{'changed':False,'version_before':'0.10.0','version_after':'0.10.0','path':str(self.binary)})
    def test_update_prints_the_new_version_notes(self):
        process = self.command()
        self.assertEqual(process.stdout.decode(),'updated 0.5.0 to 0.10.0 at '+str(self.binary)+'\n\n'+NOTES+'\n')
        self.assertEqual(process.stderr,b'')
    def test_update_refreshes_older_installed_skills_and_leaves_newer(self):
        home = pathlib.Path(self.environment['HOME'])
        older = home/'.claude/skills/si/SKILL.md'
        older.parent.mkdir(parents=True)
        older.write_text('---\nname: si\ndescription: "old"\nmetadata:\n  version: 0.4.0\n---\n\nold\n')
        unversioned = home/'.agents/skills/si-sdk/SKILL.md'
        unversioned.parent.mkdir(parents=True)
        unversioned.write_text('---\nname: si-sdk\ndescription: "old"\n---\n\nold sdk\n')
        newer = home/'.agents/skills/si/SKILL.md'
        newer.parent.mkdir(parents=True)
        newer_content = '---\nname: si\ndescription: "new"\nmetadata:\n  version: 9.9.9\n---\n\nnew\n'
        newer.write_text(newer_content)
        foreign = home/'.claude/skills/si-sdk/SKILL.md'
        foreign.parent.mkdir(parents=True)
        foreign_content = '---\nname: other\ndescription: "other"\nmetadata:\n  version: 0.1.0\n---\n\nother\n'
        foreign.write_text(foreign_content)
        process = self.command()
        self.assertEqual(process.stderr,b'')
        stdout = process.stdout.decode()
        self.assertEqual([line for line in stdout.splitlines() if line.startswith('refreshed skill ')], [
            'refreshed skill si at ~/.claude/skills/si',
            'refreshed skill si-sdk at ~/.agents/skills/si-sdk',
        ])
        self.assertLess(stdout.index(NOTES),stdout.index('refreshed skill si at'))
        self.assertIn(f'metadata:\n  version: {RELEASE_VERSION}\n',older.read_text())
        self.assertIn('\n# si\n',older.read_text())
        self.assertNotIn('description: "old"',older.read_text())
        self.assertIn(f'metadata:\n  version: {RELEASE_VERSION}\n',unversioned.read_text())
        self.assertNotIn('description: "old"',unversioned.read_text())
        self.assertEqual(newer.read_text(),newer_content)
        self.assertEqual(foreign.read_text(),foreign_content)
    def test_a_failed_skill_refresh_warns_without_failing_the_update(self):
        home = pathlib.Path(self.environment['HOME'])
        (home/'.claude/skills/si/SKILL.md').mkdir(parents=True)
        process = self.command()
        stdout = process.stdout.decode()
        self.assertIn('updated 0.5.0 to 0.10.0 at '+str(self.binary),stdout)
        self.assertNotIn('refreshed skill',stdout)
        lines = process.stderr.decode().splitlines()
        self.assertEqual(len(lines),1,lines)
        self.assertTrue(lines[0].startswith('warning: could not refresh installed skills: '),lines)
        self.version('0.10.0')
    def test_update_succeeds_when_the_notes_answer_500(self):
        self.notes_status = 500
        process = self.command()
        self.assertEqual(process.stdout.decode(),'updated 0.5.0 to 0.10.0 at '+str(self.binary)+'\n')
        self.assertEqual(process.stderr.count(b'\n'),1,process.stderr)
        self.assertIn(b'release notes unavailable (',process.stderr)
        self.assertIn(b'500',process.stderr)
        self.assertTrue(process.stderr.decode().endswith('): https://github.com/slashinfra/sdk/releases/tag/cli-v0.10.0\n'),process.stderr)
        self.assertEqual(self.binary.read_bytes(),self.candidate)
        self.version('0.10.0')
    def test_update_json_has_no_changes_when_the_notes_are_unavailable(self):
        self.notes_status = 500
        result = self.update()
        self.assertEqual(result,{'changed':True,'version_before':'0.5.0','version_after':'0.10.0','path':str(self.binary),'changes':''})
        self.assertEqual(self.binary.read_bytes(),self.candidate)
        self.version('0.10.0')
    def test_update_succeeds_when_the_notes_hang_past_five_seconds(self):
        self.notes_delay = 7
        started = time.monotonic()
        process = subprocess.run([str(self.binary),'update'],env=self.environment,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=12)
        elapsed = time.monotonic()-started
        self.assertLess(elapsed,6)
        self.assertEqual(process.returncode,0,process.stderr.decode())
        self.assertEqual(process.stdout.decode(),'updated 0.5.0 to 0.10.0 at '+str(self.binary)+'\n')
        self.assertEqual(process.stderr.count(b'\n'),1,process.stderr)
        self.assertIn(b'release notes unavailable (',process.stderr)
        self.assertTrue(process.stderr.decode().endswith('): https://github.com/slashinfra/sdk/releases/tag/cli-v0.10.0\n'),process.stderr)
        self.assertEqual(self.binary.read_bytes(),self.candidate)
        self.version('0.10.0')
    def test_check_prints_the_notes_and_leaves_the_binary_unchanged(self):
        lock = self.directory/'.si-install.lock'
        lock.mkdir()
        process = self.check()
        self.assertEqual(process.stdout.decode(),'si 0.10.0 is available (installed: 0.5.0); si update installs it\n\n'+NOTES+'\n')
        self.assertEqual(process.stderr,b'')
        self.assertEqual(self.binary.read_bytes(),pathlib.Path(os.environ['SI_TEST_A']).read_bytes())
        self.version('0.5.0')
        self.assertTrue(lock.is_dir())
    def test_check_json_reports_the_newer_release_and_notes(self):
        result = json.loads(self.check(as_json=True).stdout)
        self.assertEqual(result,{'version_before':'0.5.0','version_after':'0.10.0','available':True,'changes':NOTES})
        self.version('0.5.0')
    def test_check_reports_unavailable_notes(self):
        self.notes_status = 500
        process = self.check()
        self.assertEqual(process.stdout.decode(),'si 0.10.0 is available (installed: 0.5.0); si update installs it\n')
        self.assertEqual(process.stderr.count(b'\n'),1,process.stderr)
        self.assertIn(b'release notes unavailable (',process.stderr)
        self.assertTrue(process.stderr.decode().endswith('): https://github.com/slashinfra/sdk/releases/tag/cli-v0.10.0\n'),process.stderr)
        result = json.loads(self.check(as_json=True).stdout)
        self.assertEqual(result,{'version_before':'0.5.0','version_after':'0.10.0','available':True,'changes':''})
        self.version('0.5.0')
    def test_check_reports_the_latest_release_without_notes(self):
        self.latest=b'0.5.0\n'
        self.requests.clear()
        process = self.check()
        self.assertEqual(process.stdout.decode(),'si 0.5.0 is the latest release\n')
        self.assertEqual(process.stderr,b'')
        self.assertEqual([path for path,_ in self.requests if path.endswith('changelog.md')],[])
        self.assertEqual(json.loads(self.check(as_json=True).stdout),{'version_before':'0.5.0','version_after':'0.5.0','available':False})
        self.version('0.5.0')
    def test_update_at_a_terminal_shows_its_progress(self):
        stdout,stderr = self.run_tty_streams('update',environment=self.environment)
        self.assertIn(b'updated 0.5.0 to 0.10.0',stdout)
        size = len(self.candidate)
        megabytes = '%d.%d' % divmod(-(-size//100_000),10)
        steps = [b'checking for a new version',b'downloading si 0.10.0',
                 ('downloading si 0.10.0: 100%% of %s MB' % megabytes).encode(),b'verifying si 0.10.0']
        positions = [stderr.index(b'\r\x1b[2K'+step) for step in steps]
        self.assertEqual(positions,sorted(positions))
        self.assertTrue(stderr.endswith(b'\r\x1b[2K'),stderr[-200:])
    def test_launcher_symlink(self):
        launcher = pathlib.Path(self.home.name)/'launcher'
        launcher.symlink_to(self.binary)
        self.assertEqual(self.update(binary=launcher)['path'],str(self.binary))
        self.assertEqual(subprocess.check_output([str(launcher),'--version']),b'0.10.0\n')
    def test_equal_and_older(self):
        for version in [b'0.5.0\n',b'0.4.9\n']:
            self.latest = version
            self.assertEqual(self.update(),{'changed':False,'version_before':'0.5.0','version_after':'0.5.0','path':str(self.binary)})
            self.version('0.5.0')
    def test_validation_failures_keep_version(self):
        original = json.loads(json.dumps(self.manifest))
        for failure in ['hash','size','target','path','schema','version','binary-version','latest','redirect','network']:
            with self.subTest(failure=failure):
                self.manifest = json.loads(json.dumps(original))
                artifact = self.manifest['targets'][self.target]
                self.latest=b'0.10.0\n'; self.status=200
                self.candidate=pathlib.Path(os.environ['SI_TEST_B']).read_bytes()
                if failure == 'hash': artifact['sha256']='0'*64
                if failure == 'size': artifact['size']+=1
                if failure == 'target': self.manifest['targets']={}
                if failure == 'path': artifact['path']='https://example.com/si'
                if failure == 'schema': self.manifest['schema_version']=99
                if failure == 'version': self.manifest['version']='0.10.1'
                if failure == 'binary-version':
                    self.candidate=pathlib.Path(os.environ['SI_TEST_A']).read_bytes()
                    artifact['sha256']=hashlib.sha256(self.candidate).hexdigest(); artifact['size']=len(self.candidate)
                if failure == 'latest': self.latest=b'../etc/passwd\n'
                if failure == 'redirect': self.status=302
                if failure == 'network': self.status=503
                self.assertGreater(len(self.update(code=1)['error']),10)
                self.version('0.5.0')
    def test_read_only_directory(self):
        self.directory.chmod(0o555)
        try:
            self.assertIn('reinstall',self.update(code=1)['error'])
            self.version('0.5.0')
        finally: self.directory.chmod(0o755)
    def test_install_update_race(self):
        script = pathlib.Path(os.environ['SI_TEST_INSTALL_SCRIPT']).read_bytes()
        self.block = threading.Event()
        environment = {**self.environment,'SI_INSTALL_DIR':str(self.directory),'SI_VERSION':'0.10.0'}
        child = subprocess.Popen(['sh'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=environment)
        child.stdin.write(script);child.stdin.close();child.stdin=None
        try:
            self.assertTrue(self.download.wait(timeout=2),'install did not reach download')
            self.assertIn('cannot lock',self.update(code=1)['error'])
            self.version('0.5.0')
            self.block.set()
            output,error = child.communicate(timeout=4)
            self.assertEqual(child.returncode,0,error)
            self.version('0.10.0')
        finally:
            self.block.set()
            if child.poll() is None: child.kill();child.wait(timeout=2)
    def install(self,directory,terminal_input=None):
        """Runs the install script as `curl | sh` would: the script on stdin. With `terminal_input` the script runs on a terminal that types it."""
        script = pathlib.Path(os.environ['SI_TEST_INSTALL_SCRIPT']).read_bytes()
        environment = {**self.environment,'SI_INSTALL_DIR':str(directory),'SI_VERSION':'0.10.0','SI_NO_MODIFY_RC':'1'}
        if terminal_input is None:
            return subprocess.run(['sh'],input=script,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=environment,timeout=10)
        primary,secondary = pty.openpty()
        def controlling_terminal():
            os.setsid()
            fcntl.ioctl(secondary,termios.TIOCSCTTY,0)
        child = subprocess.Popen(['sh'],stdin=subprocess.PIPE,stdout=secondary,stderr=secondary,env=environment,preexec_fn=controlling_terminal)
        os.close(secondary)
        child.stdin.write(script);child.stdin.close();child.stdin=None
        output = b''
        deadline = time.time()+10
        typed = False
        while time.time() < deadline:
            ready,_,_ = select.select([primary],[],[],.1)
            if ready:
                try: chunk = os.read(primary,4096)
                except OSError: break
                if not chunk: break
                output += chunk
                if not typed and b'[Y/n]' in output:
                    os.write(primary,terminal_input);typed = True
            elif child.poll() is not None: break
        child.wait(timeout=2);os.close(primary)
        return child.returncode,output.decode(errors='replace')
    def test_install_downloads_the_gzip_copy(self):
        self.compressed = gzip.compress(self.candidate,mtime=0)
        target = pathlib.Path(self.home.name)/'fresh'
        process = self.install(target)
        self.assertEqual(process.returncode,0,process.stderr.decode())
        self.assertEqual((target/'si').read_bytes(),self.candidate)
        self.assertIn('/download/cli-v0.10.0/si-'+self.target+'.gz',[path for path,_ in self.requests])
        self.assertNotIn('/download/cli-v0.10.0/si-'+self.target,[path for path,_ in self.requests])
        self.assertIn('Installing to '+str(target)+'\n',process.stdout.decode())
    def test_install_refuses_a_gzip_copy_with_the_wrong_checksum(self):
        # checksums.txt names the good copy; the download serves other bytes.
        self.compressed = gzip.compress(self.candidate,mtime=0)
        self.corrupt = True
        target = pathlib.Path(self.home.name)/'fresh'
        process = self.install(target)
        self.assertEqual(process.returncode,1)
        self.assertIn('download checksum mismatch',process.stderr.decode())
        self.assertFalse((target/'si').exists())
    def test_a_person_at_a_terminal_confirms_the_install(self):
        target = pathlib.Path(self.home.name)/'asked'
        code,output = self.install(target,terminal_input=b'n\n')
        self.assertEqual(code,0,output)
        self.assertIn('Install si? [Y/n]',output)
        self.assertIn('Nothing was installed.',output)
        self.assertFalse(target.exists())
        code,output = self.install(target,terminal_input=b'\n')
        self.assertEqual(code,0,output)
        self.assertIn('Installed si 0.10.0',output)
        self.assertEqual((target/'si').read_bytes(),self.candidate)
    def test_connection_failure_preserves_version(self):
        import socket
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0))
            port=listener.getsockname()[1]
        self.environment['SI_TEST_DOWNLOAD_ORIGIN']='http://127.0.0.1:'+str(port)
        self.assertIn('request',self.update(code=1)['error'])
        self.version('0.5.0')
    def test_lock(self):
        lock = self.directory/'.si-install.lock'; lock.mkdir()
        self.assertIn('cannot lock',self.update(code=1)['error'])
        self.version('0.5.0')
    def notice_environment(self):
        config = pathlib.Path(self.home.name)/'notice config'
        config.mkdir(exist_ok=True)
        origin = 'http://127.0.0.1:'+str(self.server.server_port)
        return {**self.environment,'SI_CONFIG_DIR':str(config),'SI_API_URL':origin,'SI_TEST_DOWNLOAD_ORIGIN':origin}
    def refresh_requests(self):
        return [path for path,_ in self.requests if path == '/latest']
    def wait_for(self,condition,timeout=10):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            if condition(): return True
            time.sleep(.02)
        return False
    def run_command(self,*args,environment):
        process=subprocess.run([str(self.binary),*args],env=environment,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=4)
        self.assertEqual(process.returncode,0,process.stderr)
        return process
    def run_tty(self,*args,environment):
        master,slave=pty.openpty()
        process=subprocess.Popen([str(self.binary),*args],stdin=slave,stdout=slave,stderr=slave,env=environment)
        os.close(slave)
        self.addCleanup(lambda: process.kill() if process.poll() is None else None)
        output=b''
        deadline=time.monotonic()+6
        try:
            while True:
                remaining=deadline-time.monotonic()
                if remaining <= 0 or not select.select([master],[],[],remaining)[0]: self.fail('the command did not finish')
                try: chunk=os.read(master,4096)
                except OSError: break
                if not chunk: break
                output+=chunk
        finally:
            os.close(master)
        self.assertEqual(process.wait(timeout=2),0,output)
        return output
    def run_tty_streams(self,*args,environment):
        out_master,out_slave=pty.openpty()
        err_master,err_slave=pty.openpty()
        process=subprocess.Popen([str(self.binary),*args],stdin=subprocess.DEVNULL,stdout=out_slave,stderr=err_slave,env=environment)
        os.close(out_slave)
        os.close(err_slave)
        self.addCleanup(lambda: process.kill() if process.poll() is None else None)
        output={out_master:b'',err_master:b''}
        open_fds=[out_master,err_master]
        deadline=time.monotonic()+6
        try:
            while open_fds:
                remaining=deadline-time.monotonic()
                if remaining <= 0: self.fail('the command did not finish')
                ready,_,_=select.select(open_fds,[],[],remaining)
                if not ready: self.fail('the command did not finish')
                for fd in ready:
                    try: chunk=os.read(fd,4096)
                    except OSError: chunk=b''
                    if chunk: output[fd]+=chunk
                    else: open_fds.remove(fd)
        finally:
            os.close(out_master)
            os.close(err_master)
        self.assertEqual(process.wait(timeout=2),0)
        return output[out_master],output[err_master]
    def test_notice_refreshes_once_and_prints_on_the_next_run(self):
        environment=self.notice_environment()
        self.latest=b'0.10.0\n'
        self.requests.clear()
        self.run_tty_streams('telemetry','status',environment=environment)
        cache=pathlib.Path(environment['SI_CONFIG_DIR'])/'latest.json'
        self.assertTrue(self.wait_for(cache.exists),'the background refresh did not write latest.json')
        self.assertEqual(json.loads(cache.read_text())['version'],'0.10.0')
        self.assertEqual(len(self.refresh_requests()),1)
        output,error=self.run_tty_streams('telemetry','status',environment=environment)
        self.assertTrue(error.endswith(b'si 0.10.0 is available (you have 0.5.0): run si update\r\n'),error)
        self.assertEqual(error.count(b'is available'),1)
        self.assertNotIn(b'is available',output)
        self.assertEqual(len(self.refresh_requests()),1,'a fresh cache must not refresh again')
    def test_notice_is_not_printed_for_json_or_without_a_terminal(self):
        environment=self.notice_environment()
        cache=pathlib.Path(environment['SI_CONFIG_DIR'])/'latest.json'
        cache.write_text(json.dumps({'checked_at':int(time.time()),'version':'0.10.0'}))
        output=self.run_tty('telemetry','status','--json',environment=environment)
        self.assertNotIn(b'is available',output)
        self.assertEqual(set(json.loads(output)),{'enabled','reason'})
        piped=self.run_command('telemetry','status',environment=environment)
        self.assertNotIn(b'is available',piped.stderr)
        # A non-terminal stdout means JSON output is in effect, so the line stays off although stderr is a terminal.
        master,slave=pty.openpty()
        try:
            process=subprocess.run([str(self.binary),'telemetry','status'],env=environment,stdout=subprocess.PIPE,stderr=slave)
        finally:
            os.close(slave)
        error=b''
        while True:
            try: chunk=os.read(master,4096)
            except OSError: break
            if not chunk: break
            error+=chunk
        os.close(master)
        self.assertEqual(process.returncode,0)
        self.assertNotIn(b'is available',error)
    def test_notice_is_not_printed_on_update(self):
        environment=self.notice_environment()
        cache=pathlib.Path(environment['SI_CONFIG_DIR'])/'latest.json'
        cache.write_text(json.dumps({'checked_at':int(time.time()),'version':'0.10.0'}))
        self.latest=b'0.5.0\n'
        output=self.run_tty('update',environment=environment)
        self.assertNotIn(b'is available',output)
        self.assertIn(b'unchanged: 0.5.0',output)
    def test_cache_age_selects_the_refresh(self):
        environment=self.notice_environment()
        cache=pathlib.Path(environment['SI_CONFIG_DIR'])/'latest.json'
        self.latest=b'0.10.0\n'
        self.requests.clear()
        cache.write_text(json.dumps({'checked_at':int(time.time())-86401,'version':'0.5.0'}))
        self.run_command('telemetry','status',environment=environment)
        self.assertTrue(self.wait_for(lambda: len(self.refresh_requests()) == 1))
        time.sleep(.5)
        self.assertEqual(len(self.refresh_requests()),1)
        self.requests.clear()
        cache.write_text(json.dumps({'checked_at':int(time.time()),'version':'0.5.0'}))
        self.run_command('telemetry','status',environment=environment)
        time.sleep(1)
        self.assertEqual(self.refresh_requests(),[])
    def test_a_failed_refresh_leaves_the_output_alone(self):
        environment=self.notice_environment()
        cache=pathlib.Path(environment['SI_CONFIG_DIR'])/'latest.json'
        cache.write_text(json.dumps({'checked_at':int(time.time()),'version':'0.5.0'}))
        baseline=self.run_command('telemetry','status','--json',environment=environment)
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0))
            port=listener.getsockname()[1]
        environment['SI_TEST_DOWNLOAD_ORIGIN']='http://127.0.0.1:'+str(port)
        cache.unlink()
        failed=self.run_command('telemetry','status','--json',environment=environment)
        self.assertEqual((failed.returncode,failed.stdout),(baseline.returncode,baseline.stdout))
        self.assertEqual(set(json.loads(failed.stdout)),{'enabled','reason'})

if __name__ == '__main__': unittest.main()
