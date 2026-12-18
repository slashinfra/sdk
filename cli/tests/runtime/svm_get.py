import json
import os
import pathlib
import stat

from .fixture import (
    ID,
    error_body,
    svm_detail,
)

NOW_MS = 1797609731000
NOW_TEXT = '2026-12-18T16:02:11Z'
DOWN = 'http://127.0.0.1:1'


class SvmGetMixin:
    def identity(self):
        path = pathlib.Path(self.home.name) / 'si-identity'
        path.write_text('#!/bin/sh\n[ "$1" = "--audience" ] || exit 1\necho fixture-assertion\n')
        path.chmod(0o755)
        return str(path)

    def test_svm_get_cache_and_errors(self):
        detail = svm_detail()
        self.server.route = lambda method, path, body: (200, {}, detail) if path in ('/svms/web', '/svms/self') else (404, {}, error_body('not_found'))
        # A live self answer writes the cache with mode 0600.
        inside = {'SI_API_KEY': '', 'SI_TEST_SVM_IDENTITY_PATH': self.identity(), 'SI_TEST_NOW_MS': str(NOW_MS)}
        self.assertEqual(self.run_cli('svm', 'get', environment=inside).returncode, 0)
        cache = pathlib.Path(self.home.name) / 'svm-self.json'
        self.assertTrue(cache.exists())
        self.assertEqual(stat.S_IMODE(os.stat(cache).st_mode), 0o600)
        saved = json.loads(cache.read_text())
        self.assertEqual(saved['checked_ms'], NOW_MS)
        self.assertEqual(saved['record'], detail)

        # A fresh cache answers this SVM with exit 0 when the API is unreachable.
        down = {**inside, 'SI_API_URL': DOWN}
        fallback = self.run_cli('svm', 'get', environment=down)
        self.assertIn(f'checked      {NOW_TEXT} (cached, API unreachable:'.encode(), fallback.stdout)
        self.assertIn(b'name         web\n', fallback.stdout)
        self.assertEqual(fallback.stderr, b'')
        as_json = self.run_cli('--json', 'svm', 'get', environment=down)
        self.assertEqual(json.loads(as_json.stdout), detail)
        self.assertTrue(as_json.stderr.startswith(f'warning: cached at {NOW_TEXT}; API unreachable:'.encode()), as_json.stderr)

        # A 5xx uses the cache too, and its reason names the status.
        self.server.route = lambda *args: (500, {}, b'boom')
        server_down = self.run_cli('svm', 'get', environment=inside)
        self.assertIn(f'checked      {NOW_TEXT} (cached, API unreachable: HTTP 500)'.encode(), server_down.stdout)

        # A cache older than an hour is a miss: the normal error, non-zero.
        saved['checked_ms'] = NOW_MS - 3_600_001
        cache.write_text(json.dumps(saved))
        old = self.run_cli('svm', 'get', environment=down, code=1)
        self.assertEqual(old.stdout, b'')
        self.assertIn(b'error: ', old.stderr)
        old_json = self.run_cli('--json', 'svm', 'get', environment=down, code=1)
        self.assertEqual(old_json.stdout, b'')
        body = json.loads(old_json.stderr)
        self.assertEqual(set(body), {'error', 'code', 'fix', 'docs'})

        # A refusal answer never uses the fresh cache.
        cache.write_text(json.dumps(saved | {'checked_ms': NOW_MS}))
        self.server.route = lambda *args: (403, {}, error_body('forbidden'))
        refused = self.run_cli('svm', 'get', environment=inside, code=3)
        self.assertEqual(refused.stdout, b'')
        self.assertIn(b'error: This request is not allowed. (forbidden)', refused.stderr)
        refused_json = self.run_cli('--json', 'svm', 'get', environment=inside, code=3)
        self.assertEqual(refused_json.stdout, b'')
        self.assertEqual(json.loads(refused_json.stderr)['code'], 'forbidden')

        # Inside this SVM without a name argument, the email-off hint has no SVM.
        off = svm_detail()
        off['inbox'] = {**off['inbox'], 'enabled': False}
        self.server.route = lambda *args: (200, {}, off)
        no_name = self.run_cli('svm', 'get', environment=inside)
        self.assertIn(b'email        web-rg3x@slashinfra.dev (off; turn it on: si svm inbox enable)\n', no_name.stdout)

        # The GitHub line is the text of `si svm github <svm>`.
        attached = svm_detail(github='conn_0123456789')
        def github_route(method, path, body):
            if path == '/connections':
                return 200, {}, [{'id': 'conn_0123456789', 'provider': 'github', 'account': 'octo-org',
                                   'status': 'active', 'created_ms': 0}]
            return 200, {}, attached
        self.server.route = github_route
        named = self.run_cli('svm', 'get', 'web')
        self.assertIn(b'github       github octo-org (conn_0123456789)\n', named.stdout)
