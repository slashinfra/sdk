import asyncio
import base64
import hashlib
import json
import time
from typing import Any

import httpx
import pytest
from conftest import Harness, oauth_handler, run_modes, sse_response, step, svm_payload

from slashinfra import AsyncSlashinfra, AsyncSvm, NotFoundError, SlashinfraError, SvmData

VIEW: dict[str, object] = {
    "name": "dev",
    "command": ["claude"],
    "state": "running",
    "exit_code": None,
    "labels": {"team": "core"},
    "created_ms": 1767225600000,
}


def _exec(stdout: str = "", *, stderr: str = "", exit_code: int = 0) -> httpx.Response:
    events: list[tuple[str, str]] = []
    if stdout:
        events.append(("stdout", json.dumps(stdout)))
    if stderr:
        events.append(("stderr", json.dumps(stderr)))
    events.append(("exit", json.dumps({"code": exit_code, "timed_out": False})))
    return sse_response(events)


def _args(request: httpx.Request) -> list[str]:
    return request.url.params.get_list("arg")


def case_terminals_create_list_get_and_drive(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        action = _args(request)[0]
        if action == "new":
            return _exec('{"name": "dev"}\n')
        if action == "get":
            return _exec(json.dumps(VIEW))
        if action == "ls":
            return _exec(json.dumps([VIEW]))
        if action == "read":
            return _exec("screen text\n")
        return _exec("")

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            terminal = vm.terminals.create(
                name="dev", command=["claude"], cwd="/home/user/app", labels={"team": "core"}
            )
            listed = vm.terminals.list(label={"team": "core"})
            got = vm.terminals.get("dev")
            screen = got.read(lines=50)
            got.send("npm test")
            got.keys(["ctrl+c"])
            got.wait(output="ready", timeout=60.2)
            got.kill()
            got.remove()
            return terminal, listed, screen

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            terminal = await vm.terminals.create(
                name="dev", command=["claude"], cwd="/home/user/app", labels={"team": "core"}
            )
            listed = await vm.terminals.list(label={"team": "core"})
            got = await vm.terminals.get("dev")
            screen = await got.read(lines=50)
            await got.send("npm test")
            await got.keys(["ctrl+c"])
            await got.wait(output="ready", timeout=60.2)
            await got.kill()
            await got.remove()
            return terminal, listed, screen

        return go()

    terminal, listed, screen = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        run
    )

    assert terminal.name == "dev"
    assert terminal.info.state == "running"
    assert terminal.info.command == ["claude"]
    assert terminal.info.exit_code is None
    assert listed[0].created_ms == 1767225600000
    assert screen == "screen text\n"
    assert [_args(request) for request in requests] == [
        ["new", "--name", "dev", "--cwd", "/home/user/app", "--label", "team=core", "--", "claude"],
        ["get", "dev", "--json"],
        ["ls", "--label", "team=core", "--json"],
        ["get", "dev", "--json"],
        ["read", "dev", "--lines", "50"],
        ["send", "dev", "npm test"],
        ["keys", "dev", "ctrl+c"],
        ["wait", "dev", "--output", "ready", "--timeout", "61"],
        ["kill", "dev"],
        ["rm", "dev"],
    ]
    assert all(request.url.path == "/usr/local/bin/terminal" for request in requests)


def case_terminals_create_string_command_uses_bash_c(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        if _args(request)[0] == "new":
            return _exec('{"name": "t3"}\n')
        return _exec(json.dumps({**VIEW, "name": "t3", "command": ["/bin/bash", "-c", "npm run dev"]}))

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").terminals.create(command="npm run dev")

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.terminals.create(command="npm run dev")

        return go()

    terminal = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert terminal.name == "t3"
    assert _args(requests[0]) == ["new", "--", "/bin/bash", "-c", "npm run dev"]


def case_terminals_not_found_and_failure(mode: str) -> None:
    def handler_missing(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return _exec(stderr="terminal: no terminal gone\n", exit_code=3)

    def run_missing(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").terminals.get("gone")

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.terminals.get("gone")

        return go()

    with pytest.raises(NotFoundError):
        Harness(mode, handler_missing, api_key="si_key_test.secret", base_url="https://api.test").run(run_missing)

    def handler_failing(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return _exec(stderr="terminal: name taken\n", exit_code=1)

    def run_failing(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").terminals.create(name="dev", command=["claude"])

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.terminals.create(name="dev", command=["claude"])

        return go()

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler_failing, api_key="si_key_test.secret", base_url="https://api.test").run(run_failing)

    assert raised.value.code == "terminal_failed"
    assert raised.value.summary == "terminal: name taken"


def case_grants_terminal_mints_get_only_grant(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=svm_payload())

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            before = int(time.time() * 1000)
            grant = vm.grants.terminal(ttl=900)
            return grant, before

        async def go() -> object:
            before = int(time.time() * 1000)
            vm = await si.svms.get("user-ada")
            return await vm.grants.terminal(ttl=900), before

        return go()

    grant, before = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert grant.url == "https://6f1c0f0e8a.slashinfra.dev/?si_access=si_test"
    assert grant.token == "si_test"  # noqa: S105 - a fixture token
    assert before + 900_000 - 5 <= grant.expires_at <= int(time.time() * 1000) + 900_000 + 5
    assert [request.url.path for request in requests] == ["/svms/user-ada"]


def _server_frame(opcode: int, payload: bytes) -> bytes:
    head = bytes([0x80 | opcode])
    if len(payload) < 126:
        head += bytes([len(payload)])
    elif len(payload) < 65_536:
        head += bytes([126]) + len(payload).to_bytes(2, "big")
    else:
        head += bytes([127]) + len(payload).to_bytes(8, "big")
    return head + payload


async def _read_client_frame(
    reader: asyncio.StreamReader,
) -> tuple[int, bytes] | None:
    try:
        head = await reader.readexactly(2)
    except asyncio.IncompleteReadError:
        return None
    opcode = head[0] & 0x0F
    masked = bool(head[1] & 0x80)
    length = head[1] & 0x7F
    if length == 126:
        length = int.from_bytes(await reader.readexactly(2), "big")
    elif length == 127:
        length = int.from_bytes(await reader.readexactly(8), "big")
    mask_key = await reader.readexactly(4) if masked else None
    payload = await reader.readexactly(length) if length else b""
    if mask_key is not None:
        payload = bytes(byte ^ mask_key[index % 4] for index, byte in enumerate(payload))
    return opcode, payload


def case_async_attach_streams_bytes_against_a_local_server() -> None:
    async def scenario() -> tuple[dict[str, Any], bytes]:
        received: dict[str, Any] = {"frames": []}
        done = asyncio.Event()

        async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            head = await reader.readuntil(b"\r\n\r\n")
            received["head"] = head.decode()
            key = ""
            for line in head.decode().split("\r\n"):
                if line.lower().startswith("sec-websocket-key:"):
                    key = line.split(":", 1)[1].strip()
            accept = base64.b64encode(
                hashlib.sha1(  # noqa: S324 - the WebSocket handshake uses SHA-1 by protocol
                    (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()
                ).digest()
            ).decode()
            writer.write(
                (
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n"
                    "\r\n"
                ).encode()
            )
            writer.write(_server_frame(2, b"hi"))
            await writer.drain()
            while True:
                frame = await _read_client_frame(reader)
                if frame is None:
                    break
                received["frames"].append(frame)
                if frame[0] == 8:
                    break
            done.set()
            writer.close()

        server = await asyncio.start_server(handle, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        asi = AsyncSlashinfra(
            api_key="si_key_test.secret",
            base_url="https://api.test",
            http_client=httpx.AsyncClient(
                transport=httpx.MockTransport(oauth_handler(lambda _request: httpx.Response(200, json={})))
            ),
        )
        data = SvmData.model_validate(svm_payload(url=f"http://127.0.0.1:{port}/bin/bash"))
        vm = AsyncSvm(asi, data)
        try:
            async with vm.terminals.attach("dev") as stream:
                stream.write("ls\r")
                stream.resize(120, 40)
                iterator = stream.__aiter__()
                first = await anext(iterator)
            await asyncio.wait_for(done.wait(), timeout=5)
            return received, first
        finally:
            server.close()
            await server.wait_closed()
            await asi.close()

    received, first = asyncio.run(scenario())

    assert first == b"hi"
    assert "GET /bin/terminal?name=dev HTTP/1.1" in received["head"]
    assert "Authorization: Bearer si_test" in received["head"]
    frames = received["frames"]
    assert (2, b"ls\r") in frames
    assert (1, b'{"cols": 120, "rows": 40}') in frames
    assert frames[-1][0] == 8


def case_async_attach_refuses_a_dead_server() -> None:
    async def scenario() -> None:
        async def noop(_reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            writer.close()

        server = await asyncio.start_server(noop, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        server.close()
        await server.wait_closed()
        asi = AsyncSlashinfra(
            api_key="si_key_test.secret",
            base_url="https://api.test",
            http_client=httpx.AsyncClient(
                transport=httpx.MockTransport(oauth_handler(lambda _request: httpx.Response(200, json={})))
            ),
        )
        data = SvmData.model_validate(svm_payload(url=f"http://127.0.0.1:{port}/bin/bash"))
        vm = AsyncSvm(asi, data)
        try:
            async with vm.terminals.attach("dev") as stream:
                await anext(stream.__aiter__())
        finally:
            await asi.close()

    with pytest.raises(SlashinfraError) as raised:
        asyncio.run(scenario())

    assert raised.value.code == "network_error"


def test_terminals(monkeypatch) -> None:
    run_modes(monkeypatch, case_terminals_create_list_get_and_drive)
    run_modes(monkeypatch, case_terminals_create_string_command_uses_bash_c)
    run_modes(monkeypatch, case_terminals_not_found_and_failure)
    run_modes(monkeypatch, case_grants_terminal_mints_get_only_grant)
    step(
        "test_async_attach_streams_bytes_against_a_local_server",
        case_async_attach_streams_bytes_against_a_local_server,
    )
    step(case_async_attach_refuses_a_dead_server.__name__, case_async_attach_refuses_a_dead_server)
