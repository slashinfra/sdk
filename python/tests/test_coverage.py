import json
from pathlib import Path
from typing import Any, get_args

import httpx
import pytest
from conftest import Harness, svm_payload

from slashinfra import AsyncSlashinfra, AsyncSvm, PortAccess, Slashinfra, Svm, SvmData

SPEC_PATH = Path(__file__).resolve().parents[2] / "spec" / "api.openapi.json"

# operationId -> ("client" | "vm", attribute segments from that root)
MAPPING: dict[str, tuple[str, tuple[str, ...]]] = {
    "agentSessions.delete": ("client", ("agent_sessions", "delete")),
    "agentSessions.list": ("client", ("agent_sessions", "list")),
    "audit.actors": ("client", ("audit", "actors")),
    "audit.list": ("client", ("audit", "list")),
    "commands.exec": ("client", ("commands", "exec")),
    "commands.readFile": ("client", ("commands", "read_file")),
    "commands.startJobs": ("client", ("commands", "start_jobs")),
    "commands.stopJobs": ("client", ("commands", "stop_jobs")),
    "commands.waitJobs": ("client", ("commands", "wait_jobs")),
    "commands.writeFiles": ("client", ("commands", "write_files")),
    "connections.create": ("client", ("connections", "create")),
    "connections.delete": ("client", ("connections", "delete")),
    "connections.get": ("client", ("connections", "get")),
    "connections.list": ("client", ("connections", "list")),
    "databases.backups.create": ("client", ("databases", "backups", "create")),
    "databases.backups.list": ("client", ("databases", "backups", "list")),
    "databases.branches.create": ("client", ("databases", "branches", "create")),
    "databases.branches.delete": ("client", ("databases", "branches", "delete")),
    "databases.branches.rotatePassword": ("client", ("databases", "branches", "rotate_password")),
    "databases.create": ("client", ("databases", "create")),
    "databases.delete": ("client", ("databases", "delete")),
    "databases.get": ("client", ("databases", "get")),
    "databases.list": ("client", ("databases", "list")),
    "keys.whoami": ("client", ("keys", "whoami")),
    "mcpConnections.delete": ("client", ("mcp_connections", "delete")),
    "mcpConnections.list": ("client", ("mcp_connections", "list")),
    "mcpConnections.save": ("client", ("mcp_connections", "save")),
    "sessions.delete": ("client", ("sessions", "delete")),
    "sessions.list": ("client", ("sessions", "list")),
    "profiles.create": ("client", ("profiles", "create")),
    "profiles.delete": ("client", ("profiles", "delete")),
    "profiles.get": ("client", ("profiles", "get")),
    "profiles.list": ("client", ("profiles", "list")),
    "profiles.update": ("client", ("profiles", "update")),
    "projects.accessRules.get": ("client", ("projects", "access_rules", "get")),
    "projects.accessRules.set": ("client", ("projects", "access_rules", "set")),
    "projects.create": ("client", ("projects", "create")),
    "projects.delete": ("client", ("projects", "delete")),
    "projects.get": ("client", ("projects", "get")),
    "projects.list": ("client", ("projects", "list")),
    "projects.update": ("client", ("projects", "update")),
    "secrets.create": ("client", ("secrets", "create")),
    "secrets.delete": ("client", ("secrets", "delete")),
    "secrets.list": ("client", ("secrets", "list")),
    "secrets.presets.list": ("client", ("secrets", "presets", "list")),
    "secrets.replace": ("client", ("secrets", "replace")),
    "secrets.update": ("client", ("secrets", "update")),
    "self.get": ("client", ("self", "get")),
    "self.messages.ack": ("client", ("self", "messages", "ack")),
    "self.messages.attachment": ("client", ("self", "messages", "attachment")),
    "self.messages.get": ("client", ("self", "messages", "get")),
    "self.messages.list": ("client", ("self", "messages", "list")),
    "self.messages.raw": ("client", ("self", "messages", "raw")),
    "self.messages.reply": ("client", ("self", "messages", "reply")),
    "snapshots.delete": ("client", ("snapshots", "delete")),
    "snapshots.get": ("client", ("snapshots", "get")),
    "snapshots.list": ("client", ("snapshots", "list")),
    "snapshots.update": ("client", ("snapshots", "update")),
    "sshKeys.create": ("client", ("ssh_keys", "create")),
    "sshKeys.delete": ("client", ("ssh_keys", "delete")),
    "sshKeys.list": ("client", ("ssh_keys", "list")),
    "svms.create": ("client", ("svms", "create")),
    "svms.delete": ("client", ("svms", "delete")),
    "svms.get": ("client", ("svms", "get")),
    "svms.inbox.get": ("vm", ("inbox", "get")),
    "svms.inbox.set": ("vm", ("inbox", "set")),
    "svms.inbox.telegram.delete": ("vm", ("inbox", "telegram", "delete")),
    "svms.inbox.telegram.pair": ("vm", ("inbox", "telegram", "pair")),
    "svms.inbox.telegram.set": ("vm", ("inbox", "telegram", "set")),
    "svms.inbox.telegram.users.set": ("vm", ("inbox", "telegram", "users", "set")),
    "svms.inbox.webhook.rotate": ("vm", ("inbox", "webhook", "rotate")),
    "svms.list": ("client", ("svms", "list")),
    "svms.messages.ack": ("vm", ("messages", "ack")),
    "svms.messages.attachment": ("vm", ("messages", "attachment")),
    "svms.messages.get": ("vm", ("messages", "get")),
    "svms.messages.list": ("vm", ("messages", "list")),
    "svms.messages.raw": ("vm", ("messages", "raw")),
    "svms.messages.reply": ("vm", ("messages", "reply")),
    "svms.messages.send": ("vm", ("messages", "send")),
    "svms.pause": ("vm", ("pause",)),
    "svms.ports.close": ("vm", ("ports", "close")),
    "svms.ports.list": ("vm", ("ports", "list")),
    "svms.ports.open": ("vm", ("ports", "open")),
    "svms.ports.presign": ("vm", ("ports", "presign")),
    "svms.ports.rotate": ("vm", ("ports", "rotate")),
    "svms.schedules.create": ("vm", ("schedules", "create")),
    "svms.schedules.delete": ("vm", ("schedules", "delete")),
    "svms.schedules.get": ("vm", ("schedules", "get")),
    "svms.schedules.list": ("vm", ("schedules", "list")),
    "svms.schedules.run": ("vm", ("schedules", "run")),
    "svms.schedules.runs.list": ("vm", ("schedules", "runs", "list")),
    "svms.schedules.update": ("vm", ("schedules", "update")),
    "svms.sleep.set": ("vm", ("sleep", "set")),
    "svms.snapshots.create": ("vm", ("snapshots", "create")),
    "svms.start": ("vm", ("start",)),
    "svms.stop": ("vm", ("stop",)),
    "svms.update": ("vm", ("update",)),
    "svms.wait": ("vm", ("wait",)),
    "toolsets.list": ("client", ("toolsets", "list")),
    "usage.get": ("client", ("usage", "get")),
}


def _spec_operation_ids() -> set[str]:
    spec = json.loads(SPEC_PATH.read_text())
    ids = set()
    for methods in spec["paths"].values():
        for operation in methods.values():
            if (
                isinstance(operation, dict)
                and "operationId" in operation
                and operation["operationId"] != "svms.grants.rotate"
                and operation["operationId"] != "auth.protectedResource"
                and operation["operationId"] != "auth.protectedResourceMcp"
            ):
                ids.add(operation["operationId"])
    return ids


def _resolve(root: object, segments: tuple[str, ...]) -> object:
    target: Any = root
    for segment in segments:
        target = getattr(target, segment)
    return target


def test_port_access_matches_the_spec_enum() -> None:
    spec = json.loads(SPEC_PATH.read_text())
    enum = spec["components"]["schemas"]["PortOpen"]["properties"]["access"]["enum"]
    assert list(get_args(PortAccess)) == enum


def test_every_spec_operation_has_a_mapping() -> None:
    missing = _spec_operation_ids() - set(MAPPING)
    stale = set(MAPPING) - _spec_operation_ids()
    assert (missing, stale) == (set(), set())


def test_every_operation_has_a_typed_method_on_both_clients() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    si = Slashinfra(
        api_key="si_key_test.secret",
        base_url="https://api.test",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    asi = AsyncSlashinfra(
        api_key="si_key_test.secret",
        base_url="https://api.test",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    data = SvmData.model_validate(svm_payload())
    roots = {
        "client": (si, asi),
        "vm": (Svm(si, data), AsyncSvm(asi, data)),
    }
    for operation_id, (root, segments) in sorted(MAPPING.items()):
        sync_root, async_root = roots[root]
        assert callable(_resolve(sync_root, segments)), operation_id
        assert callable(_resolve(async_root, segments)), operation_id


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_databases_branches_and_backups(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(  # noqa: PLR0911 - one return per canned route
        request: httpx.Request,
    ) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        if "/branches/" in path and path.endswith("/password"):
            return httpx.Response(
                200,
                json={
                    "connection": {
                        "forward": "postgres://db:5432/app",
                        "password": "new-secret",
                        "user": "postgres",
                        "wss": "wss://db.slashinfra.dev/",
                    }
                },
            )
        if path.endswith("/branches") and request.method == "POST":
            return httpx.Response(201, json=_database_payload(name="dev", database="app", created=True))
        if path.endswith("/backups") and request.method == "POST":
            return httpx.Response(201, json=_schedule_payload())
        if path.endswith("/backups"):
            return httpx.Response(200, json=[_schedule_payload()])
        if request.method == "POST" and path == "/databases":
            return httpx.Response(201, json=_database_payload(created=True))
        if request.method == "DELETE":
            return httpx.Response(204)
        if path == "/databases":
            return httpx.Response(200, json=[_database_payload()])
        return httpx.Response(200, json=_database_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            created = si.databases.create(name="app", size=512)
            branch = si.databases.branches.create("app", name="dev")
            backup = si.databases.backups.create("app", cron="0 3 * * *", keep=7)
            listed = si.databases.list()
            got = si.databases.get("app")
            rotated = si.databases.branches.rotate_password("app", "main")
            backups = si.databases.backups.list("app")
            si.databases.branches.delete("app", "dev")
            si.databases.delete("app")
            return created, branch, backup, listed, got, rotated, backups

        async def go() -> object:
            created = await si.databases.create(name="app", size=512)
            branch = await si.databases.branches.create("app", name="dev")
            backup = await si.databases.backups.create("app", cron="0 3 * * *", keep=7)
            listed = await si.databases.list()
            got = await si.databases.get("app")
            rotated = await si.databases.branches.rotate_password("app", "main")
            backups = await si.databases.backups.list("app")
            await si.databases.branches.delete("app", "dev")
            await si.databases.delete("app")
            return created, branch, backup, listed, got, rotated, backups

        return go()

    created, branch, backup, listed, got, rotated, backups = Harness(
        mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging"
    ).run(run)

    assert created.branches == ["main"]
    assert branch.name == "dev"
    assert backup.cron == "0 3 * * *"
    assert [database.name for database in listed] == ["app"]
    assert got.name == "app"
    assert rotated.connection.password == "new-secret"  # noqa: S105 - fake value in a contract test
    assert [schedule.name for schedule in backups] == ["nightly"]
    assert [(request.method, request.url.path) for request in requests] == [
        ("POST", "/databases"),
        ("POST", "/databases/app/branches"),
        ("POST", "/databases/app/backups"),
        ("GET", "/databases"),
        ("GET", "/databases/app"),
        ("POST", "/databases/app/branches/main/password"),
        ("GET", "/databases/app/backups"),
        ("DELETE", "/databases/app/branches/dev"),
        ("DELETE", "/databases/app"),
    ]
    assert json.loads(requests[0].content) == {"name": "app", "size": 512, "project": "staging"}
    assert json.loads(requests[1].content) == {"name": "dev"}
    assert json.loads(requests[2].content) == {"cron": "0 3 * * *", "keep": 7}
    assert requests[3].url.params["project"] == "staging"


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_connections_sessions_audit_toolsets(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(  # noqa: PLR0911 - one return per canned route
        request: httpx.Request,
    ) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        if request.method == "DELETE":
            return httpx.Response(204)
        if path == "/connections" and request.method == "POST":
            return httpx.Response(201, json={"id": "conn_6f1c0f0e8a", "authorize_url": "https://github.com/login"})
        if path == "/connections":
            return httpx.Response(200, json=[_connection_payload(created=False)])
        if path.startswith("/connections/"):
            payload = _connection_payload(created=False)
            payload.update({"secret_id": "sec_6f1c0f0e8a", "secret_injections": [], "env": {}})
            return httpx.Response(200, json=payload)
        if path == "/agent-sessions":
            return httpx.Response(200, json={"sessions": []})
        if path == "/audit":
            return httpx.Response(200, json={"entries": [], "next_cursor": None})
        if path == "/toolsets":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "description": "Node.js",
                            "includes": "Node 24",
                            "name": "node",
                            "provides": [],
                            "requires": [],
                        }
                    ]
                },
            )
        if path == "/whoami":
            return httpx.Response(
                200,
                json={
                    "org": "org_2fH7kLmN9pQrSt",
                    "org_name": "Acme Inc.",
                    "email": "jenny@example.com",
                    "role": "owner",
                },
            )
        return httpx.Response(200, json={})

    def run(si: Any) -> object:
        if mode == "sync":
            authorization = si.connections.create(provider="github")
            connections = si.connections.list()
            detail = si.connections.get("conn_6f1c0f0e8a")
            si.connections.delete("conn_6f1c0f0e8a")
            sessions = si.agent_sessions.list()
            si.agent_sessions.delete("01JCK3AAAAAAAAAAAAAAAAAAAA")
            page = si.audit.list(limit=2, action="svm.create")
            toolsets = si.toolsets.list()
            whoami = si.keys.whoami()
            return authorization, connections, detail, sessions, page, toolsets, whoami

        async def go() -> object:
            authorization = await si.connections.create(provider="github")
            connections = await si.connections.list()
            detail = await si.connections.get("conn_6f1c0f0e8a")
            await si.connections.delete("conn_6f1c0f0e8a")
            sessions = await si.agent_sessions.list()
            await si.agent_sessions.delete("01JCK3AAAAAAAAAAAAAAAAAAAA")
            page = await si.audit.list(limit=2, action="svm.create")
            toolsets = await si.toolsets.list()
            whoami = await si.keys.whoami()
            return authorization, connections, detail, sessions, page, toolsets, whoami

        return go()

    authorization, connections, detail, sessions, page, toolsets, whoami = Harness(
        mode, handler, api_key="si_key_test.secret", base_url="https://api.test"
    ).run(run)

    assert authorization.authorize_url == "https://github.com/login"
    assert [connection.provider for connection in connections] == ["github"]
    assert detail.secret_id == "sec_6f1c0f0e8a"  # noqa: S105 - fake value in a contract test
    assert sessions.sessions == []
    assert page.entries == []
    assert [toolset.name for toolset in toolsets.items] == ["node"]
    assert whoami.root.org_name == "Acme Inc."
    assert [(request.method, request.url.path) for request in requests] == [
        ("POST", "/connections"),
        ("GET", "/connections"),
        ("GET", "/connections/conn_6f1c0f0e8a"),
        ("DELETE", "/connections/conn_6f1c0f0e8a"),
        ("GET", "/agent-sessions"),
        ("DELETE", "/agent-sessions/01JCK3AAAAAAAAAAAAAAAAAAAA"),
        ("GET", "/audit"),
        ("GET", "/toolsets"),
        ("GET", "/whoami"),
    ]
    assert json.loads(requests[0].content) == {"provider": "github"}
    assert requests[6].url.params["limit"] == "2"
    assert requests[6].url.params["action"] == "svm.create"


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_access_rules_and_secret_presets(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/secret-injection-presets":
            return httpx.Response(
                200,
                json=[{"id": "github", "service": "GitHub", "env": {}, "rules": []}],
            )
        return httpx.Response(
            200,
            json={
                "rules": [
                    {
                        "from": {"role": "worker"},
                        "to": {},
                        "permissions": ["svms:read"],
                    }
                ]
            },
        )

    def run(si: Any) -> object:
        if mode == "sync":
            got = si.projects.access_rules.get("staging")
            stored = si.projects.access_rules.set(
                "staging",
                rules=[{"from": {"role": "worker"}, "to": {}, "permissions": ["svms:read"]}],
            )
            presets = si.secrets.presets.list()
            return got, stored, presets

        async def go() -> object:
            got = await si.projects.access_rules.get("staging")
            stored = await si.projects.access_rules.set(
                "staging",
                rules=[{"from": {"role": "worker"}, "to": {}, "permissions": ["svms:read"]}],
            )
            presets = await si.secrets.presets.list()
            return got, stored, presets

        return go()

    got, stored, presets = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert got.rules[0].permissions == ["svms:read"]
    assert stored.rules[0].permissions == ["svms:read"]
    assert [preset.service for preset in presets] == ["GitHub"]
    assert [(request.method, request.url.path) for request in requests] == [
        ("GET", "/projects/staging/access-rules"),
        ("PUT", "/projects/staging/access-rules"),
        ("GET", "/secret-injection-presets"),
    ]
    assert json.loads(requests[1].content) == {
        "rules": [{"from": {"role": "worker"}, "to": {}, "permissions": ["svms:read"]}]
    }


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_self_messages(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        if path.endswith("/attachments/0"):
            return httpx.Response(200, content=b"\x89PNGdata")
        if path.endswith("/raw"):
            return httpx.Response(200, content=b"From: sender@example.com")
        if request.method in {"POST", "DELETE"} and path.endswith(("/ack", "/reply")):
            return httpx.Response(204)
        if path == "/svms/self/messages":
            return httpx.Response(200, json={"messages": []})
        if path == "/svms/self":
            detail = svm_payload(ports=[], permissions=[])
            detail["inbox"] = {
                "address": "6f1c0f0e8a@slashinfra.dev",
                "allowed_senders": None,
                "enabled": False,
                "new": 0,
                "telegram": _telegram_status_payload(),
                "wake": True,
                "webhook_url": None,
            }
            return httpx.Response(200, json=detail)
        return httpx.Response(
            200,
            json={
                "id": "01JCK3AAAAAAAAAAAAAAAAAAAA",
                "channel": "email",
                "received_at": 1767225600000,
                "sender": "sender@example.com",
                "sender_name": None,
                "recipients": ["6f1c0f0e8a@slashinfra.dev"],
                "subject": "Nightly backup",
                "tag": None,
                "text": "done",
                "html": None,
                "thread_id": None,
                "in_reply_to": None,
                "attachments": [],
                "auth": {"spf": None, "dkim": None, "dmarc": None},
            },
        )

    def run(si: Any) -> object:
        if mode == "sync":
            listed = si.self.messages.list(all=True, limit=5)
            message = si.self.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA")
            si.self.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA")
            attachment = si.self.messages.attachment("01JCK3AAAAAAAAAAAAAAAAAAAA", 0)
            raw = si.self.messages.raw("01JCK3AAAAAAAAAAAAAAAAAAAA")
            si.self.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", text="on it")
            detail = si.self.get()
            return listed, message, attachment, raw, detail

        async def go() -> object:
            listed = await si.self.messages.list(all=True, limit=5)
            message = await si.self.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA")
            await si.self.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA")
            attachment = await si.self.messages.attachment("01JCK3AAAAAAAAAAAAAAAAAAAA", 0)
            raw = await si.self.messages.raw("01JCK3AAAAAAAAAAAAAAAAAAAA")
            await si.self.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", text="on it")
            detail = await si.self.get()
            return listed, message, attachment, raw, detail

        return go()

    listed, message, attachment, raw, detail = Harness(
        mode, handler, api_key="si_key_test.secret", base_url="https://api.test"
    ).run(run)

    assert listed.messages == []
    assert message.subject == "Nightly backup"
    assert attachment == b"\x89PNGdata"
    assert raw == b"From: sender@example.com"
    assert detail.id == "6f1c0f0e8a"
    assert [(request.method, request.url.path) for request in requests] == [
        ("GET", "/svms/self/messages"),
        ("GET", "/svms/self/messages/01JCK3AAAAAAAAAAAAAAAAAAAA"),
        ("POST", "/svms/self/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/ack"),
        ("GET", "/svms/self/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/attachments/0"),
        ("GET", "/svms/self/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/raw"),
        ("POST", "/svms/self/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/reply"),
        ("GET", "/svms/self"),
    ]
    assert requests[0].url.params["all"] == "true"
    assert requests[0].url.params["limit"] == "5"
    assert json.loads(requests[5].content) == {"text": "on it"}


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_vm_messages(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        if path == "/svms/web":
            return httpx.Response(
                200,
                json=svm_payload(
                    id="web",
                    name="web",
                    host="web.slashinfra.dev",
                    url="https://web.slashinfra.dev/bin/bash",
                ),
            )
        if path.endswith("/attachments/0"):
            return httpx.Response(200, content=b"\x89PNGdata")
        if path.endswith("/raw"):
            return httpx.Response(200, content=b"From: sender@example.com")
        if request.method in {"POST", "DELETE"} and path.endswith(("/ack", "/reply")):
            return httpx.Response(204)
        if path == "/svms/web/messages":
            return httpx.Response(200, json={"messages": []})
        return httpx.Response(
            200,
            json={
                "id": "01JCK3AAAAAAAAAAAAAAAAAAAA",
                "channel": "email",
                "received_at": 1767225600000,
                "sender": "sender@example.com",
                "sender_name": None,
                "recipients": ["web@slashinfra.dev"],
                "subject": "Nightly backup",
                "tag": None,
                "text": "done",
                "html": None,
                "thread_id": None,
                "in_reply_to": None,
                "attachments": [],
                "auth": {"spf": None, "dkim": None, "dmarc": None},
            },
        )

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("web")
            requests.clear()
            listed = vm.messages.list(all=True, limit=5)
            message = vm.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA")
            vm.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA")
            attachment = vm.messages.attachment("01JCK3AAAAAAAAAAAAAAAAAAAA", 0)
            raw = vm.messages.raw("01JCK3AAAAAAAAAAAAAAAAAAAA")
            vm.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", text="on it")
            return listed, message, attachment, raw

        async def go() -> object:
            vm = await si.svms.get("web")
            requests.clear()
            listed = await vm.messages.list(all=True, limit=5)
            message = await vm.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA")
            await vm.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA")
            attachment = await vm.messages.attachment("01JCK3AAAAAAAAAAAAAAAAAAAA", 0)
            raw = await vm.messages.raw("01JCK3AAAAAAAAAAAAAAAAAAAA")
            await vm.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", text="on it")
            return listed, message, attachment, raw

        return go()

    listed, message, attachment, raw = Harness(
        mode, handler, api_key="si_key_test.secret", base_url="https://api.test"
    ).run(run)

    assert listed.messages == []
    assert message.subject == "Nightly backup"
    assert attachment == b"\x89PNGdata"
    assert raw == b"From: sender@example.com"
    assert [(request.method, request.url.path) for request in requests] == [
        ("GET", "/svms/web/messages"),
        ("GET", "/svms/web/messages/01JCK3AAAAAAAAAAAAAAAAAAAA"),
        ("POST", "/svms/web/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/ack"),
        ("GET", "/svms/web/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/attachments/0"),
        ("GET", "/svms/web/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/raw"),
        ("POST", "/svms/web/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/reply"),
    ]
    assert requests[0].url.params["all"] == "true"
    assert requests[0].url.params["limit"] == "5"
    assert json.loads(requests[5].content) == {"text": "on it"}


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_vm_schedules_inbox_messages_sleep_and_port_rotate(mode: str) -> None:  # noqa: PLR0915 - one scenario
    requests: list[httpx.Request] = []

    def handler(  # noqa: PLR0911, PLR0912 - one branch and return per canned route
        request: httpx.Request,
    ) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        if path == "/svms/user-ada":
            return httpx.Response(200, json=svm_payload())
        if path.endswith("/schedules") and request.method == "GET":
            return httpx.Response(200, json=[_schedule_payload()])
        if path.endswith("/schedules") and request.method == "POST":
            return httpx.Response(201, json=_schedule_payload())
        if path.endswith("/runs"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "run_1",
                        "due_ms": 1767225600000,
                        "started_ms": 1767225601000,
                        "status": "started",
                        "job": 7,
                        "detail": None,
                    }
                ],
            )
        if "/schedules/" in path and request.method == "GET":
            return httpx.Response(200, json=_schedule_payload())
        if "/schedules/" in path and request.method == "PATCH":
            updated = _schedule_payload()
            updated["enabled"] = False
            return httpx.Response(200, json=updated)
        if path.endswith("/run"):
            return httpx.Response(
                202,
                json={"run": "01JCK3AAAAAAAAAAAAAAAAAAAA:1795957766661", "due_ms": 1795957766661},
            )
        if "/schedules/" in path:
            return httpx.Response(204)
        if path.endswith("/inbox/telegram/users"):
            return httpx.Response(200, json=_telegram_status_payload())
        if path.endswith("/inbox/telegram/pair"):
            return httpx.Response(200, json={"pair_code": "k3m9q2x7", "expires_ms": 1767229200000})
        if path.endswith("/inbox/telegram") and request.method == "PUT":
            return httpx.Response(200, json={"bot_username": "build_1_bot", "pair_code": "k3m9q2x7"})
        if path.endswith("/inbox/telegram"):
            return httpx.Response(204)
        if path.endswith("/inbox/webhook/rotate"):
            return httpx.Response(200, json=_inbox_payload(issued=True))
        if path.endswith("/inbox") and request.method == "PUT":
            return httpx.Response(200, json=_inbox_payload(issued=True))
        if path.endswith("/inbox"):
            return httpx.Response(200, json=_inbox_payload())
        if path.endswith("/messages"):
            return httpx.Response(201, json={"id": "01JCK3AAAAAAAAAAAAAAAAAAAA"})
        if path.endswith("/sleep"):
            return httpx.Response(200, json={"mode": "timer", "after_s": 1800})
        if path.endswith("/ports/3000/rotate"):
            return httpx.Response(
                200,
                json={
                    "port": 3000,
                    "access": "authenticated",
                    "url": "https://3000-6f1c0f0e8a.slashinfra.dev/?si_access=new",
                },
            )
        return httpx.Response(200, json={})

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            created = vm.schedules.create(
                name="nightly",
                cron="0 3 * * *",
                action={"type": "command", "command": "make backup"},
            )
            listed = vm.schedules.list()
            got = vm.schedules.get("nightly")
            updated = vm.schedules.update("nightly", enabled=False)
            vm.schedules.run("nightly")
            runs = vm.schedules.runs.list("01JCK3AAAAAAAAAAAAAAAAAAAA")
            vm.schedules.delete("nightly")
            inbox = vm.inbox.get()
            issued = vm.inbox.set(enabled=True)
            connected = vm.inbox.telegram.set(bot_token="123456:ABC")  # noqa: S106 - fake value in a contract test
            pair = vm.inbox.telegram.pair()
            users = vm.inbox.telegram.users.set(allowed_users=["123456789"])
            vm.inbox.telegram.delete()
            rotated_inbox = vm.inbox.webhook.rotate()
            sent = vm.messages.send(subject="deploy", text="v1 is live")
            sleep = vm.sleep.set(mode="timer", after_s=1800)
            preview = vm.ports.rotate(3000)
            return (
                created,
                listed,
                got,
                updated,
                runs,
                inbox,
                issued,
                connected,
                pair,
                users,
                rotated_inbox,
                sent,
                sleep,
                preview,
            )

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            created = await vm.schedules.create(
                name="nightly",
                cron="0 3 * * *",
                action={"type": "command", "command": "make backup"},
            )
            listed = await vm.schedules.list()
            got = await vm.schedules.get("nightly")
            updated = await vm.schedules.update("nightly", enabled=False)
            await vm.schedules.run("nightly")
            runs = await vm.schedules.runs.list("01JCK3AAAAAAAAAAAAAAAAAAAA")
            await vm.schedules.delete("nightly")
            inbox = await vm.inbox.get()
            issued = await vm.inbox.set(enabled=True)
            connected = await vm.inbox.telegram.set(bot_token="123456:ABC")  # noqa: S106 - fake value in a contract test
            pair = await vm.inbox.telegram.pair()
            users = await vm.inbox.telegram.users.set(allowed_users=["123456789"])
            await vm.inbox.telegram.delete()
            rotated_inbox = await vm.inbox.webhook.rotate()
            sent = await vm.messages.send(subject="deploy", text="v1 is live")
            sleep = await vm.sleep.set(mode="timer", after_s=1800)
            preview = await vm.ports.rotate(3000)
            return (
                created,
                listed,
                got,
                updated,
                runs,
                inbox,
                issued,
                connected,
                pair,
                users,
                rotated_inbox,
                sent,
                sleep,
                preview,
            )

        return go()

    results = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)
    (
        created,
        listed,
        got,
        updated,
        runs,
        inbox,
        issued,
        connected,
        pair,
        users,
        rotated_inbox,
        sent,
        sleep,
        preview,
    ) = results

    assert created.name == "nightly"
    assert [schedule.name for schedule in listed] == ["nightly"]
    assert got.cron == "0 3 * * *"
    assert updated.enabled is False
    assert [run.status for run in runs] == ["started"]
    assert inbox.telegram.connected is False
    assert issued.webhook_secret == "whsec_test"  # noqa: S105 - fake value in a contract test
    assert connected.bot_username == "build_1_bot"
    assert pair.pair_code == "k3m9q2x7"
    assert users.allowed_users == ["123456789"]
    assert rotated_inbox.webhook_secret == "whsec_test"  # noqa: S105 - fake value in a contract test
    assert sent.id == "01JCK3AAAAAAAAAAAAAAAAAAAA"
    assert sleep.root.mode == "timer"
    assert preview.port == 3000
    assert [(request.method, request.url.path) for request in requests] == [
        ("GET", "/svms/user-ada"),
        ("POST", "/svms/6f1c0f0e8a/schedules"),
        ("GET", "/svms/6f1c0f0e8a/schedules"),
        ("GET", "/svms/6f1c0f0e8a/schedules/nightly"),
        ("PATCH", "/svms/6f1c0f0e8a/schedules/nightly"),
        ("POST", "/svms/6f1c0f0e8a/schedules/nightly/run"),
        ("GET", "/svms/6f1c0f0e8a/schedules/01JCK3AAAAAAAAAAAAAAAAAAAA/runs"),
        ("DELETE", "/svms/6f1c0f0e8a/schedules/nightly"),
        ("GET", "/svms/6f1c0f0e8a/inbox"),
        ("PUT", "/svms/6f1c0f0e8a/inbox"),
        ("PUT", "/svms/6f1c0f0e8a/inbox/telegram"),
        ("POST", "/svms/6f1c0f0e8a/inbox/telegram/pair"),
        ("PUT", "/svms/6f1c0f0e8a/inbox/telegram/users"),
        ("DELETE", "/svms/6f1c0f0e8a/inbox/telegram"),
        ("POST", "/svms/6f1c0f0e8a/inbox/webhook/rotate"),
        ("POST", "/svms/6f1c0f0e8a/messages"),
        ("PUT", "/svms/6f1c0f0e8a/sleep"),
        ("POST", "/svms/6f1c0f0e8a/ports/3000/rotate"),
    ]
    assert json.loads(requests[1].content) == {
        "name": "nightly",
        "cron": "0 3 * * *",
        "action": {"type": "command", "command": "make backup"},
    }
    assert json.loads(requests[16].content) == {"mode": "timer", "after_s": 1800}


def _database_payload(
    *,
    name: str = "app",
    created: bool = False,
    database: str | None = None,
) -> dict[str, object]:
    connection: dict[str, object] = {
        "forward": "postgres://db:5432/app",
        "user": "postgres",
        "wss": "wss://db.slashinfra.dev/",
    }
    if created:
        connection["password"] = "pw-test"  # noqa: S105 - fake value in a contract test
    payload: dict[str, object] = {
        "id": "6f1c0f0e8a",
        "name": name,
        "project": "proj_6f1c0f0e8a",
        "branches": ["main"],
        "connection": connection,
        "rpo": "last checkpoint (<= 60 s or 512 MiB of writes); dev/preview only",
    }
    if database is not None:
        payload["database"] = database
    return payload


def _connection_payload(*, created: bool) -> dict[str, object]:  # noqa: ARG001 - part of the payload helper's call shape
    return {
        "id": "conn_6f1c0f0e8a",
        "provider": "github",
        "account": "acme",
        "status": "active",
        "created_ms": 1767225600000,
    }


def _schedule_payload() -> dict[str, object]:
    return {
        "id": "01JCK3AAAAAAAAAAAAAAAAAAAA",
        "project": "proj_6f1c0f0e8a",
        "name": "nightly",
        "cron": "0 3 * * *",
        "timezone": "UTC",
        "action": {"type": "command", "command": "make backup"},
        "concurrency": "skip",
        "enabled": True,
        "next_at": 1767312000000,
        "created_ms": 1767225600000,
    }


def _telegram_status_payload() -> dict[str, object]:
    return {
        "connected": False,
        "bot_username": None,
        "allowed_users": ["123456789"],
        "pair_code": None,
        "pair_expires_ms": None,
    }


def _inbox_payload(*, issued: bool = False) -> dict[str, object]:
    payload: dict[str, object] = {
        "enabled": True,
        "wake": True,
        "address": "6f1c0f0e8a@slashinfra.dev",
        "allowed_senders": None,
        "webhook_url": None,
        "telegram": _telegram_status_payload(),
    }
    if issued:
        payload["webhook_secret"] = "whsec_test"  # noqa: S105 - fake value in a contract test
    return payload
