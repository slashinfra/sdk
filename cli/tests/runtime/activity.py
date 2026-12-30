import json

from .fixture import ID, error_body


def activity_item(at_ms, *, events=(), hosts=(), cpu_millis=None, memory_mib=None, disk_mib=None, more_hosts=0):
    return {
        'machine': ID,
        'at_ms': at_ms,
        'cpu_millis': cpu_millis,
        'memory_mib': memory_mib,
        'disk_mib': disk_mib,
        'hosts': list(hosts),
        'events': list(events),
        'more_hosts': more_hosts,
        'more_events': 0,
    }


def page(items, next_cursor=None):
    return {'items': items, 'next_cursor': next_cursor, 'visible_from_ms': 1767225600000}


class ActivityMixin:
    def test_svm_activity(self):
        with self.subTest('table'):
            requests = []

            def route(method, path, body):
                requests.append((method, path))
                return 200, {}, page([
                    activity_item(1767225660000,
                                  events=[{'type': 'sleep', 'reason': 'memory_pressure', 'at_ms': 1767225660000},
                                          {'type': 'crash', 'at_ms': 1767225659000}],
                                  hosts=[{'name': 'api.github.com', 'connections': 12, 'blocked': 0, 'first_ms': 1767225610000},
                                         {'name': 'dns.google', 'connections': 0, 'blocked': 0, 'first_ms': 1767225605000},
                                         {'name': 'blocked.example', 'connections': 0, 'blocked': 3, 'first_ms': 1767225620000}],
                                  more_hosts=14),
                    activity_item(1767225600000,
                                  events=[{'type': 'wake', 'reason': 'terminal', 'at_ms': 1767225600000}]),
                ])
            self.server.route = route
            result = self.run_cli('svm', 'activity', 'web', piped=True)
            self.assertEqual(result.stdout.decode(), (
                'time                  activity         details\n'
                '2026-01-01 00:00:00Z  wake             terminal\n'
                '2026-01-01 00:00:05Z  dns.google       looked up\n'
                '2026-01-01 00:00:10Z  api.github.com   12 connections\n'
                '2026-01-01 00:00:20Z  blocked.example  3 blocked\n'
                '2026-01-01 00:00:59Z  crash            -\n'
                '2026-01-01 00:01:00Z  sleep            memory pressure\n'
                '2026-01-01 00:01:00Z  14 more hosts    not listed\n'
            ))
            self.assertEqual(result.stderr, b'')
            self.assertEqual([method for method, _ in requests], ['GET'])
            self.assertTrue(requests[0][1].startswith('/svms/web/activity?'))
            query = dict(part.split('=', 1) for part in requests[0][1].split('?', 1)[1].split('&'))
            self.assertEqual(query['limit'], '500')
            self.assertIn('from', query)
            self.assertIn('to', query)

        with self.subTest('--usage'):
            def route(method, path, body):
                return 200, {}, page([
                    activity_item(1767225660000, cpu_millis=420, memory_mib=1229, disk_mib=3482),
                    activity_item(1767225600000),
                ])
            self.server.route = route
            result = self.run_cli('svm', 'activity', 'web', '--usage', piped=True)
            self.assertEqual(result.stdout.decode(), (
                'time                  cpu   memory   disk\n'
                '2026-01-01 00:00:00Z  -     -        -\n'
                '2026-01-01 00:01:00Z  0.42  1.2 GiB  3.4 GiB\n'
            ))
            self.assertEqual(result.stderr, b'')

        with self.subTest('--json'):
            item = activity_item(1767225600000, events=[{'type': 'wake', 'reason': 'create', 'at_ms': 1767225600000}])
            self.server.route = lambda method, path, body: (200, {}, page([item]))
            result = self.run_cli('svm', 'activity', 'web', '--json', piped=True)
            self.assertEqual(json.loads(result.stdout), [item])

        with self.subTest('two pages'):
            requests = []
            older = activity_item(1767225600000, events=[{'type': 'wake', 'reason': 'create', 'at_ms': 1767225600000}])
            newer = activity_item(1767225660000, events=[{'type': 'sleep', 'reason': 'idle', 'at_ms': 1767225660000}])

            def route(method, path, body):
                requests.append(path)
                if 'cursor=' in path:
                    return 200, {}, page([older])
                return 200, {}, page([newer], next_cursor='page2')
            self.server.route = route
            result = self.run_cli('svm', 'activity', 'web', '--json', piped=True)
            self.assertEqual(json.loads(result.stdout), [older, newer])
            self.assertEqual(len(requests), 2)
            self.assertNotIn('cursor=', requests[0])
            self.assertIn('cursor=page2', requests[1])

        with self.subTest('no rows'):
            self.server.route = lambda method, path, body: (200, {}, page([]))
            result = self.run_cli('svm', 'activity', 'web', piped=True)
            self.assertEqual(result.stdout, b'')
            self.assertEqual(result.stderr, b'no activity in this time\n')

        with self.subTest('unknown SVM'):
            requests = []

            def route(method, path, body):
                requests.append((method, path))
                return 404, {}, error_body('svm_not_found')
            self.server.route = route
            result = self.run_cli('svm', 'activity', 'ghost', piped=True, code=4)
            self.assertIn(b'svm_not_found', result.stderr)
            self.assertEqual(requests, [('GET', requests[0][1])])
            self.assertTrue(requests[0][1].startswith('/svms/ghost/activity?'))
