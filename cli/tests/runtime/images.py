import hashlib
import io
import json
import pathlib
import re
import signal
import subprocess
import tarfile
import time
import urllib.parse

from .fixture import BINARY, ID, error_body, spawn


def tar_bytes(entries):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w') as archive:
        for name, content in entries:
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


def docker_save_archive(os_name='linux', arch='amd64'):
    config = json.dumps({'architecture': arch, 'os': os_name}).encode()
    manifest = json.dumps([{'Config': 'config.json', 'RepoTags': ['si-build:0123456789ab'], 'Layers': []}]).encode()
    return tar_bytes([('config.json', config), ('manifest.json', manifest)])


def oci_layout_archive(os_name='linux', arch='amd64'):
    config = json.dumps({'architecture': arch, 'os': os_name}).encode()
    config_digest = hashlib.sha256(config).hexdigest()
    manifest = json.dumps({
        'schemaVersion': 2,
        'config': {'mediaType': 'application/vnd.oci.image.config.v1+json', 'digest': 'sha256:' + config_digest, 'size': len(config)},
        'layers': [],
    }).encode()
    manifest_digest = hashlib.sha256(manifest).hexdigest()
    index = json.dumps({
        'schemaVersion': 2,
        'manifests': [{'mediaType': 'application/vnd.oci.image.manifest.v1+json', 'digest': 'sha256:' + manifest_digest, 'size': len(manifest)}],
    }).encode()
    return tar_bytes([
        ('oci-layout', b'{"imageLayoutVersion":"1.0.0"}'),
        ('index.json', index),
        ('blobs/sha256/' + config_digest, config),
        ('blobs/sha256/' + manifest_digest, manifest),
    ])


def install_fake_engine(directory, name, running):
    probe = '0' if running else '1'
    script = f'''#!/bin/sh
printf '%s\\n' "$0 $*" >> "$FAKE_ENGINE_LOG"
case "$1" in
  version)
    if [ "$2" = "--format" ] && [ "$3" = "{{{{.Server.APIVersion}}}}" ]; then
      printf '%s\\n' "${{FAKE_DOCKER_API:-1.48}}"
      exit 0
    fi
    exit {probe};;
  info)
    exit {probe};;
  system)
    exit {probe};;
  build)
    [ -n "$FAKE_BUILD_OUTPUT" ] && printf '%s\\n' "$FAKE_BUILD_OUTPUT" >&2
    [ -n "$FAKE_BUILD_STDOUT" ] && printf '%s\\n' "$FAKE_BUILD_STDOUT"
    exit "${{FAKE_BUILD_EXIT:-0}}";;
  image)
    case "$2" in
      inspect)
        if [ "${{FAKE_INSPECT_EXIT:-1}}" = 0 ] && [ -n "$FAKE_INSPECT_JSON" ]; then
          printf '%s' "$FAKE_INSPECT_JSON"
        fi
        exit "${{FAKE_INSPECT_EXIT:-1}}";;
      save)
        out=""
        shift 2
        while [ "$#" -gt 0 ]; do
          if [ "$1" = "--output" ]; then out="$2"; shift 2; else shift; fi
        done
        if [ "${{FAKE_EXPORT_EXIT:-0}}" = 0 ]; then /bin/cp "$FAKE_ARCHIVE" "$out"; fi
        exit "${{FAKE_EXPORT_EXIT:-0}}";;
      delete)
        exit 0;;
    esac
    exit 1;;
  save)
    if [ "${{FAKE_EXPORT_EXIT:-0}}" = 0 ]; then /bin/cat "$FAKE_ARCHIVE"; fi
    exit "${{FAKE_EXPORT_EXIT:-0}}";;
  push)
    if [ "${{FAKE_EXPORT_EXIT:-0}}" = 0 ]; then /bin/cp "$FAKE_ARCHIVE" "${{3#oci-archive:}}"; fi
    exit "${{FAKE_EXPORT_EXIT:-0}}";;
  rmi)
    exit 0;;
  *)
    exit 1;;
esac
'''
    path = directory / name
    path.write_text(script)
    path.chmod(0o755)


def snapshot_record(**overrides):
    record = {
        'id': 'snap1', 'name': 'postgres-17-a1b2', 'state': 'creating', 'kind': 'image',
        'error': None, 'error_detail': None, 'source': None, 'created_ms': 0, 'expires_ms': None,
        'logical_bytes': 0, 'stored_bytes': 0, 'used_by': [], 'phase': 'importing',
        'progress': {'done_bytes': 0, 'total_bytes': 1},
        'image': {'ref': 'docker.io/library/postgres:17', 'digest': 'sha256:4f2a1c9e0b7d',
                  'platform': 'linux/amd64', 'user': 'postgres', 'workdir': '/',
                  'cmd': ['postgres'], 'ports': [5432]},
        'reused': False,
    }
    record.update(overrides)
    return record


def svm_created(name='db'):
    return {'id': ID, 'name': name, 'url': 'https://' + ID + '.slashinfra.dev/bin/bash'}


class ImagesMixin:
    def setUp(self):
        super().setUp()
        # The mixin shares one class with every runtime test: only its own tests run without the computer's engines (and tools).
        if self._testMethodName not in ImagesMixin.__dict__:
            return
        directory = pathlib.Path(self.home.name)/'empty-bin'
        directory.mkdir()
        self.environment['PATH'] = str(directory)

    def install_engines(self, **specs):
        directory = pathlib.Path(self.home.name)/'bin'
        directory.mkdir(exist_ok=True)
        for child in directory.iterdir():
            child.unlink()
        for name, running in specs.items():
            install_fake_engine(directory, name, running)
        self.environment['PATH'] = str(directory)
        log = pathlib.Path(self.home.name)/'engine.log'
        log.write_text('')
        self.environment['FAKE_ENGINE_LOG'] = str(log)
        return log

    def image_pipeline_route(self, puts, polls, snapshot_name='image-20261221-101500'):
        self.server.authorizations.add(None)
        self.addCleanup(self.server.authorizations.discard, None)
        origin = 'http://127.0.0.1:' + str(self.server.server_port)

        def route(method, path, body):
            parsed = urllib.parse.urlsplit(path)
            if method == 'POST' and parsed.path == '/uploads':
                return 201, {}, {'id': 'upl_4k2m9x0zq', 'url': origin + '/upload', 'method': 'PUT',
                                 'headers': {}, 'region': 'eu', 'expires_ms': 1}
            if method == 'PUT' and parsed.path == '/upload':
                puts.append(body)
                return 200, {}, {}
            if method == 'POST' and parsed.path == '/snapshots':
                return 202, {}, snapshot_record(name=snapshot_name, phase='queued', progress=None)
            if method == 'GET' and parsed.path == '/snapshots/snap1':
                polls.append(parsed.path)
                if len(polls) == 1:
                    return 200, {}, snapshot_record(name=snapshot_name,
                                                    progress={'done_bytes': 88_000_000, 'total_bytes': 1_200_000_000})
                return 200, {}, snapshot_record(name=snapshot_name, state='ready', phase=None, progress=None)
            if method == 'POST' and parsed.path == '/svms':
                return 201, {}, svm_created('app')
            return 404, {}, error_body('not_found')
        self.server.route = route

    def test_create_from_dockerfile_builds_exports_and_uploads(self):
        log = self.install_engines(docker=True)
        archive = pathlib.Path(self.home.name)/'image.tar'
        archive.write_bytes(docker_save_archive())
        self.environment['FAKE_ARCHIVE'] = str(archive)
        self.environment['FAKE_BUILD_OUTPUT'] = '#5 [1/2] RUN pip install'
        self.environment['FAKE_BUILD_STDOUT'] = 'engine stdout line'
        context = pathlib.Path(self.home.name)/'project'
        context.mkdir()
        (context/'Dockerfile').write_text('FROM scratch\n')
        puts = []
        polls = []
        self.image_pipeline_route(puts, polls)
        result = self.run_cli('svm', 'create', '--name', 'app', '--dockerfile', str(context),
                              '--target', 'final', '--build-arg', 'A=1', '--build-arg', 'B=2')
        self.assertEqual(result.stdout, b'app\n')
        stderr = result.stderr.decode()
        self.assertIn('building with docker for linux/amd64', stderr)
        self.assertIn('#5 [1/2] RUN pip install', stderr)
        self.assertIn('engine stdout line', stderr)
        self.assertIn('saving image  ', stderr)
        self.assertIn('uploading  ', stderr)
        self.assertIn('importing  ', stderr)
        self.assertEqual(puts, [archive.read_bytes()])
        entries = log.read_text().splitlines()
        tag = next(match.group(0) for line in entries for match in [re.search(r'si-build:[0-9a-f]{12}', line)] if match)
        build_line = next(line for line in entries if ' build ' in line)
        self.assertIn('--platform linux/amd64 -t ' + tag + ' -f ' + str(context/'Dockerfile')
                      + ' --target final --build-arg A=1 --build-arg B=2 ' + str(context), build_line)
        self.assertTrue(any(line.endswith(' rmi ' + tag) for line in entries))
        self.assertTrue(any(' save --platform linux/amd64 ' + tag in line for line in entries))
        posts = [json.loads(body) for method, path, _, body in self.server.requests
                 if method == 'POST' and urllib.parse.urlsplit(path).path == '/snapshots']
        self.assertEqual(posts, [{'source': {'kind': 'archive', 'upload': 'upl_4k2m9x0zq'}}])

    def test_snapshot_create_from_dockerfile_file_uses_its_directory_as_context(self):
        log = self.install_engines(docker=True)
        archive = pathlib.Path(self.home.name)/'image.tar'
        archive.write_bytes(docker_save_archive())
        self.environment['FAKE_ARCHIVE'] = str(archive)
        project = pathlib.Path(self.home.name)/'project'
        project.mkdir()
        (project/'Dockerfile').write_text('FROM scratch\n')
        puts = []
        polls = []
        self.image_pipeline_route(puts, polls, snapshot_name='web-20261221-101500')
        result = self.run_cli('svm', 'snapshot', 'create', '--dockerfile', str(project/'Dockerfile'), '--wait')
        self.assertEqual(result.stdout, b'web-20261221-101500\n')
        stderr = result.stderr.decode()
        self.assertIn('building with docker for linux/amd64', stderr)
        self.assertIn('saving image  ', stderr)
        self.assertIn('uploading  ', stderr)
        self.assertIn('importing  ', stderr)
        self.assertIn('snapshot web-20261221-101500 ready in', stderr)
        self.assertEqual(puts, [archive.read_bytes()])
        build_line = next(line for line in log.read_text().splitlines() if ' build ' in line)
        self.assertIn(' -f ' + str(project/'Dockerfile') + ' ' + str(project), build_line)

    def test_dockerfile_works_with_each_engine(self):
        context = pathlib.Path(self.home.name)/'context'
        context.mkdir()
        (context/'Dockerfile').write_text('FROM scratch\n')
        cases = [
            ('podman', ' save --format oci-archive ', ' rmi '),
            ('nerdctl', ' save ', ' rmi '),
            ('container', ' image save --output ', ' image delete '),
            ('buildah', ' push ', ' rmi '),
        ]
        for engine, export_marker, remove_marker in cases:
            with self.subTest(engine=engine):
                log = self.install_engines(**{engine: True})
                archive = pathlib.Path(self.home.name)/'image.tar'
                archive.write_bytes(oci_layout_archive())
                self.environment['FAKE_ARCHIVE'] = str(archive)
                puts = []
                polls = []
                self.server.requests.clear()
                self.image_pipeline_route(puts, polls)
                result = self.run_cli('svm', 'create', '--name', 'app', '--dockerfile', str(context))
                self.assertEqual(result.stdout, b'app\n')
                self.assertIn('building with ' + engine + ' for linux/amd64', result.stderr.decode())
                self.assertEqual(puts, [archive.read_bytes()])
                entries = log.read_text().splitlines()
                tag = next(match.group(0) for line in entries
                           for match in [re.search(r'si-build:[0-9a-f]{12}', line)] if match)
                self.assertTrue(any(' build --platform linux/amd64 -t ' + tag + ' -f '
                                    + str(context/'Dockerfile') + ' ' + str(context) in line for line in entries))
                self.assertTrue(any(export_marker in line and tag in line for line in entries))
                if engine == 'buildah':
                    self.assertTrue(any(' push ' + tag + ' oci-archive:' in line for line in entries))
                elif engine == 'container':
                    self.assertTrue(any(' image save --output ' in line and ' ' + tag in line for line in entries))
                self.assertTrue(any(remove_marker + tag in line for line in entries))

    def test_dockerfile_engine_messages(self):
        context = pathlib.Path(self.home.name)/'context'
        context.mkdir()
        (context/'Dockerfile').write_text('FROM scratch\n')
        with self.subTest(case='none'):
            self.install_engines()
            refused = self.run_cli('svm', 'create', '--dockerfile', str(context), code=2)
            self.assertIn(b'error: Building a Dockerfile needs a container engine on this computer (no_container_engine)\n'
                          b'  fix: Install Docker, Podman or OrbStack; or build and push the image elsewhere and use --image.\n',
                          refused.stderr)
        with self.subTest(case='one stopped'):
            self.install_engines(docker=False)
            refused = self.run_cli('svm', 'create', '--dockerfile', str(context), code=2)
            self.assertIn(b'error: docker is installed but not running (container_engine_stopped)\n'
                          b'  fix: Start Docker Desktop, OrbStack or Rancher Desktop, or run colima start.\n',
                          refused.stderr)
        with self.subTest(case='two stopped'):
            self.install_engines(docker=False, podman=False)
            refused = self.run_cli('svm', 'create', '--dockerfile', str(context), code=2)
            self.assertIn(b'error: docker is installed but not running (container_engine_stopped)\n'
                          b'  fix: Start Docker Desktop, OrbStack or Rancher Desktop, or run colima start.\n'
                          b'  podman machine start\n', refused.stderr)
        with self.subTest(case='two with one stopped'):
            log = self.install_engines(docker=True, podman=False)
            self.environment['FAKE_BUILD_EXIT'] = '1'
            self.environment['FAKE_BUILD_OUTPUT'] = 'step failed'
            refused = self.run_cli('svm', 'create', '--dockerfile', str(context), code=2)
            stderr = refused.stderr.decode()
            self.assertIn('warning: podman is installed but not running; using docker.\n', stderr)
            self.assertIn('step failed\n', stderr)
            self.assertIn('error: The docker build failed with exit code 1 (build_failed)\n'
                          '  fix: Fix the Dockerfile; the build output is above.\n', stderr)
            self.assertFalse(any(' podman build' in line for line in log.read_text().splitlines()))
            self.environment.pop('FAKE_BUILD_EXIT')
            self.environment.pop('FAKE_BUILD_OUTPUT')
        with self.subTest(case='explicit stopped'):
            log = self.install_engines(docker=False, podman=True)
            refused = self.run_cli('svm', 'create', '--engine', 'docker', '--dockerfile', str(context), code=2)
            self.assertIn(b'error: docker is installed but not running (container_engine_stopped)\n'
                          b'  fix: Start Docker Desktop, OrbStack or Rancher Desktop, or run colima start.\n',
                          refused.stderr)
            self.assertFalse(any(' build ' in line for line in log.read_text().splitlines()))

    def test_image_with_no_running_engine_uses_registry(self):
        self.install_engines(podman=False)

        def route(method, path, body):
            parsed = urllib.parse.urlsplit(path)
            if method == 'POST' and parsed.path == '/snapshots':
                return 200, {}, snapshot_record(state='ready', phase=None, progress=None, reused=True)
            if method == 'POST' and parsed.path == '/svms':
                return 201, {}, svm_created('db')
            return 404, {}, error_body('not_found')
        self.server.route = route
        result = self.run_cli('svm', 'create', '--name', 'db', '--image', 'postgres:17')
        self.assertEqual(result.stdout, b'db\n')
        stderr = result.stderr.decode()
        self.assertNotIn('warning:', stderr)
        self.assertIn('postgres:17 → sha256:4f2a1c9e0b7d  reused snapshot postgres-17-a1b2', stderr)
        posts = [json.loads(body) for method, path, _, body in self.server.requests
                 if method == 'POST' and urllib.parse.urlsplit(path).path == '/snapshots']
        self.assertEqual(posts, [{'source': {'kind': 'registry', 'ref': 'postgres:17'}}])

    def test_image_absent_locally_uses_registry_with_running_engine(self):
        log = self.install_engines(docker=True)
        sources = []

        def route(method, path, body):
            parsed = urllib.parse.urlsplit(path)
            if method == 'POST' and parsed.path == '/snapshots':
                sources.append(json.loads(body)['source'])
                return 200, {}, snapshot_record(state='ready', phase=None, progress=None, reused=True)
            if method == 'POST' and parsed.path == '/svms':
                return 201, {}, svm_created('db')
            return 404, {}, error_body('not_found')
        self.server.route = route
        result = self.run_cli('svm', 'create', '--name', 'db', '--image', 'redis:7')
        self.assertEqual(result.stdout, b'db\n')
        stderr = result.stderr.decode()
        self.assertNotIn('local image', stderr)
        self.assertIn('redis:7 → sha256:4f2a1c9e0b7d  reused snapshot postgres-17-a1b2', stderr)
        self.assertEqual(sources, [{'kind': 'registry', 'ref': 'redis:7'}])
        entries = log.read_text().splitlines()
        self.assertTrue(any(' image inspect redis:7' in line for line in entries))
        self.assertFalse(any(' save ' in line for line in entries))

    def test_create_from_local_only_image_exports_and_uploads(self):
        log = self.install_engines(docker=True)
        archive = pathlib.Path(self.home.name)/'image.tar'
        archive.write_bytes(docker_save_archive())
        self.environment['FAKE_ARCHIVE'] = str(archive)
        self.environment['FAKE_INSPECT_EXIT'] = '0'
        self.environment['FAKE_INSPECT_JSON'] = json.dumps([{'RepoTags': ['myapp:dev'], 'RepoDigests': []}])
        puts = []
        polls = []
        self.image_pipeline_route(puts, polls)
        result = self.run_cli('svm', 'create', '--name', 'app', '--image', 'myapp:dev')
        self.assertEqual(result.stdout, b'app\n')
        stderr = result.stderr.decode()
        self.assertIn('myapp:dev → local image (docker)', stderr)
        self.assertIn('saving image  ', stderr)
        self.assertIn('uploading  ', stderr)
        self.assertIn('importing  ', stderr)
        self.assertEqual(puts, [archive.read_bytes()])
        entries = log.read_text().splitlines()
        self.assertTrue(any(' image inspect myapp:dev' in line for line in entries))
        self.assertTrue(any(' save --platform linux/amd64 myapp:dev' in line for line in entries))
        self.assertFalse(any(' build ' in line for line in entries))
        self.assertFalse(any(' rmi ' in line for line in entries))
        sources = [json.loads(body)['source'] for method, path, _, body in self.server.requests
                   if method == 'POST' and urllib.parse.urlsplit(path).path == '/snapshots']
        self.assertEqual([source['kind'] for source in sources], ['archive'])
        self.environment['FAKE_DOCKER_API'] = '1.47'
        log.write_text('')
        result = self.run_cli('svm', 'create', '--name', 'app', '--image', 'myapp:dev')
        self.assertEqual(result.stdout, b'app\n')
        entries = log.read_text().splitlines()
        self.assertTrue(any(' save myapp:dev' in line for line in entries))
        self.assertFalse(any(' save --platform' in line for line in entries))

    def test_create_from_local_image_with_registry_digest_uses_registry(self):
        log = self.install_engines(docker=True)
        digest = 'ghcr.io/acme/myapp@sha256:' + '4f2a1c9e0b7d' + '0' * 52
        self.environment['FAKE_INSPECT_EXIT'] = '0'
        self.environment['FAKE_INSPECT_JSON'] = json.dumps([{'RepoTags': ['myapp:1.2'], 'RepoDigests': [digest]}])
        sources = []

        def route(method, path, body):
            parsed = urllib.parse.urlsplit(path)
            if method == 'POST' and parsed.path == '/snapshots':
                sources.append(json.loads(body)['source'])
                return 200, {}, snapshot_record(state='ready', phase=None, progress=None, reused=True)
            if method == 'POST' and parsed.path == '/svms':
                return 201, {}, svm_created('app')
            return 404, {}, error_body('not_found')
        self.server.route = route
        result = self.run_cli('svm', 'create', '--name', 'app', '--image', 'myapp:1.2')
        self.assertEqual(result.stdout, b'app\n')
        stderr = result.stderr.decode()
        self.assertIn('myapp:1.2 → local image, same as ' + digest, stderr)
        self.assertEqual(sources, [{'kind': 'registry', 'ref': digest}])
        entries = log.read_text().splitlines()
        self.assertTrue(any(' image inspect myapp:1.2' in line for line in entries))
        self.assertFalse(any(' save ' in line for line in entries))
        self.assertFalse(any(' build ' in line for line in entries))

    def test_local_image_registry_refusal_falls_back_to_export(self):
        log = self.install_engines(docker=True)
        archive = pathlib.Path(self.home.name)/'image.tar'
        archive.write_bytes(oci_layout_archive())
        self.environment['FAKE_ARCHIVE'] = str(archive)
        digest = 'ghcr.io/acme/myapp@sha256:' + '4f2a1c9e0b7d' + '0' * 52
        self.environment['FAKE_INSPECT_EXIT'] = '0'
        self.environment['FAKE_INSPECT_JSON'] = json.dumps([{'RepoTags': ['myapp:1.2'], 'RepoDigests': [digest]}])
        puts = []
        polls = []
        sources = []
        self.server.authorizations.add(None)
        self.addCleanup(self.server.authorizations.discard, None)
        origin = 'http://127.0.0.1:' + str(self.server.server_port)

        def route(method, path, body):
            parsed = urllib.parse.urlsplit(path)
            if method == 'POST' and parsed.path == '/uploads':
                return 201, {}, {'id': 'upl_4k2m9x0zq', 'url': origin + '/upload', 'method': 'PUT',
                                 'headers': {}, 'region': 'eu', 'expires_ms': 1}
            if method == 'PUT' and parsed.path == '/upload':
                puts.append(body)
                return 200, {}, {}
            if method == 'POST' and parsed.path == '/snapshots':
                source = json.loads(body)['source']
                sources.append(source)
                if source['kind'] == 'registry':
                    return 404, {}, error_body('image_not_found')
                return 202, {}, snapshot_record(name='image-20261221-101500', phase='queued', progress=None)
            if method == 'GET' and parsed.path == '/snapshots/snap1':
                polls.append(parsed.path)
                return 200, {}, snapshot_record(name='image-20261221-101500', state='ready', phase=None, progress=None)
            if method == 'POST' and parsed.path == '/svms':
                return 201, {}, svm_created('app')
            return 404, {}, error_body('not_found')
        self.server.route = route
        result = self.run_cli('svm', 'create', '--name', 'app', '--image', 'myapp:1.2')
        self.assertEqual(result.stdout, b'app\n')
        stderr = result.stderr.decode()
        self.assertNotIn('error:', stderr)
        self.assertIn('myapp:1.2 → local image, same as ' + digest, stderr)
        self.assertIn('myapp:1.2 → local image (docker)', stderr)
        self.assertEqual(sources, [{'kind': 'registry', 'ref': digest},
                                   {'kind': 'archive', 'upload': 'upl_4k2m9x0zq'}])
        self.assertEqual(puts, [archive.read_bytes()])
        self.assertTrue(any(' save --platform linux/amd64 myapp:1.2' in line for line in log.read_text().splitlines()))

    def test_local_image_registry_async_refusal_falls_back_to_export(self):
        log = self.install_engines(docker=True)
        archive = pathlib.Path(self.home.name)/'image.tar'
        archive.write_bytes(docker_save_archive())
        self.environment['FAKE_ARCHIVE'] = str(archive)
        digest = 'ghcr.io/acme/myapp@sha256:' + '4f2a1c9e0b7d' + '0' * 52
        self.environment['FAKE_INSPECT_EXIT'] = '0'
        self.environment['FAKE_INSPECT_JSON'] = json.dumps([{'RepoTags': ['myapp:1.2'], 'RepoDigests': [digest]}])
        self.server.authorizations.add(None)
        self.addCleanup(self.server.authorizations.discard, None)
        origin = 'http://127.0.0.1:' + str(self.server.server_port)
        puts = []
        sources = []
        snapshots = 0
        gets = 0

        def route(method, path, body):
            nonlocal snapshots, gets
            parsed = urllib.parse.urlsplit(path)
            if method == 'POST' and parsed.path == '/uploads':
                return 201, {}, {'id': 'upl_4k2m9x0zq', 'url': origin + '/upload', 'method': 'PUT',
                                 'headers': {}, 'region': 'eu', 'expires_ms': 1}
            if method == 'PUT' and parsed.path == '/upload':
                puts.append(body)
                return 200, {}, {}
            if method == 'POST' and parsed.path == '/snapshots':
                snapshots += 1
                sources.append(json.loads(body)['source'])
                if snapshots == 1:
                    return 202, {}, snapshot_record(name='registry-snap', phase='queued', progress=None)
                return 202, {}, snapshot_record(name='image-20261221-101500', phase='queued', progress=None)
            if method == 'GET' and parsed.path == '/snapshots/snap1':
                gets += 1
                if gets == 1:
                    return 200, {}, snapshot_record(name='registry-snap', state='failed', phase=None,
                                                    progress=None, error='image_not_found')
                return 200, {}, snapshot_record(name='image-20261221-101500', state='ready', phase=None, progress=None)
            if method == 'POST' and parsed.path == '/svms':
                return 201, {}, svm_created('app')
            return 404, {}, error_body('not_found')
        self.server.route = route
        result = self.run_cli('svm', 'create', '--name', 'app', '--image', 'myapp:1.2')
        self.assertEqual(result.stdout, b'app\n')
        stderr = result.stderr.decode()
        self.assertNotIn('error:', stderr)
        self.assertIn('myapp:1.2 → local image, same as ' + digest, stderr)
        self.assertIn('myapp:1.2 → local image (docker)', stderr)
        self.assertEqual(sources, [{'kind': 'registry', 'ref': digest},
                                   {'kind': 'archive', 'upload': 'upl_4k2m9x0zq'}])
        self.assertEqual(puts, [archive.read_bytes()])
        self.assertTrue(any(' save --platform linux/amd64 myapp:1.2' in line for line in log.read_text().splitlines()))

    def test_exported_image_platform_check_refuses_arm64(self):
        context = pathlib.Path(self.home.name)/'context'
        context.mkdir()
        (context/'Dockerfile').write_text('FROM scratch\n')
        for builder in [docker_save_archive, oci_layout_archive]:
            with self.subTest(archive=builder.__name__):
                self.install_engines(docker=True)
                archive = pathlib.Path(self.home.name)/'image.tar'
                archive.write_bytes(builder('linux', 'arm64'))
                self.environment['FAKE_ARCHIVE'] = str(archive)
                self.server.requests.clear()
                refused = self.run_cli('svm', 'create', '--name', 'app', '--dockerfile', str(context), code=2)
                self.assertIn(b'error: This image has no linux/amd64 variant. (image_platform)\n'
                              b'  fix: Build it with --platform linux/amd64: si does this for --dockerfile; for your own builds add the flag.\n',
                              refused.stderr)
                self.assertEqual(self.server.requests, [])

    def test_create_from_registry_image(self):
        polls = []

        def route(method, path, body):
            parsed = urllib.parse.urlsplit(path)
            if method == 'POST' and parsed.path == '/snapshots':
                return 202, {}, snapshot_record(phase='queued', progress=None)
            if method == 'GET' and parsed.path == '/snapshots/snap1':
                polls.append(parsed.path)
                if len(polls) == 1:
                    return 200, {}, snapshot_record(progress={'done_bytes': 112_000_000, 'total_bytes': 167_000_000})
                return 200, {}, snapshot_record(state='ready', phase=None, progress=None)
            if method == 'POST' and parsed.path == '/svms':
                return 201, {}, svm_created()
            return 404, {}, error_body('not_found')

        self.server.route = route
        result = self.run_cli('svm', 'create', '--name', 'db', '--image', 'postgres:17')
        stderr = result.stderr.decode()
        self.assertEqual(result.stdout, b'db\n')
        self.assertIn('postgres:17 → sha256:4f2a1c9e0b7d  linux/amd64', stderr)
        self.assertIn('importing  112 MB / 167 MB', stderr)
        self.assertIn('snapshot postgres-17-a1b2 ready in', stderr)
        posts = [(path, json.loads(body)) for method, path, _, body in self.server.requests if method == 'POST']
        self.assertEqual(posts[0], ('/snapshots', {'source': {'kind': 'registry', 'ref': 'postgres:17'}}))
        self.assertEqual(posts[1], ('/svms', {'compute_mode': 'shared', 'memory_mib': 2048, 'name': 'db', 'snapshot': 'postgres-17-a1b2'}))
        self.assertEqual(len(polls), 2)

    def test_missing_registry_image_prints_the_catalog_fix(self):
        fix = 'Check the name and tag, such as `postgres:17`; a private image needs a registry connection.'
        self.server.route = lambda method, path, body: (404, {}, error_body('image_not_found', fix=fix))
        refused = self.run_cli('svm', 'create', '--name', 'db', '--image', 'ghcr.io/acme/private:1', code=4)
        self.assertIn('  fix: ' + fix, refused.stderr.decode())
        self.assertNotIn('si svm ls', refused.stderr.decode())

    def test_create_from_registry_image_reused(self):
        def route(method, path, body):
            parsed = urllib.parse.urlsplit(path)
            if method == 'POST' and parsed.path == '/snapshots':
                return 200, {}, snapshot_record(state='ready', phase=None, progress=None, reused=True)
            if method == 'GET' and parsed.path.startswith('/snapshots/'):
                raise AssertionError('a reused ready snapshot must not poll')
            if method == 'POST' and parsed.path == '/svms':
                return 201, {}, svm_created()
            return 404, {}, error_body('not_found')

        self.server.route = route
        result = self.run_cli('svm', 'create', '--name', 'db', '--image', 'postgres:17')
        self.assertEqual(result.stdout, b'db\n')
        self.assertIn('postgres:17 → sha256:4f2a1c9e0b7d  reused snapshot postgres-17-a1b2', result.stderr.decode())
        self.assertNotIn(b'ready in', result.stderr)

    def test_create_from_archive_spools_and_uploads(self):
        self.server.authorizations.add(None)
        self.addCleanup(self.server.authorizations.discard, None)
        archive = pathlib.Path(self.home.name) / 'image.tar'
        content = b'archive bytes\x00\x01'
        archive.write_bytes(content)
        origin = 'http://127.0.0.1:' + str(self.server.server_port)
        puts = []
        polls = []

        def route(method, path, body):
            parsed = urllib.parse.urlsplit(path)
            if method == 'POST' and parsed.path == '/uploads':
                return 201, {}, {'id': 'upl_4k2m9x0zq', 'url': origin + '/upload', 'method': 'PUT',
                                 'headers': {'content-length': str(len(content))}, 'region': 'eu',
                                 'expires_ms': 1}
            if method == 'PUT' and parsed.path == '/upload':
                puts.append(body)
                return 200, {}, {}
            if method == 'POST' and parsed.path == '/snapshots':
                return 202, {}, snapshot_record(name='image-20261221-101500', phase='queued', progress=None)
            if method == 'GET' and parsed.path == '/snapshots/snap1':
                polls.append(parsed.path)
                return 200, {}, snapshot_record(name='image-20261221-101500', state='ready', phase=None, progress=None)
            if method == 'POST' and parsed.path == '/svms':
                return 201, {}, svm_created('app')
            return 404, {}, error_body('not_found')

        self.server.route = route
        result = self.run_cli('svm', 'create', '--name', 'app', '--archive', str(archive))
        self.assertEqual(result.stdout, b'app\n')
        self.assertIn(b'uploading  ', result.stderr)
        self.assertEqual(puts, [content])
        upload_request = next(request for request in self.server.requests if request[0] == 'POST' and request[1] == '/uploads')
        self.assertEqual(json.loads(upload_request[3])['size_bytes'], len(content))
        self.assertEqual(len(json.loads(upload_request[3])['sha256']), 64)
        put_request = next(request for request in self.server.requests if request[0] == 'PUT')
        headers = {key.lower(): value for key, value in put_request[2].items()}
        self.assertNotIn('authorization', headers)
        snapshot_post = next(request for request in self.server.requests if request[0] == 'POST' and request[1] == '/snapshots')
        self.assertEqual(json.loads(snapshot_post[3]), {'source': {'kind': 'archive', 'upload': 'upl_4k2m9x0zq'}})
        svm_post = next(request for request in self.server.requests if request[0] == 'POST' and request[1] == '/svms')
        self.assertEqual(json.loads(svm_post[3])['snapshot'], 'image-20261221-101500')

    def test_snapshot_create_from_image_wait_and_archive_stdin(self):
        self.server.authorizations.add(None)
        self.addCleanup(self.server.authorizations.discard, None)
        origin = 'http://127.0.0.1:' + str(self.server.server_port)
        polls = []

        def route(method, path, body):
            parsed = urllib.parse.urlsplit(path)
            if method == 'POST' and parsed.path == '/snapshots':
                source = json.loads(body)['source']
                if source['kind'] == 'archive':
                    return 202, {}, snapshot_record(name='image-20261221-101500', phase='queued', progress=None)
                return 202, {}, snapshot_record()
            if method == 'GET' and parsed.path == '/snapshots/snap1':
                polls.append(parsed.path)
                return 200, {}, snapshot_record(state='ready', phase=None, progress=None)
            if method == 'POST' and parsed.path == '/uploads':
                return 201, {}, {'id': 'upl_4k2m9x0zq', 'url': origin + '/upload', 'method': 'PUT',
                                 'headers': {'content-length': '3'}, 'region': 'eu', 'expires_ms': 1}
            if method == 'PUT' and parsed.path == '/upload':
                return 200, {}, {}
            return 404, {}, error_body('not_found')

        self.server.route = route
        result = self.run_cli('svm', 'snapshot', 'create', '--image', 'postgres:17', '--name', 'pg17', '--wait')
        self.assertEqual(result.stdout, b'postgres-17-a1b2\n')
        self.assertIn('snapshot postgres-17-a1b2 ready in', result.stderr.decode())
        posts = [json.loads(request[3]) for request in self.server.requests if request[0] == 'POST' and urllib.parse.urlsplit(request[1]).path == '/snapshots']
        self.assertEqual(posts[0], {'name': 'pg17', 'source': {'kind': 'registry', 'ref': 'postgres:17'}})

        result = self.run_cli('svm', 'snapshot', 'create', '--archive', '-', input=b'tar', piped=True)
        self.assertEqual(result.stdout, b'image-20261221-101500\n')

    def test_snapshot_ls_image_column_and_failed_snapshot(self):
        def route(method, path, body):
            parsed = urllib.parse.urlsplit(path)
            if method == 'GET' and parsed.path == '/snapshots':
                return 200, {}, [
                    snapshot_record(id='snap1', name='pg', state='ready', phase=None, progress=None,
                                    image={'ref': 'docker.io/library/postgres:17', 'digest': 'sha256:4f2a1c9e0b7d', 'platform': 'linux/amd64', 'user': 'postgres', 'workdir': '/', 'cmd': ['postgres'], 'ports': [5432]}),
                    snapshot_record(id='snap2', name='tar', state='ready', phase=None, progress=None,
                                    image={'ref': None, 'digest': 'sha256:aaaa', 'platform': 'linux/amd64', 'user': 'root', 'workdir': '/', 'cmd': [], 'ports': []}),
                    snapshot_record(id='snap3', name='cap', state='ready', phase=None, progress=None, image=None),
                ]
            if method == 'POST' and parsed.path == '/snapshots':
                return 202, {}, snapshot_record()
            if method == 'GET' and parsed.path == '/snapshots/snap1':
                return 200, {}, snapshot_record(state='failed', phase=None, progress=None, error='image_unsupported', error_detail='line one\nline two')
            return 404, {}, error_body('not_found')

        self.server.route = route
        listing = self.run_cli('svm', 'snapshot', 'ls').stdout.decode().splitlines()
        header = [cell.strip() for cell in listing[0].split('  ') if cell.strip()]
        self.assertEqual(header, ['id', 'name', 'state', 'stored', 'created', 'source', 'image', 'used by'])
        self.assertIn('docker.io/library/postgres:17', listing[1])
        self.assertIn('archive', listing[2])

        failed = self.run_cli('svm', 'create', '--name', 'db', '--image', 'postgres:17', code=1)
        stderr = failed.stderr.decode()
        self.assertIn('error: Snapshot postgres-17-a1b2 failed. (image_unsupported)', stderr)
        self.assertIn('fix: Use an image with a shell and libc, such as a `-slim` tag; `error_detail` names the reason.', stderr)
        self.assertIn('docs: https://slashinfra.com/docs/reference/errors.md#image_unsupported', stderr)
        self.assertTrue(stderr.rstrip().endswith('line one\nline two'))
        refused = self.run_cli('--json', 'svm', 'create', '--name', 'db', '--image', 'postgres:17', code=1)
        body = json.loads(refused.stderr)
        self.assertEqual((body['code'], body['fix']), ('image_unsupported', 'Use an image with a shell and libc, such as a `-slim` tag; `error_detail` names the reason.'))

    def test_create_interrupted_wait_stops_without_stopping_snapshot(self):
        polls = []

        def route(method, path, body):
            parsed = urllib.parse.urlsplit(path)
            if method == 'POST' and parsed.path == '/snapshots':
                return 202, {}, snapshot_record(phase='queued', progress=None)
            if method == 'GET' and parsed.path == '/snapshots/snap1':
                polls.append(parsed.path)
                return 200, {}, snapshot_record()
            return 404, {}, error_body('not_found')

        self.server.route = route
        process = spawn([BINARY, 'svm', 'create', '--name', 'db', '--image', 'postgres:17'],
                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        env=self.environment)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not polls:
            time.sleep(.02)
        self.assertTrue(polls)
        process.send_signal(signal.SIGINT)
        stdout, stderr = process.communicate(timeout=5)
        self.assertEqual(process.returncode, 130, stderr.decode())
        self.assertIn(b'stopped waiting; the snapshot keeps going', stderr)
        self.assertIn(b'next: si svm create --name db --snapshot postgres-17-a1b2', stderr)
        self.assertNotIn('DELETE', [request[0] for request in self.server.requests])
        self.assertEqual(stdout, b'')

    def test_connection_add_registry(self):
        requests = []

        def route(method, path, body):
            parsed = urllib.parse.urlsplit(path)
            if method == 'POST' and parsed.path == '/connections':
                body_json = json.loads(body)
                requests.append(body_json)
                return 201, {}, {'id': 'conn_6f1c0f0e8a', 'provider': 'registry', 'account': body_json['host'],
                                 'status': 'active', 'created_ms': 0}
            if method == 'GET' and parsed.path == '/connections':
                return 200, {}, [{'id': 'conn_6f1c0f0e8a', 'provider': 'registry', 'account': 'ghcr.io',
                                  'status': 'active', 'created_ms': 0}]
            return 404, {}, error_body('not_found')

        self.server.route = route
        result = self.run_cli('org', 'connection', 'add', 'registry', '--host', 'ghcr.io', '--username', 'octo',
                              '--token-stdin', input=b'token\n')
        self.assertEqual(result.stdout, b'connected registry ghcr.io (conn_6f1c0f0e8a)\n')
        self.assertEqual(requests[-1], {'provider': 'registry', 'host': 'ghcr.io', 'auth': 'basic',
                                        'username': 'octo', 'token': 'token'})
        self.run_cli('org', 'connection', 'add', 'registry', '--host', '123456789012.dkr.ecr.eu-west-1.amazonaws.com',
                     '--role-arn', 'arn:aws:iam::123456789012:role/slashinfra-pull')
        self.assertEqual(requests[-1]['auth'], 'ecr')
        key = pathlib.Path(self.home.name) / 'sa.json'
        key.write_text('{"client_email":"a@b","private_key":"k"}')
        self.run_cli('org', 'connection', 'add', 'registry', '--host', 'europe-docker.pkg.dev', '--key-file', str(key))
        self.assertEqual((requests[-1]['auth'], json.loads(requests[-1]['key'])['client_email']), ('gcp', 'a@b'))
        self.run_cli('org', 'connection', 'add', 'registry', '--host', 'europe-docker.pkg.dev', '--key-file', '-',
                     input=b'{"client_email":"stdin@b"}')
        self.assertEqual(json.loads(requests[-1]['key'])['client_email'], 'stdin@b')
        self.assertIn(b'registry', self.run_cli('org', 'connection', 'ls').stdout)
        self.run_cli('org', 'connection', 'add', 'github', '--host', 'ghcr.io', code=2)
        self.run_cli('org', 'connection', 'add', 'registry', '--host', 'ghcr.io', code=2)
        self.run_cli('org', 'connection', 'add', 'registry', '--host', 'ghcr.io', '--username', 'octo', '--token-stdin', input=b'', code=2)

    def test_exec_and_job_user_flags(self):
        def route(method, path, body):
            parsed = urllib.parse.urlsplit(path)
            if parsed.path == '/usr/bin/job':
                return 200, {}, b'7\n'
            return 200, {'X-Exit-Code': '0'}, b''
        self.server.route = route
        self.run_cli('svm', 'exec', ID, '--user', 'postgres', '--', 'true')
        exec_path = self.server.requests[-1][1]
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(exec_path).query).get('user'), ['postgres'])
        self.assertEqual(self.run_cli('svm', 'job', 'start', ID, '--user', 'postgres', '--cwd', '/home/user/app',
                                      '--env', 'A=1', '--', 'true').stdout, b'7\n')
        job_path = self.server.requests[-1][1]
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(job_path).query)
        self.assertEqual(query.get('user'), ['postgres'])
        self.assertEqual(query.get('cwd'), ['/home/user/app'])
        self.assertEqual(query.get('env'), ['A=1'])

    def test_create_with_registry_connection_and_source_conflicts(self):
        snapshot_bodies = []

        def route(method, path, body):
            parsed = urllib.parse.urlsplit(path)
            if method == 'GET' and parsed.path == '/connections':
                return 200, {}, [
                    {'id': 'conn_reg', 'provider': 'registry', 'account': 'ghcr.io', 'status': 'active', 'created_ms': 0},
                ]
            if method == 'POST' and parsed.path == '/snapshots':
                snapshot_bodies.append(json.loads(body))
                return 200, {}, snapshot_record(state='ready', phase=None, progress=None, reused=True)
            if method == 'POST' and parsed.path == '/svms':
                return 201, {}, svm_created('app')
            return 404, {}, error_body('not_found')

        self.server.route = route
        self.run_cli('svm', 'create', '--name', 'app', '--image', 'ghcr.io/acme/app:1.2', '--registry', 'ghcr.io')
        self.assertEqual(snapshot_bodies[-1], {
            'source': {'kind': 'registry', 'ref': 'ghcr.io/acme/app:1.2', 'connection': 'conn_reg'},
        })
        self.run_cli('svm', 'snapshot', 'create', '--image', 'postgres:17', '--registry', 'conn_reg', '--json')
        self.assertEqual(snapshot_bodies[-1]['source']['connection'], 'conn_reg')
        for words in [
            ('svm', 'create', '--image', 'x', '--archive', 'y'),
            ('svm', 'create', '--image', 'x', '--dockerfile', 'y'),
            ('svm', 'create', '--image', 'x', '--snapshot', 'snap1'),
            ('svm', 'create', '--image', 'x', '--fork', 'web'),
            ('svm', 'create', '--dockerfile', 'x', '--archive', 'y'),
            ('svm', 'create', '--dockerfile', 'x', '--snapshot', 'snap1'),
            ('svm', 'create', '--dockerfile', 'x', '--fork', 'web'),
            ('svm', 'create', '--registry', 'ghcr.io'),
            ('svm', 'create', '--image', 'x', '--toolsets', 'node'),
            ('svm', 'create', '--dockerfile', 'x', '--toolsets', 'node'),
            ('svm', 'create', '--context', 'ctx'),
            ('svm', 'create', '--target', 'stage'),
            ('svm', 'create', '--build-arg', 'A=1'),
            ('svm', 'create', '--engine', 'docker'),
            ('svm', 'snapshot', 'create', 'web', '--image', 'x'),
            ('svm', 'snapshot', 'create', 'web', '--dockerfile', 'x'),
            ('svm', 'snapshot', 'create', 'web', '--archive', 'image.tar'),
            ('svm', 'snapshot', 'create', '--image', 'x', '--dockerfile', 'y'),
            ('svm', 'snapshot', 'create', '--dockerfile', 'x', '--archive', 'y'),
            ('svm', 'snapshot', 'create', '--context', 'ctx'),
            ('svm', 'snapshot', 'create', '--target', 'stage'),
            ('svm', 'snapshot', 'create', '--build-arg', 'A=1'),
            ('svm', 'snapshot', 'create', '--engine', 'docker'),
        ]:
            with self.subTest(words=words):
                self.run_cli(*words, code=2)
