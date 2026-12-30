import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from conftest import Harness, run_modes

from slashinfra._async._project._types import ConnectionCreateFields, ProjectConnectionCreateFields


def case_projects_list_and_create(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(
                201, json={"id": "proj_6f1c0f0e8a", "name": "staging", "created_ms": 1, "default_profile": None}
            )
        return httpx.Response(
            200,
            json=[
                {"id": "proj_default", "name": "default", "created_ms": 1, "default_profile": None},
                {"id": "proj_6f1c0f0e8a", "name": "staging", "created_ms": 2, "default_profile": None},
            ],
        )

    def run(si: Any) -> object:
        if mode == "sync":
            return si.projects.list(), si.projects.create("staging")

        async def go() -> object:
            return await si.projects.list(), await si.projects.create("staging")

        return go()

    projects, created = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert [project.name for project in projects] == ["default", "staging"]
    assert created.id == "proj_6f1c0f0e8a"
    assert json.loads(requests[1].content) == {"name": "staging"}


def case_projects_get_update_delete(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(
            200, json={"id": "proj_6f1c0f0e8a", "name": "stage", "created_ms": 1, "default_profile": None}
        )

    def run(si: Any) -> object:
        if mode == "sync":
            project = si.projects.get("staging")
            updated = si.projects.update("staging", "stage")
            si.projects.delete("stage")
            return project, updated

        async def go() -> object:
            project = await si.projects.get("staging")
            updated = await si.projects.update("staging", "stage")
            await si.projects.delete("stage")
            return project, updated

        return go()

    project, updated = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert project.name == "stage"
    assert updated.name == "stage"
    assert [(request.method, request.url.path) for request in requests] == [
        ("GET", "/projects/staging"),
        ("PATCH", "/projects/staging"),
        ("DELETE", "/projects/stage"),
    ]
    assert json.loads(requests[1].content) == {"name": "stage"}


def case_profiles_create_and_update_use_the_project(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_profile_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            return si.profiles.create(name="worker", toolsets=["node"])

        async def go() -> object:
            return await si.profiles.create(name="worker", toolsets=["node"])

        return go()

    profile = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging").run(
        run
    )

    assert profile.name == "worker"
    assert json.loads(requests[0].content) == {"name": "worker", "toolsets": ["node"], "project": "staging"}


def case_profiles_list_get_update_delete(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/profiles":
            return httpx.Response(200, json=[_profile_payload()])
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(200, json=_profile_payload(name="build"))

    def run(si: Any) -> object:
        if mode == "sync":
            profiles = si.profiles.list()
            profile = si.profiles.get("worker")
            updated = si.profiles.update("worker", name="build")
            si.profiles.delete("build")
            return profiles, profile, updated

        async def go() -> object:
            profiles = await si.profiles.list()
            profile = await si.profiles.get("worker")
            updated = await si.profiles.update("worker", name="build")
            await si.profiles.delete("build")
            return profiles, profile, updated

        return go()

    profiles, profile, updated = Harness(
        mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging"
    ).run(run)

    assert [item.name for item in profiles] == ["worker"]
    assert profile.name == "build"
    assert updated.name == "build"
    assert requests[0].url.params["project"] == "staging"
    assert json.loads(requests[2].content) == {"name": "build"}
    assert requests[2].method == "PUT"


def case_secrets_flows(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "DELETE":
            return httpx.Response(204)
        if request.method == "GET" and request.url.path == "/secrets":
            return httpx.Response(200, json=[_secret_payload()])
        return httpx.Response(200 if request.method != "POST" else 201, json=_secret_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            created = si.secrets.create(name="openai", value="sk-...", description="key")
            updated = si.secrets.update("openai", None)
            replaced = si.secrets.replace("openai", "sk-new")
            listed = si.secrets.list()
            si.secrets.delete("openai")
            return created, updated, replaced, listed

        async def go() -> object:
            created = await si.secrets.create(name="openai", value="sk-...", description="key")
            updated = await si.secrets.update("openai", None)
            replaced = await si.secrets.replace("openai", "sk-new")
            listed = await si.secrets.list()
            await si.secrets.delete("openai")
            return created, updated, replaced, listed

        return go()

    created, updated, replaced, listed = Harness(
        mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging"
    ).run(run)

    assert created.name == "openai"
    assert updated.name == "openai"
    assert replaced.name == "openai"
    assert [secret.name for secret in listed] == ["openai"]
    assert json.loads(requests[0].content) == {
        "name": "openai",
        "value": "sk-...",
        "description": "key",
        "project": "staging",
    }
    assert json.loads(requests[1].content) == {"description": None}
    assert json.loads(requests[2].content) == {"value": "sk-new"}


def case_ssh_keys_create_and_list(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(201, json=_ssh_key_payload())
        return httpx.Response(200, json=[_ssh_key_payload()])

    def run(si: Any) -> object:
        if mode == "sync":
            return si.ssh_keys.create("ssh-ed25519 AAAA ada@laptop", name="laptop"), si.ssh_keys.list()

        async def go() -> object:
            return (
                await si.ssh_keys.create("ssh-ed25519 AAAA ada@laptop", name="laptop"),
                await si.ssh_keys.list(),
            )

        return go()

    key, keys = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert key.name == "laptop"
    assert [item.name for item in keys] == ["laptop"]
    assert json.loads(requests[0].content) == {"public_key": "ssh-ed25519 AAAA ada@laptop", "name": "laptop"}


def case_usage_get_encodes_from_and_to(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_usage_payload())

    usage = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging").run(
        lambda client: client.usage.get(from_=1767225600000, to=1769904000000, label={"tenant": "acme", "tier": "api"})
    )

    assert usage.plan.max_svms == 5
    assert str(requests[0].url) == (
        "https://api.test/usage?project=staging&from=1767225600000&to=1769904000000&label.tenant=acme&label.tier=api"
    )


def case_snapshots_list_get_update_delete(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/snapshots":
            return httpx.Response(200, json=[_snapshot_payload()])
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(200, json=_snapshot_payload(name="before-v2"))

    def run(si: Any) -> object:
        if mode == "sync":
            listed = si.snapshots.list()
            one = si.snapshots.get("before-upgrade")
            updated = si.snapshots.update("before-upgrade", "before-v2")
            si.snapshots.delete("before-v2")
            return listed, one, updated

        async def go() -> object:
            listed = await si.snapshots.list()
            one = await si.snapshots.get("before-upgrade")
            updated = await si.snapshots.update("before-upgrade", "before-v2")
            await si.snapshots.delete("before-v2")
            return listed, one, updated

        return go()

    listed, one, updated = Harness(
        mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging"
    ).run(run)

    assert [snapshot.name for snapshot in listed] == ["before-upgrade"]
    assert one.name == "before-v2"
    assert updated.name == "before-v2"
    assert json.loads(requests[2].content) == {"name": "before-v2"}


def _profile_payload(name: str = "worker") -> dict[str, object]:
    return {
        "id": "prof_6f1c0f0e8a",
        "labels": {},
        "connections": [],
        "name": name,
        "project": "proj_6f1c0f0e8a",
        "concurrency": 64,
        "created_ms": 1,
        "updated_ms": 1,
        "egress": {"allowed_domains": [], "filtering": False, "blocked": False},
        "env": {},
        "github": None,
        "inbox": {"allowed_senders": None, "enabled": False},
        "readiness": None,
        "secret_injections": [],
        "readable_secrets": [],
        "sleep": None,
        "toolsets": ["node"],
    }


def _secret_payload() -> dict[str, object]:
    return {
        "id": "sec_6f1c0f0e8a",
        "name": "openai",
        "project": "proj_6f1c0f0e8a",
        "created_ms": 1,
        "updated_ms": 1,
        "version": 1,
        "description": "key",
    }


def _ssh_key_payload() -> dict[str, object]:
    return {
        "id": "k5x2m8q1z0",
        "name": "laptop",
        "fingerprint": "SHA256:abc",
        "public_key": "ssh-ed25519 AAAA",
        "type": "ssh-ed25519",
        "added_by": "ada@example.com",
        "created_ms": 1,
    }


def _snapshot_payload(name: str = "before-upgrade") -> dict[str, object]:
    return {
        "id": "0zs0pshr3x",
        "kind": "user",
        "name": name,
        "project": "proj_6f1c0f0e8a",
        "state": "ready",
        "created_ms": 1,
        "expires_ms": None,
        "error": None,
        "source": "6f1c0f0e8a",
        "used_by": [],
        "logical_bytes": 1,
        "stored_bytes": 1,
        "error_detail": None,
        "phase": None,
        "progress": None,
        "image": None,
    }


def _usage_payload() -> dict[str, object]:
    return {
        "from_ms": 1767225600000,
        "to_ms": 1769904000000,
        "project": "proj_6f1c0f0e8a",
        "plan": {
            "databases_allowed": False,
            "dedicated_allowed": False,
            "id": "standard",
            "inbox_allowed": True,
            "max_memory_mib": 8192,
            "max_open_ports": 50,
            "max_snapshots": 50,
            "max_svms": 5,
            "max_url_ttl_s": 2592000,
            "public_ports_allowed": True,
            "schedule_min_interval_s": 300,
            "schedules_max": 10,
            "stream_max_s": 3600,
        },
        "svms": [],
        "totals": {
            "dedicated_cpu_milli_s": 0,
            "dedicated_memory_mib_s": 0,
            "disk_mib_ms": 0,
            "ingress_bytes": 0,
            "running_ms": 0,
            "shared_cpu_milli_s": 0,
            "shared_memory_mib_s": 0,
            "storage_byte_s": 0,
        },
    }


def case_audit_actors(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "actors": [
                    {"actor": "user:8Xk2mQ4pLd", "kind": "person", "name": "Ada Byron"},
                    {"actor": "operator", "kind": "system", "name": "SlashInfra"},
                ]
            },
        )

    def run(si: Any) -> object:
        if mode == "sync":
            return si.audit.actors()

        async def go() -> object:
            return await si.audit.actors()

        return go()

    actors = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert [(actor.actor, actor.kind, actor.name) for actor in actors.actors] == [
        ("user:8Xk2mQ4pLd", "person", "Ada Byron"),
        ("operator", "system", "SlashInfra"),
    ]
    assert [(request.method, request.url.path) for request in requests] == [("GET", "/audit/actors")]


def case_audit_list_resource(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"entries": [], "next_cursor": None})

    def run(si: Any) -> object:
        if mode == "sync":
            return si.audit.list(resource="svm"), si.audit.list()

        async def go() -> object:
            return await si.audit.list(resource="svm"), await si.audit.list()

        return go()

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert [request.method for request in requests] == ["GET", "GET"]
    assert [request.url.path for request in requests] == ["/audit", "/audit"]
    assert requests[0].url.params["resource"] == "svm"
    assert "resource" not in requests[1].url.params


def case_sessions(mode: str) -> None:
    requests: list[httpx.Request] = []
    session = {
        "id": "grt_6f1c0f0e8a",
        "kind": "cli",
        "current": False,
        "created_ms": 1767225600000,
        "last_used_ms": 1767225600000,
        "expires_ms": 1769817600000,
        "ip": None,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(204) if request.method == "DELETE" else httpx.Response(200, json=[session])

    def run(si: Any) -> object:
        if mode == "sync":
            listed = si.sessions.list()
            si.sessions.delete("grt_6f1c0f0e8a")
            return listed

        async def go() -> object:
            listed = await si.sessions.list()
            await si.sessions.delete("grt_6f1c0f0e8a")
            return listed

        return go()

    listed = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert [(item.id, item.kind, item.current) for item in listed] == [("grt_6f1c0f0e8a", "cli", False)]
    assert [(request.method, request.url.path) for request in requests] == [
        ("GET", "/sessions"),
        ("DELETE", "/sessions/grt_6f1c0f0e8a"),
    ]


def case_mcp_connections(mode: str) -> None:
    requests: list[httpx.Request] = []
    connection = {
        "id": "mcp_6f1c0f0e8a",
        "client_id": "https://claude.ai/oauth/claude-code-client-metadata",
        "client_name": "Claude Code",
        "client_host": "claude.ai",
        "access": "full",
        "projects": ["proj_6f1c0f0e8a"],
        "connections": None,
        "created_ms": 1767225600000,
        "last_used_ms": None,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "DELETE":
            return httpx.Response(204)
        if request.method == "PUT":
            return httpx.Response(200, json=connection)
        return httpx.Response(200, json=[connection])

    def run(si: Any) -> object:
        if mode == "sync":
            listed = si.mcp_connections.list()
            saved = si.mcp_connections.save(
                "https://claude.ai/oauth/claude-code-client-metadata",
                access="full",
                projects=["proj_6f1c0f0e8a"],
            )
            si.mcp_connections.delete("mcp_6f1c0f0e8a")
            return listed, saved

        async def go() -> object:
            listed = await si.mcp_connections.list()
            saved = await si.mcp_connections.save(
                "https://claude.ai/oauth/claude-code-client-metadata",
                access="full",
                projects=["proj_6f1c0f0e8a"],
            )
            await si.mcp_connections.delete("mcp_6f1c0f0e8a")
            return listed, saved

        return go()

    listed, saved = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert [item.id for item in listed] == ["mcp_6f1c0f0e8a"]
    assert (saved.client_name, saved.access, saved.model_dump(mode="json")["projects"]) == (
        "Claude Code",
        "full",
        ["proj_6f1c0f0e8a"],
    )
    assert [(request.method, request.url.path) for request in requests] == [
        ("GET", "/mcp-connections"),
        ("PUT", "/mcp-connections"),
        ("DELETE", "/mcp-connections/mcp_6f1c0f0e8a"),
    ]
    assert json.loads(requests[1].content) == {
        "client_id": "https://claude.ai/oauth/claude-code-client-metadata",
        "access": "full",
        "projects": ["proj_6f1c0f0e8a"],
    }


def _connection_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "id": "conn_6f1c0f0e8a",
        "project": "proj_6f1c0f0e8a",
        "name": "github",
        "provider": "github",
        "account": "acme",
        "status": "active",
        "created_ms": 1767225600000,
    }
    payload.update(overrides)
    return payload


def _connection_detail_payload() -> dict[str, object]:
    return {
        **_connection_payload(),
        "secret_id": "connection:conn_6f1c0f0e8a",
        "secret_injections": [],
        "env": {},
    }


def _provider_payload() -> dict[str, object]:
    return {
        "id": "github",
        "label": "GitHub",
        "kind": "github",
        "hosts": ["github.com"],
        "setup": "github",
    }


def _uses_payload() -> dict[str, object]:
    return {
        "uses": [{"kind": "svm", "id": "6f1c0f0e8a", "name": "api"}],
        "next_cursor": None,
    }


def case_connections(mode: str) -> None:
    requests: list[httpx.Request] = []
    authorization = {"id": "conn_6f1c0f0e8a", "authorize_url": "https://github.com/login"}

    def handler(request: httpx.Request) -> httpx.Response:  # noqa: PLR0911 - one canned route per branch
        requests.append(request)
        path = request.url.path
        if request.method == "DELETE":
            return httpx.Response(204)
        if path == "/connection-providers":
            return httpx.Response(200, json=[_provider_payload()])
        if path == "/connections" and request.method == "POST":
            return httpx.Response(200, json=authorization)
        if path == "/connections":
            return httpx.Response(200, json=[_connection_payload()])
        if path.endswith("/finish"):
            return httpx.Response(200, json=_connection_payload())
        if path.endswith("/reconnect"):
            return httpx.Response(200, json=authorization)
        if path.endswith("/uses"):
            return httpx.Response(200, json=_uses_payload())
        if path == "/connections/github/attach":
            return httpx.Response(
                200,
                json={
                    "attached": [{"id": "6f1c0f0e8a", "name": "api"}],
                    "failed": [{"name": "web", "code": "connection_conflict", "details": {"host": "api.example.com"}}],
                    "next_cursor": None,
                },
            )
        if path == "/connections/github/detach":
            return httpx.Response(
                200,
                json={
                    "detached": [{"id": "6f1c0f0e8a", "name": "api"}],
                    "failed": [],
                    "next_cursor": None,
                },
            )
        if path == "/connections/github/repositories":
            return httpx.Response(
                200, json={"repositories": ["api", "web"], "manage_url": "https://github.com/settings/installations/1"}
            )
        if path == "/connections/conn_6f1c0f0e8a" and request.method == "GET":
            return httpx.Response(200, json=_connection_detail_payload())
        if path == "/connections/github" and request.method == "PATCH":
            return httpx.Response(200, json=_connection_payload(name="work-github"))
        return httpx.Response(200, json=_connection_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            listed = si.connections.list(provider="github")
            providers = si.connections.providers()
            created = si.connections.create(provider="github")
            detail = si.connections.get("conn_6f1c0f0e8a")
            updated = si.connections.update("github", name="work-github")
            resaved = si.connections.update("github", client_secret="new-secret")  # noqa: S106 - fake value
            attached = si.connections.attach("github", labels={"role": "agent"})
            detached = si.connections.detach("github", svms=["api"])
            reconnected = si.connections.reconnect("github")
            uses = si.connections.uses("github")
            repositories = si.connections.repositories("github")
            finished = si.connections.finish("conn_6f1c0f0e8a", code="code-1", name="github")
            waited = si.connections.wait("conn_6f1c0f0e8a", 1)
            si.connections.delete("github")
            return (
                listed,
                providers,
                created,
                detail,
                updated,
                resaved,
                attached,
                detached,
                reconnected,
                uses,
                repositories,
                finished,
                waited,
            )

        async def go() -> object:
            listed = await si.connections.list(provider="github")
            providers = await si.connections.providers()
            created = await si.connections.create(provider="github")
            detail = await si.connections.get("conn_6f1c0f0e8a")
            updated = await si.connections.update("github", name="work-github")
            resaved = await si.connections.update("github", client_secret="new-secret")  # noqa: S106 - fake value
            attached = await si.connections.attach("github", labels={"role": "agent"})
            detached = await si.connections.detach("github", svms=["api"])
            reconnected = await si.connections.reconnect("github")
            uses = await si.connections.uses("github")
            repositories = await si.connections.repositories("github")
            finished = await si.connections.finish("conn_6f1c0f0e8a", code="code-1", name="github")
            waited = await si.connections.wait("conn_6f1c0f0e8a", 1)
            await si.connections.delete("github")
            return (
                listed,
                providers,
                created,
                detail,
                updated,
                resaved,
                attached,
                detached,
                reconnected,
                uses,
                repositories,
                finished,
                waited,
            )

        return go()

    results = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging").run(
        run
    )
    (
        listed,
        providers,
        created,
        detail,
        updated,
        resaved,
        attached,
        detached,
        reconnected,
        uses,
        repositories,
        finished,
        waited,
    ) = results

    assert [item.provider for item in listed] == ["github"]
    assert [item.id for item in providers] == ["github"]
    assert created.authorize_url == "https://github.com/login"
    assert detail.secret_id == "connection:conn_6f1c0f0e8a"  # noqa: S105 - fake value in a contract test
    assert updated.name == "work-github"
    assert resaved.name == "work-github"
    assert [item.name for item in attached.attached] == ["api"]
    assert attached.failed[0].code == "connection_conflict"
    assert attached.failed[0].details == {"host": "api.example.com"}
    assert [item.name for item in detached.detached] == ["api"]
    assert reconnected.authorize_url == "https://github.com/login"
    assert [item.name for item in uses.uses] == ["api"]
    assert repositories.repositories == ["api", "web"]
    assert finished.id == "conn_6f1c0f0e8a"
    assert waited.account == "acme"
    assert [(request.method, request.url.path) for request in requests] == [
        ("GET", "/connections"),
        ("GET", "/connection-providers"),
        ("POST", "/connections"),
        ("GET", "/connections/conn_6f1c0f0e8a"),
        ("PATCH", "/connections/github"),
        ("PATCH", "/connections/github"),
        ("POST", "/connections/github/attach"),
        ("POST", "/connections/github/detach"),
        ("POST", "/connections/github/reconnect"),
        ("GET", "/connections/github/uses"),
        ("GET", "/connections/github/repositories"),
        ("POST", "/connections/conn_6f1c0f0e8a/finish"),
        ("GET", "/connections/conn_6f1c0f0e8a"),
        ("DELETE", "/connections/github"),
    ]
    assert requests[0].url.params["project"] == "staging"
    assert requests[0].url.params["provider"] == "github"
    assert json.loads(requests[2].content) == {"provider": "github", "project": "staging"}
    assert requests[4].url.params["project"] == "staging"
    assert json.loads(requests[5].content) == {"client_secret": "new-secret"}
    assert json.loads(requests[6].content) == {"labels": {"role": "agent"}}
    assert requests[6].url.params["project"] == "staging"
    assert json.loads(requests[7].content) == {"svms": ["api"]}
    assert json.loads(requests[11].content) == {"code": "code-1", "name": "github"}


def case_connections_wait_expires(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(404, json={"error": "This connection does not exist.", "code": "connection_not_found"})

    def run(si: Any) -> object:
        if mode == "sync":
            si.connections.wait("conn_missing", 0)
            return None

        async def go() -> object:
            await si.connections.wait("conn_missing", 0)
            return None

        return go()

    with pytest.raises(TimeoutError):
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)
    assert requests == []


def case_profiles_add_connections_from_svm_and_default(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(201, json=_profile_payload(name="web-team"))

    def run(si: Any) -> object:
        fields = {
            "name": "web-team",
            "from_svm": "6f1c0f0e8a",
            "default": True,
            "connections": ["github", {"connection": "linear"}],
        }
        if mode == "sync":
            return si.profiles.create(**fields)

        async def go() -> object:
            return await si.profiles.create(**fields)

        return go()

    profile = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging").run(
        run
    )
    assert profile.name == "web-team"
    assert json.loads(requests[0].content) == {
        "name": "web-team",
        "from_svm": "6f1c0f0e8a",
        "default": True,
        "connections": ["github", {"connection": "linear"}],
        "project": "staging",
    }


def case_connections_tailscale_and_token(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        body = json.loads(request.content)
        if body.get("provider") == "tailscale":
            return httpx.Response(
                200,
                json={
                    "id": "conn_6f1c0f0e8a",
                    "setup": {
                        "issuer": "https://api.tailscale.com",
                        "subject": "connection:conn_6f1c0f0e8a",
                        "scope": "auth_keys",
                        "tag": "tag:slashinfra",
                        "url": "https://login.tailscale.com/a/abc",
                    },
                },
            )
        return httpx.Response(201, json=_connection_payload(provider="token", account="stripe"))

    def run(si: Any) -> object:
        if mode == "sync":
            tailscale = si.connections.create(provider="tailscale", tag="tag:slashinfra")
            token = si.connections.create(
                provider="token",
                service="stripe",
                name="stripe",
                token="sk_test",  # noqa: S106 - fake value
            )
            api_key = si.connections.create(
                provider="api_key",
                name="billing",
                hosts=["api.example.com"],
                key="sk_test",
                send_as={"basic": {"username": "acme"}},
                env={"BILLING_KEY": "placeholder"},
            )
            return tailscale, token, api_key

        async def go() -> object:
            tailscale = await si.connections.create(provider="tailscale", tag="tag:slashinfra")
            token = await si.connections.create(
                provider="token",
                service="stripe",
                name="stripe",
                token="sk_test",  # noqa: S106 - fake value
            )
            api_key = await si.connections.create(
                provider="api_key",
                name="billing",
                hosts=["api.example.com"],
                key="sk_test",
                send_as={"basic": {"username": "acme"}},
                env={"BILLING_KEY": "placeholder"},
            )
            return tailscale, token, api_key

        return go()

    tailscale, token, api_key = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        run
    )
    assert tailscale.setup.scope == "auth_keys"
    assert token.provider == "token"
    assert api_key.provider == "token"
    assert [json.loads(request.content)["provider"] for request in requests] == ["tailscale", "token", "api_key"]
    assert json.loads(requests[2].content) == {
        "provider": "api_key",
        "name": "billing",
        "hosts": ["api.example.com"],
        "key": "sk_test",
        "send_as": {"basic": {"username": "acme"}},
        "env": {"BILLING_KEY": "placeholder"},
    }


def case_connection_create_fields_match_the_api(mode: str) -> None:
    schema = json.loads((Path(__file__).parents[2] / "spec" / "api.openapi.json").read_text())
    variants = schema["components"]["schemas"]["ConnectionCreate"]["anyOf"]
    wanted = {name for variant in variants for name in variant["properties"]}
    names = set(ConnectionCreateFields.__annotations__)
    assert names == wanted, f"{mode}: the create fields differ from the API"
    assert set(ProjectConnectionCreateFields.__annotations__) == wanted - {"project"}


def test_resources(monkeypatch) -> None:
    run_modes(monkeypatch, case_connection_create_fields_match_the_api)
    run_modes(monkeypatch, case_projects_list_and_create)
    run_modes(monkeypatch, case_projects_get_update_delete)
    run_modes(monkeypatch, case_profiles_create_and_update_use_the_project)
    run_modes(monkeypatch, case_profiles_list_get_update_delete)
    run_modes(monkeypatch, case_profiles_add_connections_from_svm_and_default)
    run_modes(monkeypatch, case_connections)
    run_modes(monkeypatch, case_connections_wait_expires)
    run_modes(monkeypatch, case_connections_tailscale_and_token)
    run_modes(monkeypatch, case_secrets_flows)
    run_modes(monkeypatch, case_ssh_keys_create_and_list)
    run_modes(monkeypatch, case_usage_get_encodes_from_and_to)
    run_modes(monkeypatch, case_snapshots_list_get_update_delete)
    run_modes(monkeypatch, case_audit_actors)
    run_modes(monkeypatch, case_audit_list_resource)
    run_modes(monkeypatch, case_sessions)
    run_modes(monkeypatch, case_mcp_connections)
