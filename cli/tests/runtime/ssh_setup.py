import json
import pathlib
import stat

from .fixture import BINARY, ID


class SshSetupMixin:
    def test_ssh_setup(self):
        help = self.run_cli('setup', 'ssh', '--help').stdout.decode()
        self.assertIn('Let ssh, scp, rsync and editors on this computer reach every SVM by name', help)
        self.assertIn('Remove the block that si setup ssh added', help)
        home = pathlib.Path(self.home.name)
        self.environment['HOME'] = str(home)
        ssh_dir = home/'.ssh'
        config = ssh_dir/'config'
        executable = str(pathlib.Path(BINARY).resolve())
        block = ('# >>> si >>>\n'
                 'Host *.slashinfra.dev\n'
                 '  User user\n'
                 f'  ProxyCommand "{executable}" svm port forward --stdio %h 22\n'
                 '# <<< si <<<\n')
        added = 'Added SSH access to ~/.ssh/config. Try: ssh <name>.slashinfra.dev\n'
        result = self.run_cli('setup', 'ssh')
        self.assertEqual(result.stdout, b'')
        self.assertEqual(result.stderr, added.encode())
        self.assertEqual(config.read_text(), block + '\n')
        self.assertEqual(stat.S_IMODE(ssh_dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(config.stat().st_mode), 0o600)
        before = config.read_bytes()
        result = self.run_cli('setup', 'ssh')
        self.assertEqual(result.stderr, b'SSH access is already set up in ~/.ssh/config.\n')
        self.assertEqual(config.read_bytes(), before)
        result = self.run_cli('--json', 'setup', 'ssh')
        self.assertEqual(json.loads(result.stdout), {'path': str(config), 'changed': False})

        original = b'Host example\n  HostName example.com\n  User alice\n'
        config.write_bytes(original)
        result = self.run_cli('setup', 'ssh')
        self.assertEqual(result.stderr, added.encode())
        self.assertEqual(config.read_text(), block + '\n' + original.decode())
        self.assertIn('Host example\n  HostName example.com\n  User alice\n', config.read_text())
        result = self.run_cli('--json', 'setup', 'ssh', '--remove')
        self.assertEqual(json.loads(result.stdout), {'path': str(config), 'changed': True})
        self.assertEqual(config.read_bytes(), original)
        result = self.run_cli('setup', 'ssh', '--remove')
        self.assertEqual(result.stderr, b'No SSH access to remove in ~/.ssh/config.\n')
        self.assertEqual(config.read_bytes(), original)
        self.run_cli('setup', 'ssh')
        result = self.run_cli('setup', 'ssh', '--remove')
        self.assertEqual(result.stderr, b'Removed SSH access from ~/.ssh/config.\n')
        self.assertEqual(config.read_bytes(), original)
        config.unlink()
        result = self.run_cli('--json', 'setup', 'ssh')
        self.assertEqual(json.loads(result.stdout), {'path': str(config), 'changed': True})
        self.assertEqual(config.read_text(), block + '\n')

    def test_ssh_setup_names_the_hosts_of_the_logins_environment(self):
        home = pathlib.Path(self.home.name)
        self.environment['HOME'] = str(home)
        for record_host, hint in [(ID + '.slashinfra.dev', 'ssh <name>.slashinfra.dev'),
                                  (ID + '-dev.slashinfra.dev', 'ssh <name>-dev.slashinfra.dev')]:
            with self.subTest(hint=hint):
                for leftover in [home/'.ssh'/'config', home/'cache.json']:
                    if leftover.exists(): leftover.unlink()
                self.server.route = lambda method, path, body, record_host=record_host: (
                    200, {}, {'id': ID, 'name': 'web', 'host': record_host, 'state': 'running', 'created_ms': 0})
                self.run_cli('svm', 'default', 'web')
                result = self.run_cli('setup', 'ssh')
                self.assertEqual(result.stderr.decode(), f'Added SSH access to ~/.ssh/config. Try: {hint}\n')
