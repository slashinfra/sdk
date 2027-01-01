import json
import pathlib


class TelemetryFeedbackMixin:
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

        # The completed-command event: its exact properties and the agent from the fixed environment variables.
        (pathlib.Path(self.home.name)/'config.json').write_text(
            json.dumps({'api_url': self.environment['SI_API_URL'], 'telemetry_id': '11111111-1111-4111-8111-111111111111'}))

        def command_event(extra):
            server.posts.clear()
            server.received.clear()
            self.run_cli('schema', environment=extra)
            self.assertTrue(server.received.wait(2), 'no cli command event arrived')
            posted = list(server.posts)
            self.assertEqual(len(posted), 1)
            return json.loads(posted[0][2]), posted[0][2]

        payload, raw = command_event({})
        self.assertEqual(payload['event'], 'cli command')
        properties = payload['properties']
        self.assertEqual(set(properties), {'version', 'os', 'arch', 'ci', 'interactive', 'command', 'success',
                                           'duration_ms', 'agent', 'distinct_id', '$process_person_profile', '$geoip_disable'})
        self.assertEqual(properties['command'], 'schema')
        self.assertTrue(properties['success'])
        self.assertEqual(properties['agent'], 'none')
        self.assertEqual(properties['distinct_id'], '11111111-1111-4111-8111-111111111111')
        self.assertEqual(properties['$process_person_profile'], False)
        self.assertEqual(properties['$geoip_disable'], True)

        for variables, expected in [
            ({'CLAUDECODE': 'secret-claude-value'}, 'claude-code'),
            ({'CURSOR_AGENT': 'secret-cursor-value'}, 'cursor'),
            ({'CODEX_THREAD_ID': 'secret-codex-value'}, 'codex'),
            ({'GEMINI_CLI': 'secret-gemini-value'}, 'gemini-cli'),
            ({'CLAUDECODE': 'secret-one', 'CURSOR_AGENT': 'secret-two', 'CODEX_THREAD_ID': 'secret-three', 'GEMINI_CLI': 'secret-four'}, 'claude-code'),
            ({'CLAUDECODE': '', 'CURSOR_AGENT': '', 'CODEX_THREAD_ID': '', 'GEMINI_CLI': ''}, 'none'),
        ]:
            with self.subTest(agent=expected, variables=sorted(variables)):
                payload, raw = command_event(variables)
                self.assertEqual(payload['properties']['agent'], expected)
                for value in variables.values():
                    if value:
                        self.assertNotIn(value.encode(), raw)

        # SVMs and CI jobs come and go: each kind is one install, and no id is stored.
        config = pathlib.Path(self.home.name)/'config.json'
        identity = pathlib.Path(self.home.name)/'si-identity'
        identity.write_text('')
        for variables, expected in [({'SI_TEST_SVM_IDENTITY_PATH': str(identity)}, 'svm'), ({'CI': 'true'}, 'ci')]:
            with self.subTest(install=expected):
                config.write_text(json.dumps({'api_url': self.environment['SI_API_URL']}))
                payload, raw = command_event(variables)
                self.assertEqual(payload['properties']['distinct_id'], expected)
                self.assertNotIn('telemetry_id', json.loads(config.read_text()))

        # Another API than the public one is not use of the service. The proxy keeps a wrong send on this computer.
        proxy = self.environment.pop('SI_TELEMETRY_URL')
        config.write_text(json.dumps({'api_url': self.environment['SI_API_URL']}))
        self.run_cli('schema', environment={'HTTPS_PROXY': proxy})
        self.assertNotIn('telemetry_id', json.loads(config.read_text()))
