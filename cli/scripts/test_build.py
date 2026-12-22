import gzip
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
BUILD = pathlib.Path(__file__).with_name('build.py')
TARGETS = ['darwin-arm64', 'darwin-x64', 'linux-arm64', 'linux-x64']


def rustc():
    # scripts/build.py refuses any toolchain but the one that rust-toolchain.toml pins.
    channel = re.search(r'channel = "([^"]+)"', (ROOT / 'rust-toolchain.toml').read_text()).group(1)
    return ['rustup', 'run', channel, 'rustc']


def git(repository, *arguments, **environment):
    return subprocess.check_output(['git', *arguments], cwd=repository, text=True,
                                   env={**os.environ, **environment}).strip()


def test_assembled_metadata_uses_the_source_time_checksums_the_exact_bytes_and_extracts_this_version(tmp_path):
    repository = tmp_path / 'repository'
    (repository / 'cli/scripts').mkdir(parents=True)
    git(repository, 'init', '--initial-branch=main')
    git(repository, 'config', 'user.name', 'Developer')
    git(repository, 'config', 'user.email', 'dev@example.com')
    shutil.copy2(BUILD, repository / 'cli/scripts/build.py')
    (repository / 'cli/Cargo.toml').write_text('[package]\nname = "slashinfra-cli"\nversion = "0.1.1"\n')
    (repository / 'cli/CHANGELOG.md').write_text('# CLI changelog\n\n## 0.1.1\n\n- the new command\n\n## 0.1.0\n\n- the first command\n')
    git(repository, 'add', '.')
    dates = {'GIT_AUTHOR_DATE': '2000-01-01T00:00:00Z', 'GIT_COMMITTER_DATE': '2000-01-01T00:00:00Z'}
    git(repository, 'commit', '--allow-empty', '-m', 'checkpoint', **dates)
    source = git(repository, 'rev-parse', 'HEAD')
    git(repository, 'commit', '--allow-empty', '-m', 'checkpoint',
        GIT_AUTHOR_DATE='2001-02-03T04:05:06Z', GIT_COMMITTER_DATE='2001-02-03T04:05:06Z')
    for target in TARGETS:
        (repository / 'cli/out').mkdir(exist_ok=True)
        (repository / 'cli/out' / f'si-{target}').write_bytes(f'binary bytes {target}'.encode())
    sysroot = subprocess.check_output([*rustc(), '--print', 'sysroot'], text=True).strip()
    subprocess.check_call([sys.executable, 'cli/scripts/build.py', '--assemble', '--source', source],
                          cwd=repository,
                          env={**os.environ, 'PATH': str(pathlib.Path(sysroot) / 'bin') + os.pathsep + os.environ['PATH']})
    output = repository / 'cli/out'
    manifest = json.loads((output / 'manifest.json').read_text())
    assert manifest['version'] == '0.1.1'
    assert manifest['source_commit'] == source
    assert manifest['release_time'] == '2000-01-01T00:00:00.000Z'
    checksums = (output / 'checksums.txt').read_text()
    for target in TARGETS:
        data = (output / f'si-{target}').read_bytes()
        sha256 = hashlib.sha256(data).hexdigest()
        assert manifest['targets'][target]['size'] == len(data)
        assert manifest['targets'][target]['sha256'] == sha256
        assert manifest['targets'][target]['path'] == f'cli/v0.1.1/si-{target}'
        assert manifest['targets'][target]['minimum']['libc'] == ('musl' if target.startswith('linux') else None)
        assert f'{sha256}  si-{target}\n' in checksums
        compressed = (output / f'si-{target}.gz').read_bytes()
        assert gzip.decompress(compressed) == data
        assert f'{hashlib.sha256(compressed).hexdigest()}  si-{target}.gz\n' in checksums
    assert (output / 'changelog.md').read_text() == '## 0.1.1\n\n- the new command\n'
