import json
import pathlib
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[2]
SPEC_PATH = ROOT.parent / 'spec' / 'api.openapi.json'
COVERAGE_PATH = ROOT / 'api-coverage.toml'


class ApiCoverageMixin:
    def test_api_coverage(self):
        spec = json.loads(SPEC_PATH.read_text())
        operations = {}
        for path, methods in spec['paths'].items():
            for method, operation in methods.items():
                if isinstance(operation, dict) and 'operationId' in operation:
                    operations[operation['operationId']] = (method.upper(), path)
        coverage = tomllib.loads(COVERAGE_PATH.read_text())

        schema = json.loads((pathlib.Path(__file__).parent / 'command-surface.json').read_text())
        commands = set()

        def collect(command):
            if command['path']:
                commands.add(command['path'])
            for child in command['commands']:
                collect(child)

        collect(schema)

        problems = []
        for operation_id in sorted(set(operations) - set(coverage)):
            method, path = operations[operation_id]
            problems.append(
                f'unmapped operation {operation_id} ({method} {path}): add it to cli/api-coverage.toml'
            )
        for operation_id in sorted(set(coverage) - set(operations)):
            problems.append(
                f'unknown operation {operation_id}: remove it from cli/api-coverage.toml'
            )
        for operation_id, entry in sorted(coverage.items()):
            if isinstance(entry, str):
                if entry not in commands:
                    problems.append(
                        f'unknown command {entry!r} for {operation_id}: not a command of si'
                    )
                continue
            if not (isinstance(entry, dict) and set(entry) == {'excluded'} and isinstance(entry['excluded'], str)):
                problems.append(
                    f'invalid entry for {operation_id}: use a command path or {{ excluded = "..." }}'
                )
                continue
            reason = entry['excluded']
            allowed = (
                reason in {
                    'used by si login',
                    'only a signed-in person in the console may call it',
                    'a dashboard session route',
                    "the 0.10 inbox shim's old routes; si uses /svms/{ref}/messages",
                    "the batch form for 1 to 100 SVMs per request; si svm exec, cp and job call the SVM's own API",
                    "the dashboard's project-wide record of agent sessions; si svm agent sessions reads them from the SVM",
                    "the actor list of the dashboard's audit filter; si org audit --actor takes the actor's name",
                    'si org project rules reads and replaces the whole list',
                }
                or (reason.startswith('called by ') and reason.endswith(', not by users'))
            )
            if not allowed:
                problems.append(f'disallowed exclusion for {operation_id}: {reason}')

        if problems:
            self.fail('\n'.join(problems))
