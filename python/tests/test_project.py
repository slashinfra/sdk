from __future__ import annotations

import contextlib
import inspect
import json
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from conftest import Harness, run_modes, step, svm_created_payload, svm_payload
from pydantic import ValidationError

from slashinfra import AsyncProjectClient, ProjectClient, SlashinfraError

OPERATIONS_PATH = Path(__file__).resolve().parents[2] / "spec" / "operations.json"
OPERATIONS = json.loads(OPERATIONS_PATH.read_text())["operations"]

# operationId -> attribute segments from the view
MAPPING: dict[str, tuple[str, ...]] = {
    name: tuple(entry["segments"][1:] if entry["segments"][0] == "projects" else entry["segments"])
    for name, entry in OPERATIONS.items()
    if (entry["project"] is not None or name == "svms.delete") and not entry["handle"]
}

CALLS: dict[str, Callable[[Any], object]] = {
    "agentSessions.list": lambda view: view.agent_sessions.list(),
    "connections.attach": lambda view: view.connections.attach("github", svms=["build-1"]),
    "connections.create": lambda view: view.connections.create(provider="github"),
    "connections.delete": lambda view: view.connections.delete("github"),
    "connections.detach": lambda view: view.connections.detach("github", labels={"role": "agent"}),
    "connections.get": lambda view: view.connections.get("github"),
    "connections.list": lambda view: view.connections.list(),
    "connections.reconnect": lambda view: view.connections.reconnect("github"),
    "connections.update": lambda view: view.connections.update("github", name="work-github"),
    "connections.repositories": lambda view: view.connections.repositories("github"),
    "connections.uses": lambda view: view.connections.uses("github"),
    "commands.exec": lambda view: view.commands.exec(["build-1"], "true"),
    "commands.readFile": lambda view: view.commands.read_file("build-1", "/home/user/notes.txt"),
    "commands.startJobs": lambda view: view.commands.start_jobs(["build-1"], "true"),
    "commands.stopJobs": lambda view: view.commands.stop_jobs([{"svm": "build-1", "job": 1}]),
    "commands.waitJobs": lambda view: view.commands.wait_jobs([{"svm": "build-1", "job": 1}]),
    "commands.writeFiles": lambda view: view.commands.write_files(["build-1"], "/home/user/notes.txt", "hello"),
    "profiles.create": lambda view: view.profiles.create(name="dev"),
    "profiles.delete": lambda view: view.profiles.delete("dev"),
    "profiles.get": lambda view: view.profiles.get("dev"),
    "profiles.list": lambda view: view.profiles.list(),
    "profiles.update": lambda view: view.profiles.update("dev", concurrency=2),
    "projects.accessRules.delete": lambda view: view.access_rules.delete("workers"),
    "projects.accessRules.get": lambda view: view.access_rules.get(),
    "projects.accessRules.put": lambda view: view.access_rules.put(
        "workers", {"from": {"role": "worker"}, "permissions": ["usage:read"]}
    ),
    "projects.accessRules.set": lambda view: view.access_rules.set(
        [{"from": {"role": "worker"}, "to": {}, "permissions": ["svms:read"]}]
    ),
    "secrets.create": lambda view: view.secrets.create(name="openai", value="sk-test"),
    "secrets.delete": lambda view: view.secrets.delete("openai"),
    "secrets.list": lambda view: view.secrets.list(),
    "secrets.replace": lambda view: view.secrets.replace("openai", "sk-new"),
    "secrets.update": lambda view: view.secrets.update("openai", "key"),
    "snapshots.create": lambda view: view.snapshots.create(image="postgres:17", wait=False),
    "snapshots.delete": lambda view: view.snapshots.delete("before-upgrade"),
    "snapshots.get": lambda view: view.snapshots.get("before-upgrade"),
    "snapshots.list": lambda view: view.snapshots.list(),
    "snapshots.update": lambda view: view.snapshots.update("before-upgrade", "before-v2"),
    "svms.create": lambda view: view.svms.create(name="build-1"),
    "svms.delete": lambda view: view.svms.delete("6f1c0f0e8a"),
    "svms.get": lambda view: view.svms.get("build-1"),
    "svms.list": lambda view: view.svms.list(),
    "uploads.create": lambda view: view.uploads.create(size_bytes=5, sha256="a" * 64),
    "usage.get": lambda view: view.usage.get(),
}


def _resolve(root: object, segments: tuple[str, ...]) -> object:
    target = root
    for segment in segments:
        target = getattr(target, segment)
    return target


def _consume(result: object) -> None:
    if isinstance(result, Iterator):
        list(result)


async def _aconsume(result: object) -> None:
    if inspect.isawaitable(result):
        result = await result
    if isinstance(result, AsyncIterator):
        async for _ in result:
            pass
    elif isinstance(result, Iterator):
        list(result)


def _carries_project(request: httpx.Request) -> bool:
    if request.url.params.get("project") == "acme":
        return True
    if request.url.path.startswith("/projects/acme/"):
        return True
    if request.method in {"POST", "PUT", "PATCH"} and request.content:
        body = json.loads(request.content)
        return isinstance(body, dict) and body.get("project") == "acme"
    return False


def case_every_project_scoped_operation_is_on_the_view() -> None:
    expected = {name for name, entry in OPERATIONS.items() if entry["project"] is not None and not entry["handle"]}
    assert expected - set(MAPPING) == set()
    # svms.delete takes an id and no project in the spec; the view sends its project anyway.
    assert set(MAPPING) - expected == {"svms.delete"}


def case_every_view_request_carries_the_project(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "DELETE":
            return httpx.Response(204)
        if request.url.path == "/svms" and request.method == "POST":
            return httpx.Response(201, json=svm_created_payload(project="proj_acme"))
        return httpx.Response(200, json={})

    def run(si: Any) -> object:
        view = si.project("acme")
        if mode == "sync":
            for operation_id, call in CALLS.items():
                before = len(requests)
                with contextlib.suppress(SlashinfraError, ValidationError):
                    _consume(call(view))
                assert len(requests) > before, operation_id
                for request in requests[before:]:
                    assert _carries_project(request), (
                        operation_id,
                        request.method,
                        str(request.url),
                    )
            return None

        async def go() -> None:
            for operation_id, call in CALLS.items():
                before = len(requests)
                with contextlib.suppress(SlashinfraError, ValidationError):
                    await _aconsume(call(view))
                assert len(requests) > before, operation_id
                for request in requests[before:]:
                    assert _carries_project(request), (
                        operation_id,
                        request.method,
                        str(request.url),
                    )

        return go()

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="default").run(run)


def case_get_or_create_keeps_the_view_project_on_the_handle(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/svms" and request.method == "POST":
            return httpx.Response(201, json=svm_created_payload(project="proj_acme"))
        if request.url.path == "/svms/6f1c0f0e8a":
            return httpx.Response(200, json=svm_payload(project="proj_acme"))
        return httpx.Response(200, json={})

    def run(si: Any) -> object:
        view = si.project("acme")
        if mode == "sync":
            vm = view.svms.get_or_create(name="user-ada")
            with pytest.raises(SlashinfraError):
                vm.ports.list()
            return vm

        async def go() -> object:
            vm = await view.svms.get_or_create(name="user-ada")
            with pytest.raises(SlashinfraError):
                await vm.ports.list()
            return vm

        return go()

    vm = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="default").run(run)

    assert vm.id == "6f1c0f0e8a"
    assert json.loads(requests[0].content) == {
        "name": "user-ada",
        "get_or_create": True,
        "project": "acme",
    }
    assert requests[1].url.path == "/svms/6f1c0f0e8a"
    assert requests[1].url.params["project"] == "acme"
    assert requests[2].url.path == "/svms/6f1c0f0e8a/ports"
    assert requests[2].url.params["project"] == "acme"


def case_view_has_no_organization_wide_resource(mode: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    def run(si: Any) -> object:
        view = si.project("acme")
        if mode == "sync":
            assert isinstance(view, ProjectClient)
        else:
            assert isinstance(view, AsyncProjectClient)
        for name in [
            "projects",
            "ssh_keys",
            "keys",
            "toolsets",
            "self",
            "audit",
            "whoami",
        ]:
            assert not hasattr(view, name), name
        assert not hasattr(view.secrets, "presets")
        return None

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)


def case_view_access_rules_set_takes_the_array(mode: str) -> None:
    requests: list[httpx.Request] = []
    rules = [{"from": {"role": "orchestrator"}, "to": {"role": "worker"}, "permissions": ["svms:read"]}]

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"rules": []})

    def run(si: Any) -> object:
        view = si.project("acme")
        if mode == "sync":
            view.access_rules.get()
            view.access_rules.set(rules)
            return None

        async def go() -> None:
            await view.access_rules.get()
            await view.access_rules.set(rules)

        return go()

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert [request.url.path for request in requests] == [
        "/projects/acme/access-rules",
        "/projects/acme/access-rules",
    ]
    assert json.loads(requests[1].content) == {"rules": rules}


def test_project(monkeypatch) -> None:
    step(
        "test_every_project_scoped_operation_is_on_the_view",
        case_every_project_scoped_operation_is_on_the_view,
    )
    run_modes(monkeypatch, case_every_view_request_carries_the_project)
    run_modes(monkeypatch, case_get_or_create_keeps_the_view_project_on_the_handle)
    run_modes(monkeypatch, case_view_has_no_organization_wide_resource)
    run_modes(monkeypatch, case_view_access_rules_set_takes_the_array)
