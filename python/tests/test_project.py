from __future__ import annotations

import asyncio
import contextlib
import inspect
import json
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from conftest import Harness, svm_created_payload, svm_payload
from pydantic import ValidationError

from slashinfra import AsyncProjectClient, AsyncSlashinfra, ProjectClient, Slashinfra, SlashinfraError

SPEC_PATH = Path(__file__).resolve().parents[2] / "spec" / "api.openapi.json"

# operationId -> attribute segments from the view
MAPPING: dict[str, tuple[str, ...]] = {
    "agentSessions.list": ("agent_sessions", "list"),
    "commands.exec": ("commands", "exec"),
    "commands.readFile": ("commands", "read_file"),
    "commands.startJobs": ("commands", "start_jobs"),
    "commands.stopJobs": ("commands", "stop_jobs"),
    "commands.waitJobs": ("commands", "wait_jobs"),
    "commands.writeFiles": ("commands", "write_files"),
    "databases.backups.create": ("databases", "backups", "create"),
    "databases.backups.list": ("databases", "backups", "list"),
    "databases.branches.create": ("databases", "branches", "create"),
    "databases.branches.delete": ("databases", "branches", "delete"),
    "databases.branches.rotatePassword": ("databases", "branches", "rotate_password"),
    "databases.create": ("databases", "create"),
    "databases.delete": ("databases", "delete"),
    "databases.get": ("databases", "get"),
    "databases.list": ("databases", "list"),
    "profiles.create": ("profiles", "create"),
    "profiles.delete": ("profiles", "delete"),
    "profiles.get": ("profiles", "get"),
    "profiles.list": ("profiles", "list"),
    "profiles.update": ("profiles", "update"),
    "projects.accessRules.get": ("access_rules", "get"),
    "projects.accessRules.set": ("access_rules", "set"),
    "secrets.create": ("secrets", "create"),
    "secrets.delete": ("secrets", "delete"),
    "secrets.list": ("secrets", "list"),
    "secrets.replace": ("secrets", "replace"),
    "secrets.update": ("secrets", "update"),
    "snapshots.delete": ("snapshots", "delete"),
    "snapshots.get": ("snapshots", "get"),
    "snapshots.list": ("snapshots", "list"),
    "snapshots.update": ("snapshots", "update"),
    "svms.create": ("svms", "create"),
    "svms.delete": ("svms", "delete"),
    "svms.get": ("svms", "get"),
    "svms.list": ("svms", "list"),
    "usage.get": ("usage", "get"),
}

CALLS: dict[str, Callable[[Any], object]] = {
    "agentSessions.list": lambda view: view.agent_sessions.list(),
    "commands.exec": lambda view: view.commands.exec(["build-1"], "true"),
    "commands.readFile": lambda view: view.commands.read_file("build-1", "/home/user/notes.txt"),
    "commands.startJobs": lambda view: view.commands.start_jobs(["build-1"], "true"),
    "commands.stopJobs": lambda view: view.commands.stop_jobs([{"svm": "build-1", "job": 1}]),
    "commands.waitJobs": lambda view: view.commands.wait_jobs([{"svm": "build-1", "job": 1}]),
    "commands.writeFiles": lambda view: view.commands.write_files(["build-1"], "/home/user/notes.txt", "hello"),
    "databases.backups.create": lambda view: view.databases.backups.create("app", cron="0 3 * * *", keep=7),
    "databases.backups.list": lambda view: view.databases.backups.list("app"),
    "databases.branches.create": lambda view: view.databases.branches.create("app", name="dev"),
    "databases.branches.delete": lambda view: view.databases.branches.delete("app", "dev"),
    "databases.branches.rotatePassword": lambda view: view.databases.branches.rotate_password("app", "main"),
    "databases.create": lambda view: view.databases.create(name="app", size=512),
    "databases.delete": lambda view: view.databases.delete("app"),
    "databases.get": lambda view: view.databases.get("app"),
    "databases.list": lambda view: view.databases.list(),
    "profiles.create": lambda view: view.profiles.create(name="dev"),
    "profiles.delete": lambda view: view.profiles.delete("dev"),
    "profiles.get": lambda view: view.profiles.get("dev"),
    "profiles.list": lambda view: view.profiles.list(),
    "profiles.update": lambda view: view.profiles.update("dev", concurrency=2),
    "projects.accessRules.get": lambda view: view.access_rules.get(),
    "projects.accessRules.set": lambda view: view.access_rules.set(
        [{"from": {"role": "worker"}, "to": {}, "permissions": ["svms:read"]}]
    ),
    "secrets.create": lambda view: view.secrets.create(name="openai", value="sk-test"),
    "secrets.delete": lambda view: view.secrets.delete("openai"),
    "secrets.list": lambda view: view.secrets.list(),
    "secrets.replace": lambda view: view.secrets.replace("openai", "sk-new"),
    "secrets.update": lambda view: view.secrets.update("openai", "key"),
    "snapshots.delete": lambda view: view.snapshots.delete("before-upgrade"),
    "snapshots.get": lambda view: view.snapshots.get("before-upgrade"),
    "snapshots.list": lambda view: view.snapshots.list(),
    "snapshots.update": lambda view: view.snapshots.update("before-upgrade", "before-v2"),
    "svms.create": lambda view: view.svms.create(name="build-1"),
    "svms.delete": lambda view: view.svms.delete("6f1c0f0e8a"),
    "svms.get": lambda view: view.svms.get("build-1"),
    "svms.list": lambda view: view.svms.list(),
    "usage.get": lambda view: view.usage.get(),
}

METHODS = frozenset({"get", "post", "put", "patch", "delete"})


def _is_record(value: object) -> bool:
    return isinstance(value, dict)


def _spec_operations() -> list[tuple[str, str, dict[str, Any]]]:
    spec = json.loads(SPEC_PATH.read_text())
    operations: list[tuple[str, str, dict[str, Any]]] = []
    for path, methods in spec["paths"].items():
        for method, operation in methods.items():
            if method in METHODS and isinstance(operation, dict) and "operationId" in operation:
                operations.append((operation["operationId"], path, operation))
    return operations


def _body_has_project(operation: dict[str, Any], spec: dict[str, Any]) -> bool:
    body = operation.get("requestBody")
    if not isinstance(body, dict):
        return False
    for media in body.get("content", {}).values():
        schema = media.get("schema", {})
        if isinstance(schema.get("$ref"), str):
            name = schema["$ref"].split("/")[-1]
            schema = spec["components"]["schemas"].get(name, {})
        if "project" in schema.get("properties", {}):
            return True
    return False


def _project_scope(_operation_id: str, path: str, operation: dict[str, Any]) -> str | None:
    spec = json.loads(SPEC_PATH.read_text())
    if path.startswith("/projects/{ref}/"):
        return "path"
    if any(
        parameter.get("in") == "query" and parameter.get("name") == "project"
        for parameter in operation.get("parameters", [])
    ):
        return "query"
    if _body_has_project(operation, spec):
        return "body"
    return None


def _handle_operation(operation_id: str, path: str) -> bool:
    return operation_id == "svms.update" or path.startswith("/svms/{ref}/")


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


def test_every_project_scoped_operation_is_on_the_view() -> None:
    expected = {
        operation_id
        for operation_id, path, operation in _spec_operations()
        if _project_scope(operation_id, path, operation) is not None and not _handle_operation(operation_id, path)
    }
    assert expected - set(MAPPING) == set()
    # svms.delete takes an id and no project in the spec; the view sends its project anyway.
    assert set(MAPPING) - expected == {"svms.delete"}


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_every_view_request_carries_the_project(mode: str) -> None:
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


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_get_or_create_keeps_the_view_project_on_the_handle(mode: str) -> None:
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


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_view_has_no_organization_wide_resource(mode: str) -> None:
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
            "connections",
            "whoami",
        ]:
            assert not hasattr(view, name), name
        assert not hasattr(view.secrets, "presets")
        return None

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_view_access_rules_set_takes_the_array(mode: str) -> None:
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


def test_project_client_types() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    si = Slashinfra(
        api_key="si_key_test.secret",
        base_url="https://api.test",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    try:
        assert isinstance(si.project("acme"), ProjectClient)
    finally:
        si.close()

    async def go() -> None:
        async with AsyncSlashinfra(
            api_key="si_key_test.secret",
            base_url="https://api.test",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        ) as asi:
            assert isinstance(asi.project("acme"), AsyncProjectClient)

    asyncio.run(go())
