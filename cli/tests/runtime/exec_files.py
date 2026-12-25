import json
import pathlib

from .fixture import ID


class ExecFilesMixin:
    def test_recursive_roundtrip(self):
        import io, tarfile
        directory = pathlib.Path(self.home.name)/'source'
        directory.mkdir()
        (directory/'test.txt').write_bytes(b'tree bytes')
        archive = b''
        def route(method,path,body):
            nonlocal archive
            if method == 'PUT': archive = body
            if method == 'GET': return 200,{},archive
            return 200,{'X-Exit-Code':'0'},b''
        self.server.route = route
        self.run_cli('svm', 'cp','-r',str(directory),ID+':tree')
        plain = archive
        with tarfile.open(fileobj=io.BytesIO(archive)) as tree:
            member = next(name for name in tree.getnames() if name.endswith('test.txt'))
            self.assertEqual(tree.extractfile(member).read(),b'tree bytes')
        (directory/'.gitignore').write_text('node_modules\n*.log\n!keep.log\n')
        (directory/'node_modules').mkdir()
        for name in ('node_modules/a.js', 'debug.log', 'keep.log', '.env.example'): (directory/name).write_text(name)
        (directory/'.git').mkdir()
        (directory/'.git/HEAD').write_text('ref')
        self.run_cli('svm', 'cp','-r','--gitignore',str(directory),ID+':tree')
        with tarfile.open(fileobj=io.BytesIO(archive)) as tree:
            files = {member.name for member in tree.getmembers() if member.isfile()}
        self.assertEqual(files, {'test.txt', '.gitignore', 'keep.log', '.env.example', '.git/HEAD'})
        refused = self.run_cli('svm', 'cp','-r','--gitignore',ID+':tree',str(directory),code=2)
        self.assertIn(b'--gitignore works on a copy to an SVM', refused.stderr)
        self.assertIn(b'Example: si svm cp', refused.stderr)
        destination = pathlib.Path(self.home.name)/'destination'
        archive = plain
        self.run_cli('svm', 'cp','-r',ID+':tree',str(destination))
        self.assertEqual((destination/'test.txt').read_bytes(),b'tree bytes')

    def test_job_start_reports_a_tool_that_did_not_start(self):
        def route(method, path, body):
            if path.startswith('/svms/'):
                return 200, {}, {'id': ID, 'name': 'web', 'state': 'running'}
            if path.startswith('/usr/bin/job'):
                return 200, {'X-Exit-Code': '1'}, (
                    b'job: first error\njob: /bin/bash: No such file or directory\n'
                )
            return 200, {}, b''
        self.server.route = route

        failed = self.run_cli('svm', 'job', 'start', ID, '-c', 'echo hi', code=1)
        self.assertEqual(
            failed.stderr,
            b'The job did not start: job: /bin/bash: No such file or directory\n',
        )
        self.assertEqual(failed.stdout, b'')

        failed_json = self.run_cli(
            'svm', 'job', 'start', ID, '-c', 'echo hi', '--json', code=1, piped=True
        )
        self.assertEqual(
            json.loads(failed_json.stdout),
            {
                'svm': ID,
                'id': ID,
                'state': 'not_started',
                'exit_code': 1,
                'stderr': 'job: first error\njob: /bin/bash: No such file or directory\n',
            },
        )
        self.assertEqual(failed_json.stderr, b'')

        for status, code in [(422, 'cwd_not_found'), (404, 'not_found')]:
            def missing_cwd_route(method, path, body, status=status, code=code):
                if path.startswith('/svms/'):
                    return 200, {}, {'id': ID, 'name': 'web', 'state': 'running'}
                return status, {'X-Si-Error': code}, b'svm: cd: /missing: No such file or directory\n'
            self.server.route = missing_cwd_route
            missing = self.run_cli(
                'svm', 'exec', ID, '--cwd', '/missing', '--json', '--', 'true', code=4, piped=True
            )
            self.assertEqual(
                json.loads(missing.stderr),
                {
                    'error': 'no directory /missing in the SVM; its home is /home/user',
                    'code': 'cwd_not_found',
                    'fix': 'Create the folder or change `cwd`.',
                    'docs': 'https://slashinfra.com/docs/reference/errors.md#cwd_not_found',
                },
            )
            self.assertEqual(missing.stdout, b'')
