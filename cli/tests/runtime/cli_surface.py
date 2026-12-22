import json
import pathlib


class CliSurfaceMixin:
    def test_exact_command_surface_and_help(self):
        expected = json.loads((pathlib.Path(__file__).parent/'command-surface.json').read_text())
        actual = json.loads(self.run_cli('--cli-schema').stdout)
        # The pool, node and storage commands stay callable but hidden from the public surface.
        hidden = {'org pool', 'org node', 'org storage'}
        def normalize(command):
            command['flags']=sorted((flag for flag in command['flags'] if flag['name'] not in ['-h','--help','--pool'] and (command['path']=='' or flag['name'] not in ['--json','--project'])),key=lambda flag:flag['name'])
            command['commands']=sorted([normalize(child) for child in command['commands'] if child['path'] not in hidden],key=lambda child:child['path'])
            return command
        self.assertEqual(normalize(actual),normalize(expected))
        def check_help(command):
            help = self.run_cli(*command['path'].split(),'--help').stdout.decode()
            self.assertIn('--help',help)
            runs = not command['commands'] or command['path'] == 'svm inbox'
            if runs:
                for flag in command['flags']: self.assertIn(flag['name'],help)
            elif command['path']:
                self.assertIn('Commands:', help)
            else:
                self.assertIn('All commands as JSON: si --cli-schema', help)
            output = command.get('output')
            if output and output['json'] != 'stream' and command['path']:
                lines = help.splitlines()
                start = lines.index(next(line for line in lines if line.startswith('Output: ')))
                self.assertTrue(lines[start].endswith(' record') or lines[start].endswith(' records'), lines[start])
                schema_line = lines.index(next(line for line in lines[start:] if line.startswith('  schema: ')))
                self.assertTrue(lines[schema_line].startswith('  schema: si schema '), lines[schema_line])
                properties = lines[start + 1:schema_line]
                self.assertTrue(properties, lines[start])
                for line in properties:
                    self.assertTrue(line.startswith('  '), line)
                    self.assertLessEqual(len(line), 100, line)
            for child in command['commands']: check_help(child)
        check_help(actual)
        # The commands that act on one SVM name it SVM in their usage line: optional for `use` (the picker) and for the default SVM elsewhere.
        for command, usage in [('svm default', '[SVM]'), ('svm start', '[SVM]'), ('svm rm', '[SVM]'), ('svm exec', '[SVM]'), ('svm shell', '[SVM]'),
                               ('svm port forward', '[SVM]'), ('svm port ls', '[SVM]'), ('svm job ls', '[SVM]'), ('svm snapshot create', '[SVM]'),
                               ('svm inbox enable', '[SVM]'), ('svm agent sessions', '[SVM]'), ('svm sleep', '<SVM> [MODE]'),
                               ('svm schedule ls', '[SVM]'), ('svm service ls', '[SVM]'), ('svm service start', '[SVM]'),
                               ('svm service add', '[SVM]'), ('svm terminal ls', '[SVM]'), ('svm terminal read', '[SVM]')]:
            with self.subTest(command=command):
                line = next(line for line in self.run_cli(*command.split(), '--help').stdout.decode().splitlines() if line.startswith('Usage:'))
                self.assertIn(f'si {command} [OPTIONS] {usage}', line)
