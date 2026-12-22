import hashlib
import io
import json
import stat
import tarfile
from typing import Any

import httpx
import pytest
from conftest import Harness, modes_dir, run_modes, sse_response, step, svm_payload, with_svm

from slashinfra import Slashinfra, Snapshot, SnapshotFailedError


def _snapshot(**overrides: object) -> dict[str, object]:
    record: dict[str, object] = {
        "id": "0zs0pshr3x",
        "project": "proj_6f1c0f0e8a",
        "name": "postgres-17-a1b2",
        "state": "ready",
        "kind": "image",
        "error": None,
        "error_detail": None,
        "source": None,
        "created_ms": 1,
        "expires_ms": None,
        "logical_bytes": 1,
        "stored_bytes": 1,
        "used_by": [],
        "phase": None,
        "progress": None,
        "image": {
            "ref": "docker.io/library/postgres:17",
            "digest": "sha256:4f2a1c9e0b7d",
            "platform": "linux/amd64",
            "user": "postgres",
            "workdir": "/",
            "cmd": ["postgres"],
            "ports": [5432],
        },
    }
    record.update(overrides)
    return record


def case_snapshot_from_image_waits_and_creates_svm(mode: str) -> None:
    requests: list[httpx.Request] = []
    polls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        if path == "/snapshots" and request.method == "POST":
            return httpx.Response(202, json={**_snapshot(state="creating"), "reused": False})
        if path == "/snapshots/0zs0pshr3x":
            polls.append(path)
            return httpx.Response(
                200,
                json=_snapshot(state="creating") if len(polls) % 2 == 1 else _snapshot(),
            )
        if path == "/svms" and request.method == "POST":
            return httpx.Response(201, json=svm_payload(name="db", project="proj_6f1c0f0e8a"))
        if path == "/svms/6f1c0f0e8a":
            return httpx.Response(200, json=svm_payload(name="db", project="proj_6f1c0f0e8a"))
        raise AssertionError(f"unexpected request {request.method} {request.url}")  # noqa: TRY003

    def run(si: Any) -> Any:
        if mode == "sync":
            snapshot = si.snapshots.create(image="postgres:17")
            vm = si.svms.create(name="db", image="postgres:17")
            return snapshot, vm

        async def go() -> tuple[Any, Any]:
            snapshot = await si.snapshots.create(image="postgres:17")
            vm = await si.svms.create(name="db", image="postgres:17")
            return snapshot, vm

        return go()

    snapshot, vm = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (snapshot.state, snapshot.reused) == ("ready", False)
    assert vm.name == "db"
    assert json.loads(requests[0].content) == {"source": {"kind": "registry", "ref": "postgres:17"}}
    assert polls[:2] == ["/snapshots/0zs0pshr3x", "/snapshots/0zs0pshr3x"]
    posts = [request for request in requests if request.url.path == "/svms" and request.method == "POST"]
    assert json.loads(posts[0].content) == {"name": "db", "snapshot": "postgres-17-a1b2"}


def case_snapshot_reuse_ready_skips_polling(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={**_snapshot(), "reused": True})

    snapshot = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda si: si.snapshots.create(image="postgres:17")
    )
    assert snapshot.reused is True
    assert len(requests) == 1


def case_snapshot_failure_and_timeout(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/snapshots":
            return httpx.Response(202, json={**_snapshot(state="creating"), "reused": False})
        return httpx.Response(
            200,
            json=_snapshot(state="failed", error="image_unsupported", error_detail="no shell"),
        )

    def run_failure(si: Any) -> object:
        if mode == "sync":
            return si.snapshots.create(image="postgres:17")
        return si.snapshots.create(image="postgres:17")

    with pytest.raises(SnapshotFailedError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run_failure)
    error = raised.value
    assert isinstance(error.snapshot, Snapshot)
    assert (error.code, error.detail, error.snapshot.state) == ("image_unsupported", "no shell", "failed")

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/snapshots":
            return httpx.Response(202, json={**_snapshot(state="creating"), "reused": False})
        raise AssertionError("the timeout must happen before a poll")  # noqa: TRY003

    def run_timeout(si: Any) -> object:
        if mode == "sync":
            return si.snapshots.create(image="postgres:17", timeout=0)
        return si.snapshots.create(image="postgres:17", timeout=0)

    with pytest.raises(TimeoutError):
        Harness(mode, timeout_handler, api_key="si_key_test.secret", base_url="https://api.test").run(run_timeout)


def case_snapshot_archive_upload(mode: str) -> None:
    content = b"\x01\x02\x03\x04"
    digest = hashlib.sha256(content).hexdigest()
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/uploads":
            return httpx.Response(
                201,
                json={
                    "id": "upl_4k2m9x0zq",
                    "url": "https://s3.test/upload",
                    "method": "PUT",
                    "headers": {"content-length": str(len(content))},
                    "region": "eu",
                    "expires_ms": 1,
                },
            )
        if request.url.host == "s3.test":
            return httpx.Response(200)
        if request.url.path == "/snapshots":
            return httpx.Response(200, json={**_snapshot(state="creating"), "reused": False})
        raise AssertionError(f"unexpected request {request.url}")  # noqa: TRY003

    def run(si: Any) -> Any:
        if mode == "sync":
            return si.snapshots.create(archive=io.BytesIO(content), wait=False)
        return si.snapshots.create(archive=io.BytesIO(content), wait=False)

    created = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)
    assert created.state == "creating"
    assert json.loads(requests[0].content) == {"size_bytes": 4, "sha256": digest}
    assert requests[1].method == "PUT"
    assert requests[1].headers.get("authorization") is None
    assert requests[1].content == content
    assert json.loads(requests[2].content) == {"source": {"kind": "archive", "upload": "upl_4k2m9x0zq"}}

    with pytest.raises(TypeError):
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda si: si.snapshots.create()
        )
    with pytest.raises(TypeError):
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda si: si.svms.create(image="postgres:17", archive=io.BytesIO(content))
        )


def case_exec_user_and_jobs_options(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        if request.url.path == "/usr/bin/job":
            return httpx.Response(200, content=b"7\n")
        return sse_response([("exit", '{"code":0,"timed_out":false}')])

    def run(si: Any) -> object:
        def go(vm: Any) -> object:
            if mode == "sync":
                vm.exec("true", user="postgres")
                vm.jobs.start("true", cwd="/home/user/app", env={"A": "1"}, user="postgres")
                return None
            return go_async(vm)

        async def go_async(vm: Any) -> object:
            await vm.exec("true", user="postgres")
            await vm.jobs.start("true", cwd="/home/user/app", env={"A": "1"}, user="postgres")
            return None

        return with_svm(mode, si, go)

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)
    exec_request = next(
        request for request in requests if request.url.host != "api.test" and request.url.path != "/usr/bin/job"
    )
    assert exec_request.url.params["user"] == "postgres"
    job = next(request for request in requests if request.url.path == "/usr/bin/job")
    assert job.url.params["cwd"] == "/home/user/app"
    assert job.url.params.get_list("env") == ["A=1"]
    assert job.url.params["user"] == "postgres"


def case_files_upload_dir_and_download_dir(mode: str, tmp_path: Any) -> None:
    local = tmp_path / "local"
    local.mkdir()
    (local / "a.txt").write_text("hello")
    (local / "a.txt").chmod(0o640)
    uploaded: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        if request.method == "PUT":
            uploaded.append(request.content)
            return httpx.Response(204)
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            info = tarfile.TarInfo("a.txt")
            info.size = 5
            info.mode = 0o640
            archive.addfile(info, io.BytesIO(b"hello"))
            info_dir = tarfile.TarInfo("sub")
            info_dir.type = tarfile.DIRTYPE
            info_dir.mode = 0o750
            archive.addfile(info_dir)
        return httpx.Response(200, content=buffer.getvalue())

    def run(si: Any) -> object:
        def go(vm: Any) -> object:
            if mode == "sync":
                vm.files.upload_dir(str(local), "/home/user/out")
                vm.files.download_dir("/home/user/out", str(tmp_path / "out"))
                return None
            return go_async(vm)

        async def go_async(vm: Any) -> object:
            await vm.files.upload_dir(str(local), "/home/user/out")
            await vm.files.download_dir("/home/user/out", str(tmp_path / "out"))
            return None

        return with_svm(mode, si, go)

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)
    assert len(uploaded) == 1
    with tarfile.open(fileobj=io.BytesIO(uploaded[0])) as archive:
        assert archive.getnames() == ["a.txt"]
        assert archive.getmember("a.txt").mode == 0o640
    out = tmp_path / "out"
    assert (out / "a.txt").read_text() == "hello"
    assert stat.S_IMODE((out / "a.txt").stat().st_mode) == 0o640
    assert stat.S_IMODE((out / "sub").stat().st_mode) == 0o750


def case_connection_registry_create(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            201,
            json={
                "id": "conn_6f1c0f0e8a",
                "provider": "registry",
                "account": "ghcr.io",
                "status": "active",
                "created_ms": 1,
            },
        )

    def run(si: Any) -> Any:
        fields = {
            "provider": "registry",
            "host": "ghcr.io",
            "auth": "basic",
            "username": "octo",
            "token": "secret",
        }
        if mode == "sync":
            return si.connections.create(**fields)
        return si.connections.create(**fields)

    created = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)
    assert (created.provider, created.account) == ("registry", "ghcr.io")
    assert json.loads(requests[0].content)["auth"] == "basic"


def case_client_reads_si_config_dir_api_url(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    (tmp_path / "config.json").write_text('{"api_url": "https://config.test/"}')
    monkeypatch.setenv("SI_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("SI_BASE_URL", raising=False)
    monkeypatch.delenv("SI_API_URL", raising=False)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/.well-known/oauth-protected-resource":
            return httpx.Response(
                200, json={"resource": "https://config.test", "authorization_servers": ["https://auth.test"]}
            )
        if request.url.host == "auth.test":
            if request.url.path == "/.well-known/oauth-authorization-server":
                return httpx.Response(
                    200,
                    json={
                        "issuer": "https://auth.test",
                        "token_endpoint": "https://auth.test/oauth2/token",
                        "revocation_endpoint": "https://auth.test/oauth2/revoke",
                    },
                )
            return httpx.Response(200, json={"access_token": "token", "expires_in": 900})
        return httpx.Response(200, json=[])

    si = Slashinfra(
        api_key="si_key_test.secret",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    si.snapshots.list()
    si.close()
    assert any(str(request.url).startswith("https://config.test/snapshots") for request in requests)


def test_images(monkeypatch, tmp_path) -> None:
    run_modes(monkeypatch, case_snapshot_from_image_waits_and_creates_svm)
    run_modes(monkeypatch, case_snapshot_reuse_ready_skips_polling)
    run_modes(monkeypatch, case_snapshot_failure_and_timeout)
    run_modes(monkeypatch, case_snapshot_archive_upload)
    run_modes(monkeypatch, case_exec_user_and_jobs_options)
    modes_dir(
        monkeypatch,
        tmp_path,
        "test_files_upload_dir_and_download_dir",
        lambda mode, _, local: case_files_upload_dir_and_download_dir(mode, local),
    )
    run_modes(monkeypatch, case_connection_registry_create)
    with monkeypatch.context() as m:
        local = tmp_path / "test_client_reads_si_config_dir_api_url"
        local.mkdir(parents=True, exist_ok=True)
        step(
            "test_client_reads_si_config_dir_api_url", lambda: lambda: case_client_reads_si_config_dir_api_url(m, local)
        )
