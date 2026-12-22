import json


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
