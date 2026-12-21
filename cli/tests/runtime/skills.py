import json
import pathlib
import subprocess
import tempfile

from .fixture import VERSION


class SkillsMixin:
    def skills_directory(self):
        return pathlib.Path(__file__).resolve().parents[3] / 'skills'

    def expected_installed(self, skill):
        text = (self.skills_directory() / skill / 'SKILL.md').read_text()
        if skill == 'si-sdk':
            text = text.replace('\n---\n', f'\nmetadata:\n  version: {VERSION}\n---\n', 1)
        return text

    def test_skill_install_and_uninstall_user_scope(self):
        home = pathlib.Path(self.home.name)
        environment = {'HOME': str(home)}
        installed = self.run_cli('skill', 'install', '--user', piped=True, environment=environment)
        self.assertEqual(installed.stdout.decode(), ''.join([
            f'installed si {VERSION} → ~/.claude/skills/si\n',
            f'installed si {VERSION} → ~/.agents/skills/si\n',
            f'installed si-sdk {VERSION} → ~/.claude/skills/si-sdk\n',
            f'installed si-sdk {VERSION} → ~/.agents/skills/si-sdk\n',
        ]))
        self.assertEqual(installed.stderr, b'')
        files = [
            home / '.claude/skills/si/SKILL.md',
            home / '.agents/skills/si/SKILL.md',
            home / '.claude/skills/si-sdk/SKILL.md',
            home / '.agents/skills/si-sdk/SKILL.md',
        ]
        for path, skill in zip(files, ['si', 'si', 'si-sdk', 'si-sdk']):
            with self.subTest(path=path):
                self.assertEqual(path.read_text(), self.expected_installed(skill))
        before = {path: (path.stat().st_ino, path.stat().st_mtime_ns) for path in files}
        again = self.run_cli('skill', 'install', '--user', piped=True, environment=environment)
        self.assertEqual(again.stdout, installed.stdout)
        self.assertEqual(again.stderr, b'')
        self.assertEqual({path: (path.stat().st_ino, path.stat().st_mtime_ns) for path in files}, before)

        removed = self.run_cli('skill', 'uninstall', '--user', piped=True, environment=environment)
        self.assertEqual(removed.stdout.decode(), ''.join([
            'removed ~/.claude/skills/si\n',
            'removed ~/.agents/skills/si\n',
            'removed ~/.claude/skills/si-sdk\n',
            'removed ~/.agents/skills/si-sdk\n',
        ]))
        self.assertEqual(removed.stderr, b'')
        for path in files:
            self.assertFalse(path.parent.exists())

        foreign_file = home / '.claude/skills/si/SKILL.md'
        foreign_file.parent.mkdir(parents=True)
        foreign = '---\nname: other\ndescription: "Another skill."\n---\n'
        foreign_file.write_text(foreign)
        skipped = self.run_cli('skill', 'uninstall', '--user', piped=True, environment=environment)
        self.assertEqual(skipped.stdout.decode(), 'skipped ~/.claude/skills/si: not a slashinfra skill\n')
        self.assertEqual(skipped.stderr, b'')
        self.assertEqual(foreign_file.read_text(), foreign)

    def test_skill_install_and_uninstall_json(self):
        home = pathlib.Path(self.home.name)
        environment = {'HOME': str(home)}
        installed = self.run_cli('--json', 'skill', 'install', '--user', '--skill', 'si', piped=True, environment=environment)
        claude = home / '.claude/skills/si'
        agents = home / '.agents/skills/si'
        self.assertEqual(json.loads(installed.stdout), {
            'installed': [
                {'skill': 'si', 'version': VERSION, 'path': str(claude)},
                {'skill': 'si', 'version': VERSION, 'path': str(agents)},
            ],
        })
        removed = self.run_cli('--json', 'skill', 'uninstall', '--user', '--skill', 'si', piped=True, environment=environment)
        self.assertEqual(json.loads(removed.stdout), {'removed': [str(claude), str(agents)], 'skipped': []})

    def test_skill_project_scope(self):
        home = pathlib.Path(self.home.name)
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory) / 'repo'
            nested = root / 'nested'
            nested.mkdir(parents=True)
            subprocess.run(['git', 'init', '-q', str(root)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            git_root = pathlib.Path(subprocess.check_output(
                ['git', 'rev-parse', '--show-toplevel'], cwd=nested, text=True).strip())
            environment = {'HOME': str(home)}
            installed = self.run_cli('--json', 'skill', 'install', '--project', '--skill', 'si', piped=True,
                                     cwd=str(nested), environment=environment)
            claude = git_root / '.claude/skills/si'
            agents = git_root / '.agents/skills/si'
            self.assertEqual(json.loads(installed.stdout), {
                'installed': [
                    {'skill': 'si', 'version': VERSION, 'path': str(claude)},
                    {'skill': 'si', 'version': VERSION, 'path': str(agents)},
                ],
            })
            self.assertEqual((claude / 'SKILL.md').read_text(), self.expected_installed('si'))
            self.assertEqual((agents / 'SKILL.md').read_text(), self.expected_installed('si'))
            self.assertFalse((nested / '.claude').exists())
            removed = self.run_cli('skill', 'uninstall', '--project', '--skill', 'si', piped=True,
                                   cwd=str(nested), environment=environment)
            self.assertEqual(removed.stdout.decode(), f'removed {claude}\nremoved {agents}\n')
            self.assertFalse(claude.exists())
            self.assertFalse(agents.exists())

    def test_skill_project_scope_outside_repository(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_cli('skill', 'install', '--project', '--skill', 'si', code=2, piped=True,
                                  cwd=directory, environment={'HOME': self.home.name})
            self.assertIn(b'error: not in a git repository; use --user (invalid_arguments)\n', result.stderr)

    def test_skill_install_writes_through_symlink_and_leaves_skills_lock(self):
        home = pathlib.Path(self.home.name)
        target = home / 'npx-store/si'
        target.mkdir(parents=True)
        link = home / '.claude/skills/si'
        link.parent.mkdir(parents=True)
        link.symlink_to(target, target_is_directory=True)
        work = home / 'project'
        work.mkdir()
        lock = work / 'skills-lock.json'
        original = b'{"version":1,"skills":{"other":{"source":"example"}}}\n'
        lock.write_bytes(original)
        installed = self.run_cli('skill', 'install', '--user', '--skill', 'si', piped=True,
                                 cwd=str(work), environment={'HOME': str(home)})
        self.assertEqual(installed.stderr, b'')
        self.assertTrue(link.is_symlink())
        self.assertEqual((target / 'SKILL.md').read_text(), self.expected_installed('si'))
        self.assertEqual((home / '.agents/skills/si/SKILL.md').read_text(), self.expected_installed('si'))
        self.assertEqual(lock.read_bytes(), original)

    def test_skill_install_without_scope_is_a_usage_error(self):
        environment = {'HOME': self.home.name}
        for arguments in [
            ['skill', 'install'],
            ['skill', 'install', '--yes'],
            ['skill', 'uninstall'],
            ['skill', 'uninstall', '--yes'],
        ]:
            with self.subTest(arguments=arguments):
                refused = self.run_cli(*arguments, piped=True, code=2, environment=environment)
                self.assertIn(b'error: give --user or --project (invalid_arguments)\n', refused.stderr)
        refused = self.run_cli('--json', 'skill', 'install', piped=True, code=2, environment=environment)
        body = json.loads(refused.stderr)
        self.assertEqual((body['error'], body['code']), ('give --user or --project', 'invalid_arguments'))
