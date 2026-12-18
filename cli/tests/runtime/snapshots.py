import json
import subprocess

from .fixture import (
    BINARY,
    ID,
    error_body,
    run_with_terminal_answer,
    spawn,
)


class SnapshotsMixin:
    def test_snapshots(self):
        self.server.route = lambda *args: (202, {}, {'id': 'snap1', 'name': 'before-upgrade', 'state': 'creating'})
        created = self.run_cli('svm', 'snapshot', 'create', ID, '--name', 'before-upgrade', '--json')
        self.assertEqual(json.loads(created.stdout)['id'], 'snap1')
        method, path, _, body = self.server.requests[-1]
        self.assertEqual((method, path, json.loads(body)), ('POST', '/svms/' + ID + '/snapshots', {'name': 'before-upgrade'}))
        self.run_cli('svm', 'snapshot', 'create', ID)
        self.assertEqual(json.loads(self.server.requests[-1][3]), {})
        self.assertEqual(self.run_cli('svm', 'snapshot', 'create', ID).stdout, b'snap1\n')

        self.server.route = lambda *args: (200, {}, [
            {'id': 'snap1', 'name': 'before-upgrade', 'state': 'ready', 'created_ms': 0, 'logical_bytes': 2097152, 'stored_bytes': 1048576, 'source': ID, 'used_by': [ID]},
            {'id': 'snap2', 'name': 'empty', 'state': 'creating', 'created_ms': 0, 'logical_bytes': 0, 'stored_bytes': 0, 'source': None, 'used_by': []},
        ])
        listing = self.run_cli('svm', 'snapshot', 'ls').stdout
        self.assertEqual(self.server.requests[-1][1], '/snapshots')
        self.assertIn(b'1.0 MiB', listing)
        self.assertIn(b'before-upgrade', listing)
        self.assertIn(ID.encode(), listing)
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'snapshot', 'ls').stdout)[1]['id'], 'snap2')
        self.server.route = lambda *args: (200, {}, [])
        self.assertIn(b'no snapshots', self.run_cli('svm', 'snapshot', 'ls').stderr)

        self.server.route = lambda *args: (200, {}, {'id': 'snap1', 'name': 'after-upgrade', 'state': 'ready'})
        self.assertEqual(self.run_cli('svm', 'snapshot', 'rename', 'snap1', 'after-upgrade').stdout, b'renamed to after-upgrade\n')
        method, path, _, body = self.server.requests[-1]
        self.assertEqual((method, path, json.loads(body)), ('PATCH', '/snapshots/snap1', {'name': 'after-upgrade'}))

        self.server.route = lambda *args: (204, {}, b'')
        self.assertIn(b'deleted snapshot snap1', self.run_cli('svm', 'snapshot', 'rm', 'snap1', '--yes').stderr)
        self.assertEqual((self.server.requests[-1][0], self.server.requests[-1][1]), ('DELETE', '/snapshots/snap1'))
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'snapshot', 'rm', 'snap1', '--yes').stdout),
                         {'id': 'snap1', 'name': 'snap1', 'deleted': True})
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'snapshot', 'rm', '0zs0pshr3x', '--yes').stdout),
                         {'id': '0zs0pshr3x', 'name': None, 'deleted': True})
        self.server.route = lambda *args: (409, {}, error_body('snapshot_in_use', used_by=['abc1234567', 'def1234567']))
        self.assertIn(b'in use by abc1234567, def1234567', self.run_cli('svm', 'snapshot', 'rm', 'snap1', '--yes', code=1).stderr)

        self.server.route = lambda *args: (200, {}, {'id': ID, 'url': 'https://' + ID + '.slashinfra.dev'})
        self.run_cli('svm', 'create', '--snapshot', 'snap1', '--name', 'restored')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 2048, 'name': 'restored', 'snapshot': 'snap1'})
        self.run_cli('svm', 'create', '--fork', 'web', '--size', '4g')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'compute_mode': 'shared', 'memory_mib': 4096, 'fork_of': 'web'})
        self.run_cli('svm', 'create', '--snapshot', 'snap1', '--fork', 'web', code=2)

    def test_snapshot_rm_confirmation(self):
        self.server.route = lambda *args: (204, {}, b'')
        self.server.requests.clear()
        refused = self.run_cli('--json', 'svm', 'snapshot', 'rm', 'snap1', code=2)
        body = json.loads(refused.stderr)
        self.assertEqual(body['error'], 'Deleting needs confirmation.')
        self.assertEqual(body['code'], 'confirmation_required')
        self.assertEqual(body['fix'], 'Deleting needs --yes without a terminal.')
        self.assertEqual(body['next'], 'si --json svm snapshot rm snap1 --yes')
        self.assertEqual(self.server.requests, [])
        self.assertIn(b'deleted snapshot snap1', self.run_cli('svm', 'snapshot', 'rm', 'snap1', '--yes').stderr)
        self.assertIn(b'deleted snapshot snap1', self.run_cli('svm', 'snapshot', 'rm', 'snap1', '-y').stderr)
        for answer, deleted in [(b'y\n', True), (b'yes\n', True), (b'n\n', False), (b'no\n', False)]:
            with self.subTest(answer=answer):
                self.server.requests.clear()
                code, output = run_with_terminal_answer(
                    [BINARY, 'svm', 'snapshot', 'rm', 'snap1'], self.environment, answer)
                self.assertIn(b'Delete snapshot snap1? [y/N]', output)
                if deleted:
                    self.assertEqual(code, 0)
                    self.assertIn(b'deleted snapshot snap1', output)
                    self.assertTrue(any(method == 'DELETE' for method, _, _, _ in self.server.requests))
                else:
                    self.assertEqual(code, 1)
                    self.assertIn(b'Not deleted.', output)
                    self.assertFalse(any(method == 'DELETE' for method, _, _, _ in self.server.requests))

    def test_snapshot_create_wait(self):
        created = {'id': 'snap1', 'name': 'before-upgrade', 'state': 'creating'}
        ready = {'id': 'snap1', 'name': 'before-upgrade', 'state': 'ready', 'created_ms': 0}
        polls = []
        def route(method, path, body):
            if method == 'POST' and path == '/svms/' + ID + '/snapshots':
                return 202, {}, created
            if method == 'GET' and path == '/snapshots/snap1':
                polls.append(path)
                return 200, {}, ready if len(polls) == 2 else created
            return 404, {}, error_body('not_found')
        self.server.route = route
        process = spawn([BINARY, 'svm', 'snapshot', 'create', ID, '--wait', '--json'],
                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        env=self.environment)
        stdout, stderr = process.communicate(timeout=10)
        self.assertEqual(process.returncode, 0, stderr.decode())
        self.assertEqual(json.loads(stdout), ready)
        self.assertEqual(polls, ['/snapshots/snap1', '/snapshots/snap1'])

        failed_state = {'id': 'snap1', 'name': 'before-upgrade', 'state': 'failed'}
        def failing_route(method, path, body):
            if method == 'POST':
                return 202, {}, created
            return 200, {}, failed_state
        self.server.route = failing_route
        failed = self.run_cli('--json', 'svm', 'snapshot', 'create', ID, '--wait', code=1)
        refusal = json.loads(failed.stderr)
        self.assertEqual(refusal['error'], 'Snapshot before-upgrade failed.')
        self.assertEqual(refusal['code'], 'snapshot_failed')
        self.assertEqual(refusal['fix'], 'Create the snapshot again; if it fails again, run si feedback.')
        self.assertEqual(refusal['next'], 'si svm snapshot create <svm> --wait')

        self.server.route = lambda method, path, body: (202, {}, created) if method == 'POST' else (200, {}, created)
        timed_out = self.run_cli('--json', 'svm', 'snapshot', 'create', ID, '--wait', '--timeout', '1', code=75)
        refusal = json.loads(timed_out.stderr)
        self.assertEqual(refusal['error'], 'Snapshot before-upgrade is not ready after 1 s.')
        self.assertEqual(refusal['code'], 'wait_timeout')
        self.assertEqual(refusal['fix'], 'Wait longer or check its state.')
        self.assertEqual(refusal['next'], 'si svm snapshot ls')
