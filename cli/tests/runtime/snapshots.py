import json

from .fixture import (
    ID,
    error_body,
)


class SnapshotsMixin:
    def test_snapshots(self):
        self.server.route = lambda *args: (202, {}, {'id': 'snap1', 'name': 'before-upgrade', 'state': 'creating'})
        created = self.run_cli('snapshot', 'create', ID, '--name', 'before-upgrade', '--json')
        self.assertEqual(json.loads(created.stdout)['id'], 'snap1')
        method, path, _, body = self.server.requests[-1]
        self.assertEqual((method, path, json.loads(body)), ('POST', '/svms/' + ID + '/snapshots', {'name': 'before-upgrade'}))
        self.run_cli('snapshot', 'create', ID)
        self.assertEqual(json.loads(self.server.requests[-1][3]), {})
        self.assertEqual(self.run_cli('snapshot', 'create', ID).stdout, b'snap1\n')

        self.server.route = lambda *args: (200, {}, [
            {'id': 'snap1', 'name': 'before-upgrade', 'state': 'ready', 'created_ms': 0, 'logical_bytes': 2097152, 'stored_bytes': 1048576, 'source': ID, 'used_by': [ID]},
            {'id': 'snap2', 'name': 'empty', 'state': 'creating', 'created_ms': 0, 'logical_bytes': 0, 'stored_bytes': 0, 'source': None, 'used_by': []},
        ])
        listing = self.run_cli('snapshot', 'ls').stdout
        self.assertEqual(self.server.requests[-1][1], '/snapshots')
        self.assertIn(b'1.0 MiB', listing)
        self.assertIn(b'before-upgrade', listing)
        self.assertIn(ID.encode(), listing)
        self.assertEqual(json.loads(self.run_cli('--json', 'snapshot', 'ls').stdout)[1]['id'], 'snap2')
        self.server.route = lambda *args: (200, {}, [])
        self.assertIn(b'no snapshots', self.run_cli('snapshot', 'ls').stderr)

        self.server.route = lambda *args: (200, {}, {'id': 'snap1', 'name': 'after-upgrade', 'state': 'ready'})
        self.assertEqual(self.run_cli('snapshot', 'rename', 'snap1', 'after-upgrade').stdout, b'renamed to after-upgrade\n')
        method, path, _, body = self.server.requests[-1]
        self.assertEqual((method, path, json.loads(body)), ('PATCH', '/snapshots/snap1', {'name': 'after-upgrade'}))

        self.server.route = lambda *args: (204, {}, b'')
        self.assertIn(b'deleted snapshot snap1', self.run_cli('snapshot', 'rm', 'snap1').stderr)
        self.assertEqual((self.server.requests[-1][0], self.server.requests[-1][1]), ('DELETE', '/snapshots/snap1'))
        self.assertEqual(json.loads(self.run_cli('--json', 'snapshot', 'rm', 'snap1').stdout),
                         {'id': 'snap1', 'name': 'snap1', 'deleted': True})
        self.assertEqual(json.loads(self.run_cli('--json', 'snapshot', 'rm', '0zs0pshr3x').stdout),
                         {'id': '0zs0pshr3x', 'name': None, 'deleted': True})
        self.server.route = lambda *args: (409, {}, error_body('snapshot_in_use', used_by=['abc1234567', 'def1234567']))
        self.assertIn(b'in use by abc1234567, def1234567', self.run_cli('snapshot', 'rm', 'snap1', code=1).stderr)

        self.server.route = lambda *args: (200, {}, {'id': ID, 'url': 'https://' + ID + '.slashinfra.dev'})
        self.run_cli('create', '--snapshot', 'snap1', '--name', 'restored')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 2048, 'name': 'restored', 'snapshot': 'snap1'})
        self.run_cli('create', '--fork', 'web', '--size', '4g')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 4096, 'fork_of': 'web'})
        self.run_cli('create', '--snapshot', 'snap1', '--fork', 'web', code=2)
