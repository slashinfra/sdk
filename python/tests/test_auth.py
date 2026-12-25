from __future__ import annotations

import asyncio
import base64
import inspect
import json
import stat
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest
from conftest import modes_dir, run_modes, svm_payload, whoami_payload

from slashinfra import AsyncSlashinfra, AuthenticationError, Grant, Slashinfra, SlashinfraError

KEY = "si_key_0123456789abcdefgh.0123456789abcdefghijklmnopqrstuvwxyzABCDEFG"
CLIENT_ID = "key_0123456789abcdefgh"
SECRET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFG"  # noqa: S105 - a fixture secret
BASIC = "Basic " + base64.b64encode(f"{CLIENT_ID}:{SECRET}".encode()).decode("ascii")
ORIGIN = "https://6f1c0f0e8a.slashinfra.dev"
ORIGIN2 = "https://bbbbbbbbbb.slashinfra.dev"
MACHINES = "https://slashinfra.dev"
EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"
JWT_BEARER = "urn:ietf:params:oauth:grant-type:jwt-bearer"
ACCESS_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:access_token"  # noqa: S105 - a token type name


class FakeServer:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.api_issued = 0
        self.machines_issued = 0
        self.host_issued = 0
        self.grant_issued = 0

    def handler(self, request: httpx.Request) -> httpx.Response:  # noqa: PLR0911 - fixture routes
        self.requests.append(request)
        path = request.url.path
        if request.method == "GET" and path == "/.well-known/oauth-protected-resource":
            return httpx.Response(
                200,
                json={
                    "resource": f"{request.url.scheme}://{request.url.netloc}",
                    "authorization_servers": ["https://auth.test"],
                    "bearer_methods_supported": ["header"],
                },
            )
        if request.url.host == "auth.test":
            return self._auth(request)
        if request.url.host == "api.test":
            if path == "/whoami":
                return httpx.Response(200, json=whoami_payload())
            if path == "/svms/user-ada":
                return httpx.Response(200, json=svm_payload())
            if path == "/svms/user-two":
                return httpx.Response(
                    200,
                    json=svm_payload(id="bbbbbbbbbb", name="user-two", url=f"{ORIGIN2}/bin/bash"),
                )
        if str(request.url).startswith(ORIGIN) and path == "/home/user/notes.txt":
            return httpx.Response(200, text="hello")
        if str(request.url).startswith(ORIGIN2) and path == "/home/user/notes.txt":
            return httpx.Response(200, text="hello")
        return httpx.Response(404, json={"error": "not_found"})

    def _auth(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path == "/.well-known/oauth-authorization-server":
            return httpx.Response(
                200,
                json={
                    "issuer": "https://auth.test",
                    "token_endpoint": "https://auth.test/oauth2/token",
                    "revocation_endpoint": "https://auth.test/oauth2/revoke",
                },
            )
        if request.method == "POST" and path == "/oauth2/revoke":
            return httpx.Response(200)
        if request.method == "POST" and path == "/oauth2/token":
            form = dict(parse_qsl(request.content.decode()))
            grant = form.get("grant_type", "")
            if grant == "client_credentials":
                if form.get("resource") == MACHINES:
                    self.machines_issued += 1
                    token = f"machines-{self.machines_issued}"
                else:
                    self.api_issued += 1
                    token = f"api-{self.api_issued}"
            elif grant == EXCHANGE:
                if "authorization_details" in form:
                    self.grant_issued += 1
                    token = f"grant-{self.grant_issued}"
                else:
                    self.host_issued += 1
                    token = f"host-{self.host_issued}"
            elif grant == JWT_BEARER:
                token = f"workload-{urlsplit(form.get('resource', '')).netloc}"
            else:
                return httpx.Response(400, json={"error": "unsupported_grant_type"})
            return httpx.Response(
                200,
                json={"access_token": token, "token_type": "Bearer", "expires_in": 900},
            )
        return httpx.Response(404, json={"error": "not_found"})

    def token_requests(self, grant_type: str | None = None) -> list[httpx.Request]:
        found = [
            request
            for request in self.requests
            if request.url.host == "auth.test" and request.url.path == "/oauth2/token"
        ]
        if grant_type is not None:
            found = [
                request
                for request in found
                if dict(parse_qsl(request.content.decode())).get("grant_type") == grant_type
            ]
        return found


def form_of(request: httpx.Request) -> list[tuple[str, str]]:
    return parse_qsl(request.content.decode(), keep_blank_values=True)


def machines_requests(server: FakeServer) -> list[httpx.Request]:
    return [
        request
        for request in server.token_requests("client_credentials")
        if dict(form_of(request)).get("resource") == MACHINES
    ]


def run_client(
    mode: str,
    server: FakeServer,
    fn: Callable[[Any], object],
    *,
    api_key: str | None = KEY,
    base_url: str = "https://api.test",
) -> Any:
    if mode == "sync":
        with Slashinfra(
            api_key=api_key,
            base_url=base_url,
            http_client=httpx.Client(transport=httpx.MockTransport(server.handler)),
        ) as si:
            result = fn(si)
            if inspect.isawaitable(result):
                raise TypeError("the sync client returned an awaitable")  # noqa: TRY003 - test harness
            if isinstance(result, Iterator):
                result = list(result)
            return result

    async def go() -> object:
        async with AsyncSlashinfra(
            api_key=api_key,
            base_url=base_url,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(server.handler)),
        ) as si:
            result = fn(si)
            if inspect.isawaitable(result):
                result = await result
            if isinstance(result, Iterator):
                result = list(result)
            return result

    return asyncio.run(go())


def case_discovery_client_credentials_and_renewal_once_below_sixty_seconds(
    mode: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = 1_800_000_000.0
    now = [base]
    monkeypatch.setattr(time, "time", lambda: now[0])
    server = FakeServer()

    def run(si: Any) -> object:
        if mode == "sync":
            si.whoami()
            now[0] = base + 839.0
            si.whoami()
            now[0] = base + 840.001
            si.whoami()
            si.whoami()
            return None

        async def go() -> object:
            await si.whoami()
            now[0] = base + 839.0
            await si.whoami()
            now[0] = base + 840.001
            await asyncio.gather(si.whoami(), si.whoami())
            return None

        return go()

    run_client(mode, server, run)

    discovery = server.requests[:2]
    assert [(request.method, str(request.url)) for request in discovery] == [
        ("GET", "https://api.test/.well-known/oauth-protected-resource"),
        ("GET", "https://auth.test/.well-known/oauth-authorization-server"),
    ]
    tokens = server.token_requests("client_credentials")
    assert len(tokens) == 2
    assert tokens[0].headers["Authorization"] == BASIC
    assert form_of(tokens[0]) == [
        ("grant_type", "client_credentials"),
        ("resource", "https://api.test"),
    ]
    api_requests = [request for request in server.requests if str(request.url) == "https://api.test/whoami"]
    assert [request.headers["Authorization"] for request in api_requests] == [
        "Bearer api-1",
        "Bearer api-1",
        "Bearer api-2",
        "Bearer api-2",
    ]


def case_old_api_key_is_refused_before_any_request(mode: str) -> None:
    server = FakeServer()
    with pytest.raises(AuthenticationError) as raised:
        run_client(mode, server, lambda si: si.whoami(), api_key="si_legacykey")
    assert raised.value.code == "old_api_key"
    assert raised.value.fix == "Create a new key at https://console.slashinfra.com/keys and set SI_API_KEY to it."
    assert server.requests == []


def case_machines_token_is_cached_across_two_calls(mode: str) -> None:
    server = FakeServer()

    def run(si: Any) -> object:
        def use(vm: Any) -> object:
            return vm.files.read("/home/user/notes.txt"), vm.files.read("/home/user/notes.txt")

        if mode == "sync":
            return use(si.svms.get("user-ada"))

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return (
                await vm.files.read("/home/user/notes.txt"),
                await vm.files.read("/home/user/notes.txt"),
            )

        return go()

    assert run_client(mode, server, run) == ("hello", "hello")
    machines = machines_requests(server)
    assert len(machines) == 1
    assert machines[0].headers["Authorization"] == BASIC
    assert form_of(machines[0]) == [
        ("grant_type", "client_credentials"),
        ("resource", MACHINES),
    ]
    assert server.token_requests(EXCHANGE) == []
    host_requests = [request for request in server.requests if str(request.url).startswith(ORIGIN)]
    assert [request.headers["Authorization"] for request in host_requests] == [
        "Bearer machines-1",
        "Bearer machines-1",
    ]


def case_grant_create_shape_invalid_ttl_and_revoke(mode: str) -> None:
    server = FakeServer()

    def run(si: Any) -> object:
        def use(vm: Any) -> object:
            before = int(time.time() * 1000)
            grant = vm.grants.create(
                methods=["GET", "POST"],
                paths=["/home/user/**"],
                args=["--release"],
                ttl=300,
            )
            terminal = vm.grants.terminal(ttl=900)
            vm.grants.create(methods=["GET"], paths=["/home/user/**"])
            vm.grants.revoke(grant)
            return grant, terminal, before

        if mode == "sync":
            return use(si.svms.get("user-ada"))

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            before = int(time.time() * 1000)
            grant = await vm.grants.create(
                methods=["GET", "POST"],
                paths=["/home/user/**"],
                args=["--release"],
                ttl=300,
            )
            terminal = await vm.grants.terminal(ttl=900)
            await vm.grants.create(methods=["GET"], paths=["/home/user/**"])
            await vm.grants.revoke(grant)
            return grant, terminal, before

        return go()

    def run_with_invalid(si: Any) -> object:
        def invalid_on(vm: Any) -> object:
            before_invalid = len(server.requests)
            try:
                vm.grants.create(methods=["GET"], paths=["/home/user/**"], ttl=901)
            except SlashinfraError as error:
                return ("invalid", error, len(server.requests) - before_invalid)
            raise AssertionError("ttl 901 was accepted")  # noqa: TRY003 - test harness

        if mode == "sync":
            return invalid_on(si.svms.get("user-ada"))

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            before_invalid = len(server.requests)
            try:
                await vm.grants.create(methods=["GET"], paths=["/home/user/**"], ttl=901)
            except SlashinfraError as error:
                return ("invalid", error, len(server.requests) - before_invalid)
            raise AssertionError("ttl 901 was accepted")  # noqa: TRY003 - test harness

        return go()

    grant, terminal, before = run_client(mode, server, run)
    assert isinstance(grant, Grant)
    assert grant.url == f"{ORIGIN}/?si_access=grant-1"
    assert grant.token == "grant-1"  # noqa: S105 - a fixture token
    assert before + 900_000 - 5 <= grant.expires_at <= int(time.time() * 1000) + 900_000 + 5
    assert terminal.token == "grant-2"  # noqa: S105 - a fixture token

    grant_exchanges = [
        request for request in server.token_requests(EXCHANGE) if "authorization_details" in dict(form_of(request))
    ]
    assert [dict(form_of(request)).get("ttl_s") for request in grant_exchanges] == ["300", "900", None]
    first = grant_exchanges[0]
    assert first.headers["Authorization"] == BASIC
    details = json.dumps(
        [
            {
                "type": "si_svm",
                "locations": [ORIGIN],
                "actions": ["GET", "POST"],
                "paths": ["/home/user/**"],
                "args": ["--release"],
            }
        ],
        separators=(",", ":"),
    )
    assert form_of(first) == [
        ("grant_type", EXCHANGE),
        ("subject_token", "api-1"),
        ("subject_token_type", ACCESS_TOKEN_TYPE),
        ("resource", ORIGIN),
        ("authorization_details", details),
        ("ttl_s", "300"),
    ]
    assert json.loads(dict(form_of(grant_exchanges[1]))["authorization_details"]) == [
        {"type": "si_svm", "locations": [ORIGIN], "actions": ["GET"], "paths": ["/bin/terminal"]}
    ]

    revoke = server.requests[-1]
    assert revoke.method == "POST"
    assert str(revoke.url) == "https://auth.test/oauth2/revoke"
    assert revoke.headers["Authorization"] == BASIC
    assert form_of(revoke) == [("token", "grant-1"), ("token_type_hint", "access_token")]

    kind, error, during = run_client(mode, server, run_with_invalid)
    assert kind == "invalid"
    assert (error.code, error.summary) == ("invalid_ttl", "A grant lives at most 15 minutes.")
    assert during == 0  # no token or exchange request before invalid_ttl


def case_workload_identity_program_jwt_bearer_grant(mode: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("SI_API_KEY", raising=False)
    identity = tmp_path / "si-identity"
    log = tmp_path / "args.txt"
    identity.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$SI_TEST_IDENTITY_LOG"\nprintf "workload-assertion\\n"\n')
    identity.chmod(identity.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("SI_TEST_SVM_IDENTITY_PATH", str(identity))
    monkeypatch.setenv("SI_TEST_IDENTITY_LOG", str(log))
    server = FakeServer()

    def run(si: Any) -> object:
        def use(vm: Any) -> object:
            return vm.files.read("/home/user/notes.txt")

        if mode == "sync":
            si.whoami()
            return use(si.svms.get("user-ada"))

        async def go() -> object:
            await si.whoami()
            vm = await si.svms.get("user-ada")
            return await vm.files.read("/home/user/notes.txt")

        return go()

    assert run_client(mode, server, run, api_key=None) == "hello"
    jwt_requests = server.token_requests(JWT_BEARER)
    assert len(jwt_requests) == 2
    assert jwt_requests[0].headers.get("Authorization") is None
    assert form_of(jwt_requests[0]) == [
        ("grant_type", JWT_BEARER),
        ("client_id", "svm"),
        ("assertion", "workload-assertion"),
        ("resource", "https://api.test"),
    ]
    assert dict(form_of(jwt_requests[1]))["resource"] == MACHINES
    assert log.read_text().splitlines() == ["--audience", "https://auth.test/oauth2/token"]
    api_request = next(request for request in server.requests if str(request.url) == "https://api.test/whoami")
    assert api_request.headers["Authorization"] == "Bearer workload-api.test"
    host_request = next(request for request in server.requests if str(request.url) == f"{ORIGIN}/home/user/notes.txt")
    assert host_request.headers["Authorization"] == "Bearer workload-slashinfra.dev"


def case_workload_identity_refuses_a_narrowed_grant(mode: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("SI_API_KEY", raising=False)
    identity = tmp_path / "si-identity"
    identity.write_text('#!/bin/sh\nprintf "workload-assertion\\n"\n')
    identity.chmod(identity.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("SI_TEST_SVM_IDENTITY_PATH", str(identity))
    server = FakeServer()

    def run(si: Any) -> object:
        def refused_on(vm: Any) -> object:
            before = len(server.token_requests(JWT_BEARER))
            try:
                vm.grants.create(methods=["GET"], paths=["/home/user/**"])
            except SlashinfraError as error:
                return (error.code, len(server.token_requests(JWT_BEARER)) - before)
            raise AssertionError("a narrowed grant was issued under the workload identity")  # noqa: TRY003 - test harness

        if mode == "sync":
            return refused_on(si.svms.get("user-ada"))

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            before = len(server.token_requests(JWT_BEARER))
            try:
                await vm.grants.create(methods=["GET"], paths=["/home/user/**"])
            except SlashinfraError as error:
                return (error.code, len(server.token_requests(JWT_BEARER)) - before)
            raise AssertionError("a narrowed grant was issued under the workload identity")  # noqa: TRY003 - test harness

        return go()

    assert run_client(mode, server, run, api_key=None) == ("grant_needs_api_key", 0)


def case_first_exec_on_a_second_svm_makes_no_auth_request(mode: str) -> None:
    server = FakeServer()

    def run(si: Any) -> object:
        if mode == "sync":
            return (
                si.svms.get("user-ada").files.read("/home/user/notes.txt"),
                si.svms.get("user-two").files.read("/home/user/notes.txt"),
            )

        async def go() -> object:
            first = await si.svms.get("user-ada")
            second = await si.svms.get("user-two")
            return (
                await first.files.read("/home/user/notes.txt"),
                await second.files.read("/home/user/notes.txt"),
            )

        return go()

    assert run_client(mode, server, run) == ("hello", "hello")
    machines = machines_requests(server)
    assert len(machines) == 1
    host_requests = [
        request
        for request in server.requests
        if str(request.url).startswith((ORIGIN, ORIGIN2)) and request.url.path == "/home/user/notes.txt"
    ]
    assert {request.headers["Authorization"] for request in host_requests} == {"Bearer machines-1"}


def case_twenty_parallel_first_execs_make_one_auth_request(mode: str) -> None:
    server = FakeServer()
    count = 20

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            with ThreadPoolExecutor(max_workers=count) as pool:
                return list(pool.map(lambda _index: vm.files.read("/home/user/notes.txt"), range(count)))

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await asyncio.gather(*(vm.files.read("/home/user/notes.txt") for _ in range(count)))

        return go()

    assert run_client(mode, server, run) == ["hello"] * count
    machines = machines_requests(server)
    assert len(machines) == 1


def case_port_host_does_not_get_the_machines_token(mode: str) -> None:
    server = FakeServer()
    port_origin = "https://3000-6f1c0f0e8a.slashinfra.dev"

    def run(si: Any) -> object:
        if mode == "sync":
            return si._auth.host_token(port_origin)

        async def go() -> object:
            return await si._auth.host_token(port_origin)

        return go()

    assert run_client(mode, server, run) == "host-1"
    assert machines_requests(server) == []
    exchanges = server.token_requests(EXCHANGE)
    assert len(exchanges) == 1
    assert dict(form_of(exchanges[0]))["resource"] == port_origin


def case_machines_token_is_refreshed_once_after_401_invalid_token(mode: str) -> None:
    server = FakeServer()
    host_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal host_calls
        if request.url.host == "6f1c0f0e8a.slashinfra.dev" and request.url.path == "/home/user/notes.txt":
            host_calls += 1
            if host_calls == 1:
                return httpx.Response(401, headers={"www-authenticate": 'Bearer error="invalid_token"'})
        return server.handler(request)

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").files.read("/home/user/notes.txt")

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.files.read("/home/user/notes.txt")

        return go()

    if mode == "sync":
        with Slashinfra(
            api_key=KEY,
            base_url="https://api.test",
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        ) as si:
            assert run(si) == "hello"
    else:

        async def go_client() -> object:
            async with AsyncSlashinfra(
                api_key=KEY,
                base_url="https://api.test",
                http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
            ) as si:
                return await run(si)  # ty: ignore[invalid-await]

        assert asyncio.run(go_client()) == "hello"
    assert host_calls == 2
    machines = machines_requests(server)
    assert len(machines) == 2
    host_requests = [request for request in server.requests if str(request.url).startswith(ORIGIN)]
    assert host_requests[-1].headers["Authorization"] == "Bearer machines-2"


def test_auth(monkeypatch, tmp_path) -> None:
    run_modes(monkeypatch, case_discovery_client_credentials_and_renewal_once_below_sixty_seconds)
    run_modes(monkeypatch, case_old_api_key_is_refused_before_any_request)
    run_modes(monkeypatch, case_machines_token_is_cached_across_two_calls)
    run_modes(monkeypatch, case_grant_create_shape_invalid_ttl_and_revoke)
    modes_dir(
        monkeypatch,
        tmp_path,
        "test_workload_identity_program_jwt_bearer_grant",
        case_workload_identity_program_jwt_bearer_grant,
    )
    modes_dir(
        monkeypatch,
        tmp_path,
        "test_workload_identity_refuses_a_narrowed_grant",
        case_workload_identity_refuses_a_narrowed_grant,
    )
    run_modes(monkeypatch, case_first_exec_on_a_second_svm_makes_no_auth_request)
    run_modes(monkeypatch, case_twenty_parallel_first_execs_make_one_auth_request)
    run_modes(monkeypatch, case_port_host_does_not_get_the_machines_token)
    run_modes(monkeypatch, case_machines_token_is_refreshed_once_after_401_invalid_token)
