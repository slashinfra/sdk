import json
import pathlib
import platform
import time

from .fixture import (
    TELEMETRY_NOTICE,
    VERSION,
    error_body,
)


class TelemetryFeedbackMixin:
    def test_telemetry_payload_and_no_argument_leak(self):
        server = self.telemetry_capture()
        self.server.route = lambda *args: (200, {}, {'svms': [], 'next_cursor': None})
        self.run_cli('svm', 'ls', '--label', 'marker=argument-value-9f3c', '--json')
        self.assertTrue(server.received.wait(2), 'no telemetry event arrived')
        path, headers, body = server.posts[0]
        headers = {key.lower(): value for key, value in headers.items()}
        self.assertEqual(path, '/')
        self.assertEqual(headers['content-type'], 'application/json')
        payload = json.loads(body)
        self.assertEqual(set(payload), {'api_key', 'event', 'properties'})
        self.assertEqual(payload['event'], 'cli command')
        self.assertTrue(payload['api_key'].startswith('phc_'))
        properties = payload['properties']
        self.assertEqual(set(properties), {'command', 'version', 'os', 'arch', 'success', 'duration_ms', 'ci', 'interactive',
                                           'distinct_id', '$process_person_profile', '$geoip_disable'})
        self.assertEqual(properties['command'], 'svm ls')
        self.assertEqual(properties['version'], VERSION)
        self.assertEqual(properties['os'], 'macos' if platform.system() == 'Darwin' else 'linux')
        self.assertEqual(properties['arch'], 'aarch64' if platform.machine() in ['arm64', 'aarch64'] else 'x86_64')
        self.assertTrue(properties['success'])
        self.assertIsInstance(properties['duration_ms'], int)
        self.assertGreaterEqual(properties['duration_ms'], 0)
        self.assertFalse(properties['ci'])
        self.assertTrue(properties['interactive'])
        self.assertFalse(properties['$process_person_profile'])
        self.assertTrue(properties['$geoip_disable'])
        self.assertNotIn('$ip', properties)
        self.assertRegex(properties['distinct_id'],
                         r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')
        self.assertNotIn(b'argument-value-9f3c', body)
        self.assertNotIn(b'marker', body)
        config = json.loads((pathlib.Path(self.home.name)/'config.json').read_text())
        self.assertEqual(config['telemetry_id'], properties['distinct_id'])

    def test_telemetry_reports_the_api_error_code_and_command_path(self):
        server = self.telemetry_capture()
        self.server.route = lambda *args: (403, {}, error_body('forbidden'))
        self.run_cli('org', 'project', 'ls', code=3)
        self.assertTrue(server.received.wait(2), 'no telemetry event arrived')
        properties = json.loads(server.posts[0][2])['properties']
        self.assertEqual(properties['command'], 'org project ls')
        self.assertFalse(properties['success'])
        self.assertEqual(properties['error'], 'forbidden')
        self.assertEqual(set(properties), {'command', 'version', 'os', 'arch', 'success', 'error', 'duration_ms', 'ci',
                                           'interactive', 'distinct_id', '$process_person_profile', '$geoip_disable'})

    def test_telemetry_is_disabled_by_config_and_both_environment_switches(self):
        server = self.telemetry_capture()
        self.server.route = lambda *args: (200, {}, {'svms': [], 'next_cursor': None})
        cases = [
            ('config', {}, {'telemetry': False}, 'off (config)'),
            ('SI_TELEMETRY', {'SI_TELEMETRY': '0'}, {}, 'off (SI_TELEMETRY)'),
            ('DO_NOT_TRACK', {'DO_NOT_TRACK': '1'}, {}, 'off (DO_NOT_TRACK)'),
        ]
        for name, environment, config, status in cases:
            with self.subTest(switch=name):
                self.environment.pop('SI_TELEMETRY', None)
                self.environment.pop('DO_NOT_TRACK', None)
                self.environment.update(environment)
                (pathlib.Path(self.home.name)/'config.json').write_text(
                    json.dumps({'api_url': self.environment['SI_API_URL'], 'telemetry_notice': True, **config}))
                server.posts.clear()
                server.received.clear()
                self.run_cli('svm', 'ls', '--json')
                self.assertFalse(server.received.wait(.4), name)
                self.assertEqual(self.run_cli('telemetry', 'status').stdout, (status + '\n').encode())
                self.assertFalse(server.received.wait(.4), name)
                body = json.loads(self.run_cli('--json', 'telemetry', 'status').stdout)
                self.assertEqual((body['enabled'], body['reason']), (False, name))
                self.assertFalse(server.received.wait(.4), name)

    def test_telemetry_notice_prints_once_and_its_run_sends_nothing(self):
        server = self.telemetry_capture()
        (pathlib.Path(self.home.name)/'config.json').unlink()
        self.server.route = lambda *args: (200, {}, {'svms': [], 'next_cursor': None})
        first = self.run_cli('svm', 'ls', '--json', stderr_pty=True)
        self.assertEqual(first.stderr, TELEMETRY_NOTICE)
        self.assertFalse(server.received.wait(.4))
        config = json.loads((pathlib.Path(self.home.name)/'config.json').read_text())
        self.assertTrue(config['telemetry_notice'])
        self.assertNotIn('telemetry_id', config)
        second = self.run_cli('svm', 'ls', '--json', stderr_pty=True)
        self.assertEqual(second.stderr, b'')
        self.assertTrue(server.received.wait(2))
        config = json.loads((pathlib.Path(self.home.name)/'config.json').read_text())
        self.assertEqual(config['telemetry_id'], json.loads(server.posts[0][2])['properties']['distinct_id'])

    def test_telemetry_notice_needs_a_terminal(self):
        self.telemetry_capture()
        (pathlib.Path(self.home.name)/'config.json').unlink()
        self.server.route = lambda *args: (200, {}, {'svms': [], 'next_cursor': None})
        output = self.run_cli('svm', 'ls', '--json')
        self.assertEqual(output.stderr, b'')
        self.assertNotIn(b'si sends anonymous usage data', output.stdout)
        config = json.loads((pathlib.Path(self.home.name)/'config.json').read_text())
        self.assertFalse(config.get('telemetry_notice', False))

    def test_telemetry_exempt_commands_send_nothing_and_show_no_notice(self):
        server = self.telemetry_capture()
        (pathlib.Path(self.home.name)/'config.json').unlink()
        for args in [['telemetry', 'status'], ['--version'], ['--help']]:
            with self.subTest(args=args):
                output = self.run_cli(*args)
                self.assertNotIn(b'si sends anonymous usage data', output.stderr)
                self.assertFalse(server.received.wait(.4))
        self.assertFalse((pathlib.Path(self.home.name)/'config.json').exists())

    def test_telemetry_off_deletes_the_install_id_and_on_restores_it(self):
        self.telemetry_capture(telemetry_id='11111111-1111-4111-8111-111111111111')
        self.assertEqual(self.run_cli('telemetry', 'off').stdout, b'Telemetry is off.\n')
        config = json.loads((pathlib.Path(self.home.name)/'config.json').read_text())
        self.assertIs(config['telemetry'], False)
        self.assertNotIn('telemetry_id', config)
        self.assertEqual(self.run_cli('telemetry', 'status').stdout, b'off (config)\n')
        self.assertEqual(self.run_cli('telemetry', 'on').stdout, b'Telemetry is on.\n')
        self.assertEqual(self.run_cli('telemetry', 'status').stdout, b'on\n')
        config = json.loads((pathlib.Path(self.home.name)/'config.json').read_text())
        self.assertIs(config['telemetry'], True)

    def test_telemetry_does_not_block_the_foreground(self):
        server = self.telemetry_capture()
        server.delay = 2
        self.server.route = lambda *args: (200, {}, {'svms': [], 'next_cursor': None})
        started = time.monotonic()
        self.run_cli('svm', 'ls', '--json')
        self.assertLess(time.monotonic() - started, .5)
        deadline = time.monotonic() + 5
        while not server.posts and time.monotonic() < deadline:
            time.sleep(.02)
        self.assertTrue(server.posts, 'no telemetry event arrived')
        self.assertEqual(json.loads(server.posts[0][2])['properties']['command'], 'svm ls')
        server.posts.clear()
        server.received.clear()
        self.environment['SI_TELEMETRY'] = '0'
        self.run_cli('svm', 'ls', '--json')
        self.assertFalse(server.received.wait(2), 'a disabled telemetry command sent an event')

    def test_telemetry_dead_endpoint_adds_at_most_a_second(self):
        self.telemetry_capture()
        self.server.route = lambda *args: (200, {}, {'svms': [], 'next_cursor': None})
        self.environment['SI_TELEMETRY'] = '0'
        started = time.monotonic()
        baseline = self.run_cli('svm', 'ls', '--json')
        baseline_seconds = time.monotonic() - started
        self.environment.pop('SI_TELEMETRY')
        self.environment['SI_TELEMETRY_URL'] = self.dead_endpoint()
        started = time.monotonic()
        dead = self.run_cli('svm', 'ls', '--json')
        dead_seconds = time.monotonic() - started
        self.assertEqual((dead.returncode, dead.stdout, dead.stderr), (baseline.returncode, baseline.stdout, baseline.stderr))
        self.assertLess(dead_seconds - baseline_seconds, 2.0)

    def test_feedback_sends_a_survey_response_without_a_telemetry_event(self):
        server = self.telemetry_capture(telemetry=False, telemetry_id='11111111-1111-4111-8111-111111111111')
        self.environment['SI_FEEDBACK_SURVEY_ID'] = 'survey-9f3c'
        output = self.run_cli('feedback', 'si_abcdefgh leaked and the app hangs')
        self.assertEqual(output.stdout, b'Thanks, your feedback was sent.\n')
        self.assertNotIn(b'si sends anonymous usage data', output.stderr)
        self.assertTrue(server.received.wait(2), 'no feedback event arrived')
        self.assertEqual(len(server.posts), 1)
        payload = json.loads(server.posts[0][2])
        self.assertEqual(payload['event'], 'survey sent')
        properties = payload['properties']
        self.assertEqual(set(properties), {'$survey_id', '$survey_response', '$survey_response_7f696537-cddf-4017-8b81-2d40a5e85ae4',
                                           '$survey_questions', '$survey_submission_id', '$survey_completed', 'distinct_id', 'version',
                                           'os', 'arch', 'ci', 'interactive', '$process_person_profile', '$geoip_disable'})
        self.assertEqual(properties['$survey_id'], 'survey-9f3c')
        self.assertEqual(properties['$survey_response'], '[redacted] leaked and the app hangs')
        self.assertEqual(properties['$survey_response_7f696537-cddf-4017-8b81-2d40a5e85ae4'], '[redacted] leaked and the app hangs')
        self.assertEqual(properties['$survey_questions'], [{
            'id': '7f696537-cddf-4017-8b81-2d40a5e85ae4',
            'question': "Got feedback? Tell us what's on your mind – bugs, ideas, or anything else.",
            'response': '[redacted] leaked and the app hangs',
        }])
        self.assertRegex(properties['$survey_submission_id'],
                         r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')
        self.assertTrue(properties['$survey_completed'])
        self.assertEqual(properties['distinct_id'], '11111111-1111-4111-8111-111111111111')
        self.assertNotIn(b'si_abcdefgh', server.posts[0][2])
        another = self.run_cli('--json', 'feedback', 'another note')
        self.assertEqual(json.loads(another.stdout)['sent'], True)
        self.assertTrue(server.received.wait(2), 'no feedback event arrived')
        self.assertEqual(len(server.posts), 2)
        submission_id = json.loads(server.posts[1][2])['properties']['$survey_submission_id']
        self.assertEqual(json.loads(another.stdout), {'sent': True, 'id': submission_id})
        self.assertNotEqual(submission_id, properties['$survey_submission_id'])

    def test_feedback_goes_to_the_product_survey_by_default(self):
        server = self.telemetry_capture()
        self.run_cli('feedback', 'the docs are clear')
        self.assertTrue(server.received.wait(2), 'no feedback event arrived')
        self.assertEqual(json.loads(server.posts[0][2])['properties']['$survey_id'], '01a27516-e0fd-0000-e7f2-6720cbc09cb9')

    def test_feedback_reads_standard_input_and_enforces_its_limits(self):
        server = self.telemetry_capture()
        self.environment['SI_FEEDBACK_SURVEY_ID'] = 'survey-9f3c'
        self.run_cli('feedback', '-', input=b'from standard input\n')
        self.assertTrue(server.received.wait(2))
        payload = json.loads(server.posts[0][2])
        self.assertEqual(payload['properties']['$survey_response'], 'from standard input')
        self.assertRegex(payload['properties']['distinct_id'],
                         r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')
        self.assertNotIn('telemetry_id', json.loads((pathlib.Path(self.home.name)/'config.json').read_text()))
        self.assertEqual(self.run_cli('feedback', '', code=2).stderr,
                         b'error: feedback text is empty (invalid_arguments)\n'
                         b'  fix: run si feedback --help\n'
                         b'  docs: https://slashinfra.com/docs/cli/feedback.md\n')
        self.assertEqual(self.run_cli('feedback', '   ', code=2).stderr,
                         b'error: feedback text is empty (invalid_arguments)\n'
                         b'  fix: run si feedback --help\n'
                         b'  docs: https://slashinfra.com/docs/cli/feedback.md\n')
        self.assertEqual(self.run_cli('feedback', '-', input=b'x'*(8*1024+1), code=2).stderr,
                         b'error: feedback is over 8 KiB; shorten it (invalid_arguments)\n'
                         b'  fix: run si feedback --help\n'
                         b'  docs: https://slashinfra.com/docs/cli/feedback.md\n')

    def test_feedback_a_failed_send(self):
        server = self.telemetry_capture()
        self.environment['SI_FEEDBACK_SURVEY_ID'] = 'survey-9f3c'
        server.status = 500
        refused = self.run_cli('feedback', 'hello', code=1)
        self.assertTrue(refused.stderr.startswith(
            b'error: cannot send feedback: the capture endpoint answered 500 Internal Server Error (cli_error)\n'
            b'  fix: retry; if it repeats, run si feedback "cannot send feedback: the capture endpoint answered 500 Internal Server Error"\n'
            b'  docs: https://slashinfra.com/docs/reference/errors.md#cli_error\n'), refused.stderr)
        self.assertNotIn(b'Thanks', refused.stdout)
