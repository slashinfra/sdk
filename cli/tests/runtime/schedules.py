import json

from .fixture import (
    ID,
    error_body,
)


class SchedulesMixin:
    def test_schedules(self):
        self.run_cli('svm', 'default', ID)
        schedule = {'id': '01JCK3AAAAAAAAAAAAAAAAAAAA', 'name': 'nightly', 'cron': '0 3 * * *',
                    'timezone': 'Europe/Berlin', 'action': {'type': 'command', 'command': 'make backup', 'timeout_s': 600},
                    'concurrency': 'skip', 'enabled': True, 'next_at': 1767225600000, 'created_ms': 0}
        self.server.route = lambda *args: (201, {}, schedule)
        self.assertEqual(self.run_cli('svm', 'schedule', 'add', ID, '--name', 'nightly', '--cron', '0 3 * * *',
                                      '--tz', 'Europe/Berlin', '--timeout', '600', '--', 'make', 'backup').stdout, b'nightly\n')
        method, path, _, body = self.server.requests[-1]
        self.assertEqual((method, path), ('POST', '/svms/' + ID + '/schedules'))
        self.assertEqual(json.loads(body), {
            'name': 'nightly', 'cron': '0 3 * * *', 'timezone': 'Europe/Berlin', 'concurrency': 'skip',
            'action': {'type': 'command', 'command': 'make backup', 'timeout_s': 600}})
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'schedule', 'add', '--name', 'nightly', '--cron', '0 3 * * *',
                                                 '--', 'make', 'backup').stdout), schedule)
        self.assertEqual(json.loads(self.server.requests[-1][3])['action'], {'type': 'command', 'command': 'make backup'})
        digest = {**schedule, 'name': 'digest', 'concurrency': 'allow',
                  'action': {'type': 'inbox', 'subject': 'Digest', 'text': 'The week starts'}}
        self.server.route = lambda *args: (201, {}, digest)
        self.run_cli('svm', 'schedule', 'add', '--name', 'digest', '--cron', '0 9 * * 1', '--concurrency', 'allow',
                     '--inbox-subject', 'Digest', '--inbox-text', 'The week starts')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {
            'name': 'digest', 'cron': '0 9 * * 1', 'concurrency': 'allow',
            'action': {'type': 'inbox', 'subject': 'Digest', 'text': 'The week starts'}})
        self.run_cli('svm', 'schedule', 'add', '--name', 'x', '--cron', '0 9 * * 1', '--inbox-subject', 'Digest',
                     '--inbox-text', 'T', '--', 'true', code=2)
        self.run_cli('svm', 'schedule', 'add', '--name', 'x', '--cron', '0 9 * * 1', code=2)
        self.run_cli('svm', 'schedule', 'add', '--name', 'x', '--cron', '0 9 * * 1', '--timeout', '60',
                     '--inbox-subject', 'S', '--inbox-text', 'T', code=2)
        self.server.route = lambda *args: (200, {}, [schedule])
        listing = self.run_cli('svm', 'schedule', 'ls', ID).stdout.decode()
        self.assertEqual(self.server.requests[-1][:2], ('GET', '/svms/' + ID + '/schedules'))
        for cell in ['id', 'name', 'cron', 'next', 'state', '01JCK3AAAAAAAAAAAAAAAAAAAA', 'nightly', '0 3 * * *',
                     '2026-01-01 00:00:00Z', 'on']:
            self.assertIn(cell, listing)
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'schedule', 'ls').stdout)[0]['next_at'], 1767225600000)
        self.server.route = lambda *args: (200, {}, schedule)
        listing = self.run_cli('svm', 'schedule', 'get', ID, '01JCK3AAAAAAAAAAAAAAAAAAAA').stdout.decode()
        self.assertEqual(self.server.requests[-1][:2],
                         ('GET', '/svms/' + ID + '/schedules/01JCK3AAAAAAAAAAAAAAAAAAAA'))
        for cell in ['id', 'name', 'cron', 'next', 'state', '01JCK3AAAAAAAAAAAAAAAAAAAA', 'nightly',
                     '0 3 * * *', '2026-01-01 00:00:00Z', 'on']:
            self.assertIn(cell, listing)
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'schedule', 'get', 'web',
                                                 '01JCK3AAAAAAAAAAAAAAAAAAAA').stdout), schedule)
        self.assertEqual(self.server.requests[-1][1],
                         '/svms/web/schedules/01JCK3AAAAAAAAAAAAAAAAAAAA')
        self.run_cli('svm', 'schedule', 'get', code=2)
        self.server.route = lambda *args: (200, {}, [])
        self.assertIn(b'no schedules; run si svm schedule add', self.run_cli('svm', 'schedule', 'ls').stderr)
        self.server.route = lambda *args: (204, {}, b'')
        self.assertIn(b'deleted schedule 01JCK3AAAAAAAAAAAAAAAAAAAA',
                      self.run_cli('svm', 'schedule', 'rm', ID, '01JCK3AAAAAAAAAAAAAAAAAAAA').stderr)
        self.assertEqual(self.server.requests[-1][:2],
                         ('DELETE', '/svms/' + ID + '/schedules/01JCK3AAAAAAAAAAAAAAAAAAAA'))
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'schedule', 'rm', '01JCK3AAAAAAAAAAAAAAAAAAAA').stdout),
                         {'id': '01JCK3AAAAAAAAAAAAAAAAAAAA', 'name': None, 'deleted': True})
        self.assertEqual(self.server.requests[-1][1], '/svms/' + ID + '/schedules/01JCK3AAAAAAAAAAAAAAAAAAAA')
        self.server.route = lambda *args: (202, {}, {'run': '01JCK3AAAAAAAAAAAAAAAAAAAA:1767225600000', 'due_ms': 1767225600000})
        self.assertEqual(self.run_cli('svm', 'schedule', 'run', '01JCK3AAAAAAAAAAAAAAAAAAAA').stdout,
                         b'01JCK3AAAAAAAAAAAAAAAAAAAA:1767225600000\n')
        self.assertEqual(self.server.requests[-1][:2],
                         ('POST', '/svms/' + ID + '/schedules/01JCK3AAAAAAAAAAAAAAAAAAAA/run'))
        runs = [{'id': '01JCK3AAAAAAAAAAAAAAAAAAAA:1767225600000', 'due_ms': 1767225600000,
                 'started_ms': 1767225601000, 'status': 'started', 'job': 7, 'detail': None}]
        self.server.route = lambda *args: (200, {}, runs)
        matches = self.run_cli('svm', 'schedule', 'runs', 'web', '01JCK3AAAAAAAAAAAAAAAAAAAA').stdout.decode()
        self.assertEqual(self.server.requests[-1][:2],
                         ('GET', '/svms/web/schedules/01JCK3AAAAAAAAAAAAAAAAAAAA/runs'))
        for cell in ['due', 'started', 'status', 'job', 'detail', '2026-01-01 00:00:00Z', '2026-01-01 00:00:01Z', 'started', '7']:
            self.assertIn(cell, matches)
        self.assertEqual(json.loads(self.run_cli('--json', 'svm', 'schedule', 'runs', ID, '01JCK3AAAAAAAAAAAAAAAAAAAA').stdout), runs)
        self.server.route = lambda *args: (200, {}, [])
        self.assertIn(b'the schedule has no runs; run si svm schedule run',
                      self.run_cli('svm', 'schedule', 'runs', '01JCK3AAAAAAAAAAAAAAAAAAAA').stderr)
        self.server.route = lambda *args: (200, {}, {**schedule, 'enabled': False})
        self.assertEqual(self.run_cli('svm', 'schedule', 'disable', '01JCK3AAAAAAAAAAAAAAAAAAAA').stdout, b'nightly disabled\n')
        method, path, _, body = self.server.requests[-1]
        self.assertEqual((method, path), ('PATCH', '/svms/' + ID + '/schedules/01JCK3AAAAAAAAAAAAAAAAAAAA'))
        self.assertEqual(json.loads(body), {'enabled': False})
        self.server.route = lambda *args: (200, {}, schedule)
        self.assertEqual(self.run_cli('svm', 'schedule', 'enable', '01JCK3AAAAAAAAAAAAAAAAAAAA').stdout, b'nightly enabled\n')
        self.assertEqual(json.loads(self.server.requests[-1][3]), {'enabled': True})
        self.server.route = lambda *args: (409, {}, error_body('schedule_limit'))
        self.assertIn(b'error: You have reached the limit of schedules. (schedule_limit)',
                      self.run_cli('svm', 'schedule', 'add', '--name', 'eleventh', '--cron', '0 3 * * *', '--', 'true', code=5).stderr)
        self.server.route = lambda *args: (400, {}, error_body('schedule_too_frequent'))
        self.assertIn(b'error: The schedule runs too often. (schedule_too_frequent)', self.run_cli('svm', 'schedule', 'enable', '01JCK3AAAAAAAAAAAAAAAAAAAA', code=1).stderr)
