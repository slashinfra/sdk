import json
from typing import Any

import httpx
import pytest
from conftest import Clock, Harness, patch_attr, run_modes, svm_created_payload, svm_payload

from slashinfra import SlashinfraError


def case_create_is_plain(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(201, json=svm_created_payload())
        return httpx.Response(200, json=svm_payload())

    vm = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: client.svms.create(name="user-ada", profile="worker")
    )

    body = json.loads(requests[0].content)
    assert body == {"name": "user-ada", "profile_id": "worker"}
    assert vm.id == "6f1c0f0e8a"
    assert vm.name == "user-ada"
    assert vm.state == "stopped"
    assert vm.url == "https://6f1c0f0e8a.slashinfra.dev"


def case_create_sends_ttl_as_whole_seconds(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(201, json=svm_created_payload())
        return httpx.Response(200, json=svm_payload())

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: client.svms.create(name="user-ada", ttl=59.1)
    )

    assert json.loads(requests[0].content)["ttl_s"] == 60


def case_create_returns_a_full_model_without_a_second_read(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(201, json=svm_payload(name="user-ada"))

    vm = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: client.svms.create(name="user-ada")
    )

    assert (vm.id, vm.name, vm.state) == ("6f1c0f0e8a", "user-ada", "stopped")
    assert [request.method for request in requests] == ["POST"]


def case_create_with_a_project_field_reads_the_svm_in_that_project(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(201, json=svm_created_payload(project="proj_staging"))
        return httpx.Response(200, json=svm_payload(project="proj_staging", name="user-ada"))

    vm = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: client.svms.create(name="user-ada", project="staging")
    )

    assert vm.id == "6f1c0f0e8a"
    assert requests[1].url.params["project"] == "staging"


def case_get_or_create_sends_get_or_create_and_returns_the_existing_svm(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(200, json=svm_created_payload())
        return httpx.Response(200, json=svm_payload(name="user-ada"))

    vm = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: client.svms.get_or_create(name="user-ada", profile="worker")
    )

    assert vm.name == "user-ada"
    assert json.loads(requests[0].content) == {"name": "user-ada", "profile_id": "worker", "get_or_create": True}


def case_create_without_a_name_sends_no_get_or_create(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(201, json=svm_created_payload())
        return httpx.Response(200, json=svm_payload(name=None))

    vm = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: client.svms.create()
    )

    assert json.loads(requests[0].content) == {}
    assert "get_or_create" not in json.loads(requests[0].content)
    assert vm.name is None


def case_get_and_delete(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(200, json=svm_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            si.svms.delete(id="6f1c0f0e8a")
            return vm

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            await si.svms.delete(id="6f1c0f0e8a")
            return vm

        return go()

    vm = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging").run(run)

    assert vm.id == "6f1c0f0e8a"
    assert [request.method for request in requests] == ["GET", "DELETE"]
    assert str(requests[0].url) == "https://api.test/svms/user-ada?project=staging"
    assert str(requests[1].url) == "https://api.test/svms/6f1c0f0e8a?project=staging"


def case_context_manager_deletes_on_exit(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(200, json=svm_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            with vm as entered:
                assert entered is vm
            return vm.id

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            async with vm as entered:
                assert entered is vm
            return vm.id

        return go()

    assert Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run) == "6f1c0f0e8a"
    assert [request.method for request in requests] == ["GET", "DELETE"]


def case_context_manager_deletes_when_the_block_raises(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(200, json=svm_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            with si.svms.get("user-ada"):
                raise RuntimeError("boom")

        async def go() -> object:
            async with await si.svms.get("user-ada"):
                raise RuntimeError("boom")

        return go()

    with pytest.raises(RuntimeError, match="boom"):
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert [request.method for request in requests] == ["GET", "DELETE"]


def case_context_manager_ignores_a_missing_svm_on_exit(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "DELETE":
            return httpx.Response(404, json={"error": "gone", "code": "svm_not_found"})
        return httpx.Response(200, json=svm_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            with si.svms.get("user-ada"):
                pass
            return "done"

        async def go() -> object:
            async with await si.svms.get("user-ada"):
                pass
            return "done"

        return go()

    assert Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run) == "done"


def case_context_manager_propagates_a_failed_delete(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "DELETE":
            return httpx.Response(500, json={"error": "nope", "code": "internal"})
        return httpx.Response(200, json=svm_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            with si.svms.get("user-ada"):
                pass
            return "done"

        async def go() -> object:
            async with await si.svms.get("user-ada"):
                pass
            return "done"

        return go()

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", max_retries=0).run(run)

    assert raised.value.code == "internal"


def case_fork_sends_the_source_id_and_returns_the_new_handle(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(201, json=svm_payload(id="6f1c0f0e8b", name="build-2"))
        return httpx.Response(200, json=svm_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").fork(name="build-2")

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.fork(name="build-2")

        return go()

    forked = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (forked.id, forked.name) == ("6f1c0f0e8b", "build-2")
    assert json.loads(requests[1].content) == {"fork_of": "6f1c0f0e8a", "name": "build-2"}


def case_list_paginates_and_filters(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.params.get("cursor") is None:
            return httpx.Response(
                200,
                json={"svms": [svm_payload(id="6f1c0f0e8a")], "next_cursor": "page-2"},
            )
        return httpx.Response(
            200,
            json={"svms": [svm_payload(id="6f1c0f0e8b", name="user-bob")], "next_cursor": None},
        )

    svms = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging").run(
        lambda client: client.svms.list(label={"team": "a"}, limit=1)
    )

    assert [svm.id for svm in svms] == ["6f1c0f0e8a", "6f1c0f0e8b"]
    assert str(requests[0].url) == "https://api.test/svms?project=staging&label.team=a&limit=1"
    assert str(requests[1].url) == "https://api.test/svms?project=staging&label.team=a&limit=1&cursor=page-2"


def case_wait_retries_once_when_the_generation_moved(mode: str) -> None:
    requests: list[httpx.Request] = []
    wait_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal wait_calls
        requests.append(request)
        if request.url.path.endswith("/wait"):
            wait_calls += 1
            if wait_calls == 1:
                return httpx.Response(409, json={"error": "moved", "code": "generation_moved"})
            return httpx.Response(200, json=svm_payload(state="running", generation=2))
        if request.url.path == "/svms/user-ada":
            return httpx.Response(200, json=svm_payload(generation=1))
        return httpx.Response(200, json=svm_payload(generation=2))

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").wait("running", timeout=10)

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.wait("running", timeout=10)

        return go()

    vm = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert vm.state == "running"
    assert [request.url.path for request in requests] == [
        "/svms/user-ada",
        "/svms/6f1c0f0e8a/wait",
        "/svms/6f1c0f0e8a",
        "/svms/6f1c0f0e8a/wait",
    ]
    assert requests[1].url.params["generation"] == "1"
    assert requests[3].url.params["generation"] == "2"
    assert requests[3].url.params["timeout_s"] == "10"


def case_wait_rejects_an_unknown_state(mode: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=svm_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").wait("asleep")

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.wait("asleep")

        return go()

    with pytest.raises(ValueError, match="state must be running"):
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)


def case_wait_without_timeout_keeps_waiting_after_a_server_deadline(mode: str) -> None:
    wait_calls = 0
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal wait_calls
        requests.append(request)
        if request.url.path == "/svms/user-ada":
            return httpx.Response(200, json=svm_payload())
        wait_calls += 1
        if wait_calls == 1:
            return httpx.Response(408, json={"error": "not yet", "code": "wait_timeout"})
        return httpx.Response(200, json=svm_payload(state="running"))

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").wait("running")

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.wait("running")

        return go()

    vm = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    wait_requests = [request for request in requests if request.url.path.endswith("/wait")]
    assert vm.state == "running"
    assert len(wait_requests) == 2
    assert "timeout_s" not in wait_requests[0].url.params


def case_wait_returns_the_refreshed_handle_at_the_deadline(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    patch_attr(
        monkeypatch,
        f"slashinfra._{'async' if mode == 'async' else 'sync'}._svm._handle",
        "time",
        Clock(0.0, 0.0, 100.0),
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/svms/user-ada":
            return httpx.Response(200, json=svm_payload())
        if request.url.path.endswith("/wait"):
            return httpx.Response(408, json={"error": "not yet", "code": "wait_timeout"})
        return httpx.Response(200, json=svm_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").wait("running", timeout=10)

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.wait("running", timeout=10)

        return go()

    vm = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert vm.state == "stopped"
    assert [request.url.path for request in requests] == [
        "/svms/user-ada",
        "/svms/6f1c0f0e8a/wait",
        "/svms/6f1c0f0e8a",
    ]
    assert requests[1].url.params["timeout_s"] == "10"


def case_lifecycle_actions_and_update(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith(("/start", "/stop", "/pause")):
            return httpx.Response(200, json={"id": "6f1c0f0e8a", "generation": 2, "state": "running"})
        if request.method == "PATCH":
            return httpx.Response(200, json=svm_payload(labels={"team": "a"}, generation=2))
        return httpx.Response(200, json=svm_payload(generation=2))

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            vm.start()
            vm.stop()
            vm.pause()
            vm.refresh()
            return vm.update(labels={"team": "a"})

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            await vm.start()
            await vm.stop()
            await vm.pause()
            await vm.refresh()
            return await vm.update(labels={"team": "a"})

        return go()

    updated = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging").run(
        run
    )

    assert updated.labels == {"team": "a"}
    assert [(request.method, request.url.path) for request in requests] == [
        ("GET", "/svms/user-ada"),
        ("POST", "/svms/6f1c0f0e8a/start"),
        ("POST", "/svms/6f1c0f0e8a/stop"),
        ("POST", "/svms/6f1c0f0e8a/pause"),
        ("GET", "/svms/6f1c0f0e8a"),
        ("PATCH", "/svms/6f1c0f0e8a"),
    ]
    assert json.loads(requests[-1].content) == {"labels": {"team": "a"}}
    assert requests[-1].url.params["project"] == "staging"


def case_host_is_the_host_name_of_url_for_an_old_and_a_new_svm(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/new"):
            return httpx.Response(
                200,
                json=svm_payload(
                    host="quiet-otter-k4m2.slashinfra.dev",
                    url="https://quiet-otter-k4m2.slashinfra.dev/bin/bash",
                ),
            )
        return httpx.Response(200, json=svm_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("old").host, si.svms.get("new").host

        async def go() -> object:
            return (await si.svms.get("old")).host, (await si.svms.get("new")).host

        return go()

    old, new = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)
    assert old == "6f1c0f0e8a.slashinfra.dev"
    assert new == "quiet-otter-k4m2.slashinfra.dev"


def _svm_detail_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        **svm_payload(),
        "permissions": [],
        "ports": [],
        "inbox": {
            "address": "6f1c0f0e8a@slashinfra.dev",
            "allowed_senders": None,
            "enabled": False,
            "new": 0,
            "telegram": {
                "connected": False,
                "bot_username": None,
                "allowed_users": [],
                "pair_code": None,
                "pair_expires_ms": None,
            },
            "wake": True,
            "webhook_url": None,
        },
        "connections": [
            {
                "connection": "github",
                "name": "github",
                "provider": "github",
                "status": "active",
            }
        ],
    }
    payload.update(overrides)
    return payload


def case_create_connections_and_refuse_github(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(201, json=svm_created_payload())
        return httpx.Response(200, json=svm_payload(name="api"))

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.create(name="api", connections=["github", {"connection": "linear"}])

        async def go() -> object:
            return await si.svms.create(name="api", connections=["github", {"connection": "linear"}])

        return go()

    vm = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)
    assert vm.id == "6f1c0f0e8a"
    assert json.loads(requests[0].content) == {
        "name": "api",
        "connections": ["github", {"connection": "linear"}],
    }
    with pytest.raises(TypeError):
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda client: client.svms.create(name="api", github="conn_6f1c0f0e8a")
        )


def case_svm_connections_add_and_remove(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200, json=svm_payload() if request.url.path == "/svms/user-ada" else _svm_detail_payload()
        )

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            return (
                vm.connections.add("github"),
                vm.connections.remove("github"),
                vm.connections.attach("github"),
                vm.connections.detach("github"),
            )

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return (
                await vm.connections.add("github"),
                await vm.connections.remove("github"),
                await vm.connections.attach("github"),
                await vm.connections.detach("github"),
            )

        return go()

    added, removed, attached, detached = Harness(
        mode, handler, api_key="si_key_test.secret", base_url="https://api.test"
    ).run(run)
    assert (added.connections or [])[0].status == "active"
    assert (removed.connections or [])[0].connection == "github"
    assert (attached.connections or [])[0].status == "active"
    assert (detached.connections or [])[0].connection == "github"
    assert [(request.method, request.url.path) for request in requests] == [
        ("GET", "/svms/user-ada"),
        ("PUT", "/svms/6f1c0f0e8a/connections/github"),
        ("DELETE", "/svms/6f1c0f0e8a/connections/github"),
        ("PUT", "/svms/6f1c0f0e8a/connections/github"),
        ("DELETE", "/svms/6f1c0f0e8a/connections/github"),
    ]


def case_apply_profile_answers_what_it_added(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(200, json=svm_payload())
        return httpx.Response(200, json={"added": ["connection:github"], "changed": []})

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").apply_profile("web-team")

        async def go() -> object:
            return await (await si.svms.get("user-ada")).apply_profile("web-team")

        return go()

    applied = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)
    assert applied.added == ["connection:github"]
    assert applied.changed == []
    assert requests[-1].url.path == "/svms/6f1c0f0e8a/apply-profile"
    assert json.loads(requests[-1].content) == {"profile": "web-team"}


def case_activity(mode: str) -> None:
    requests: list[httpx.Request] = []
    activity_page = {
        "items": [
            {
                "machine": "6f1c0f0e8a",
                "at_ms": 1767225600000,
                "cpu_millis": 420,
                "memory_mib": 1229,
                "disk_mib": 3482,
                "hosts": [
                    {
                        "name": "api.github.com",
                        "connections": 12,
                        "blocked": 3,
                        "first_ms": 1767225600000,
                    }
                ],
                "events": [{"type": "wake", "reason": "create", "at_ms": 1767225600000}],
                "more_hosts": 0,
                "more_events": 0,
            }
        ],
        "next_cursor": "next-page",
        "visible_from_ms": 1767225600000,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=svm_payload() if request.url.path == "/svms/user-ada" else activity_page)

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").activity(
                from_ms=1767225600000, to_ms=1767229200000, limit=500, cursor="previous-page"
            )

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.activity(from_ms=1767225600000, to_ms=1767229200000, limit=500, cursor="previous-page")

        return go()

    page = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging").run(run)
    assert page.items[0].hosts[0].name == "api.github.com"
    assert page.next_cursor == "next-page"
    request = requests[-1]
    assert request.method == "GET"
    assert request.url.path == "/svms/6f1c0f0e8a/activity"
    assert request.url.params["project"] == "staging"
    assert request.url.params["from"] == "1767225600000"
    assert request.url.params["to"] == "1767229200000"
    assert request.url.params["limit"] == "500"
    assert request.url.params["cursor"] == "previous-page"


def test_svms(monkeypatch) -> None:
    run_modes(monkeypatch, case_create_is_plain)
    run_modes(monkeypatch, case_create_sends_ttl_as_whole_seconds)
    run_modes(monkeypatch, case_create_returns_a_full_model_without_a_second_read)
    run_modes(monkeypatch, case_create_with_a_project_field_reads_the_svm_in_that_project)
    run_modes(monkeypatch, case_get_or_create_sends_get_or_create_and_returns_the_existing_svm)
    run_modes(monkeypatch, case_create_without_a_name_sends_no_get_or_create)
    run_modes(monkeypatch, case_get_and_delete)
    run_modes(monkeypatch, case_context_manager_deletes_on_exit)
    run_modes(monkeypatch, case_context_manager_deletes_when_the_block_raises)
    run_modes(monkeypatch, case_context_manager_ignores_a_missing_svm_on_exit)
    run_modes(monkeypatch, case_context_manager_propagates_a_failed_delete)
    run_modes(monkeypatch, case_fork_sends_the_source_id_and_returns_the_new_handle)
    run_modes(monkeypatch, case_list_paginates_and_filters)
    run_modes(monkeypatch, case_wait_retries_once_when_the_generation_moved)
    run_modes(monkeypatch, case_wait_rejects_an_unknown_state)
    run_modes(monkeypatch, case_wait_without_timeout_keeps_waiting_after_a_server_deadline)
    run_modes(monkeypatch, case_wait_returns_the_refreshed_handle_at_the_deadline)
    run_modes(monkeypatch, case_lifecycle_actions_and_update)
    run_modes(monkeypatch, case_create_connections_and_refuse_github)
    run_modes(monkeypatch, case_svm_connections_add_and_remove)
    run_modes(monkeypatch, case_host_is_the_host_name_of_url_for_an_old_and_a_new_svm)
    run_modes(monkeypatch, case_apply_profile_answers_what_it_added)
    run_modes(monkeypatch, case_activity)
