import json
import time
from typing import Any

import httpx
from conftest import Harness, run_modes, svm_payload


def case_ports_open_puts_the_access(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            if request.method == "PUT":
                requests.append(request)
                return httpx.Response(
                    200,
                    json={"port": 3000, "access": "public", "url": "https://3000-6f1c0f0e8a.slashinfra.dev/"},
                )
            return httpx.Response(200, json=svm_payload())
        raise AssertionError("unexpected SVM request")  # noqa: TRY003 - test fixture

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").ports.open(3000, access="public")

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.ports.open(3000, access="public")

        return go()

    preview = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging").run(
        run
    )

    assert (preview.port, preview.access, preview.url) == (
        3000,
        "public",
        "https://3000-6f1c0f0e8a.slashinfra.dev/",
    )
    assert str(requests[0].url) == "https://api.test/svms/6f1c0f0e8a/ports/3000?project=staging"
    assert json.loads(requests[0].content) == {"access": "public"}


def case_ports_list_close_and_presign(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            requests.append(request)
            if request.url.path == "/svms/user-ada":
                return httpx.Response(200, json=svm_payload())
            if request.method == "GET" and request.url.path.endswith("/ports"):
                return httpx.Response(
                    200,
                    json=[
                        {
                            "port": 3000,
                            "access": "authenticated",
                            "url": "https://3000-6f1c0f0e8a.slashinfra.dev/?si_access=x",
                        }
                    ],
                )
            if request.method == "DELETE":
                return httpx.Response(204)
            return httpx.Response(
                200,
                json={
                    "url": "https://3000-6f1c0f0e8a.slashinfra.dev/?si_access=x",
                    "expires_at": 1,
                    "jti": "6f1c0f0e8a",
                },
            )
        return httpx.Response(200, json=svm_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            previews = vm.ports.list()
            vm.ports.close(3000)
            link = vm.ports.presign(3000)
            return previews, link

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            previews = await vm.ports.list()
            await vm.ports.close(3000)
            link = await vm.ports.presign(3000)
            return previews, link

        return go()

    previews, link = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert [(preview.port, preview.access, preview.url) for preview in previews] == [
        (3000, "authenticated", "https://3000-6f1c0f0e8a.slashinfra.dev/?si_access=x")
    ]
    assert link.expires_at == 1
    assert requests[2].method == "DELETE"
    assert requests[3].url.path == "/svms/6f1c0f0e8a/ports/3000/url"
    assert json.loads(requests[3].content) == {}


def case_presign_ttl_is_sent_as_whole_seconds(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            if request.url.path == "/svms/user-ada":
                return httpx.Response(200, json=svm_payload())
            requests.append(request)
            return httpx.Response(
                200,
                json={
                    "url": "https://3000-6f1c0f0e8a.slashinfra.dev/?si_access=x",
                    "expires_at": 1,
                    "jti": "6f1c0f0e8a",
                },
            )
        return httpx.Response(200, json=svm_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").ports.presign(3000, ttl=60.2)

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.ports.presign(3000, ttl=60.2)

        return go()

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert json.loads(requests[0].content) == {"ttl_s": 61}


def case_grants_create_through_token_exchange(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=svm_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            before = int(time.time() * 1000)
            grant = vm.grants.create(
                methods=["GET", "POST"],
                paths=["/home/user/out/**"],
                args=["--release"],
                ttl=899.2,
            )
            return grant, before

        async def go() -> object:
            before = int(time.time() * 1000)
            vm = await si.svms.get("user-ada")
            grant = await vm.grants.create(
                methods=["GET", "POST"],
                paths=["/home/user/out/**"],
                args=["--release"],
                ttl=899.2,
            )
            return grant, before

        return go()

    grant, before = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert grant.url == "https://6f1c0f0e8a.slashinfra.dev/?si_access=si_test"
    assert grant.token == "si_test"  # noqa: S105 - a fixture token
    assert before + 900_000 - 5 <= grant.expires_at <= int(time.time() * 1000) + 900_000 + 5
    assert [request.url.path for request in requests] == ["/svms/user-ada"]


def case_grants_revoke_uses_the_grant_token(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=svm_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            grant = vm.grants.create(methods=["GET"], paths=["/home/user/out/**"])
            vm.grants.revoke(grant)
            return None

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            grant = await vm.grants.create(methods=["GET"], paths=["/home/user/out/**"])
            await vm.grants.revoke(grant)
            return None

        return go()

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert [request.url.path for request in requests] == ["/svms/user-ada"]


def case_svm_snapshots_create(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            requests.append(request)
            if request.url.path.endswith("/snapshots"):
                return httpx.Response(202, json=_snapshot_payload())
            return httpx.Response(200, json=svm_payload())
        return httpx.Response(200, json=svm_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").snapshots.create(name="before-upgrade", ttl=60.2)

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.snapshots.create(name="before-upgrade", ttl=60.2)

        return go()

    snapshot = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert snapshot.name == "before-upgrade"
    assert str(requests[-1].url).endswith("/svms/6f1c0f0e8a/snapshots")
    assert json.loads(requests[-1].content) == {"name": "before-upgrade", "ttl_s": 61}


def _snapshot_payload() -> dict[str, object]:
    return {
        "id": "0zs0pshr3x",
        "kind": "user",
        "name": "before-upgrade",
        "project": "proj_6f1c0f0e8a",
        "state": "creating",
        "created_ms": 1767225600000,
        "expires_ms": None,
        "error": None,
        "source": "6f1c0f0e8a",
        "used_by": [],
        "logical_bytes": 0,
        "stored_bytes": 0,
        "error_detail": None,
        "phase": None,
        "progress": None,
        "image": None,
    }


def test_ports_grants(monkeypatch) -> None:
    run_modes(monkeypatch, case_ports_open_puts_the_access)
    run_modes(monkeypatch, case_ports_list_close_and_presign)
    run_modes(monkeypatch, case_presign_ttl_is_sent_as_whole_seconds)
    run_modes(monkeypatch, case_grants_create_through_token_exchange)
    run_modes(monkeypatch, case_grants_revoke_uses_the_grant_token)
    run_modes(monkeypatch, case_svm_snapshots_create)
