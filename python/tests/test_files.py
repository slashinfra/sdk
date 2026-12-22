import io
from typing import Any

import httpx
import pytest
from conftest import ChunkStream, Harness, run_modes, svm_payload, with_svm

from slashinfra import PreconditionFailedError, SlashinfraError


def handler_for(requests: list[httpx.Request], response: httpx.Response) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        return response

    return httpx.MockTransport(handler)


def case_read_read_bytes_and_get(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        return httpx.Response(
            200,
            content=b"print('hi')\n",
            headers={"etag": 'W/"1-11-1"', "content-type": "text/x-python"},
        )

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            file = vm.files.get("/home/user/app.py")
            return file, vm.files.read("/home/user/app.py"), vm.files.read_bytes("/home/user/app.py")

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            file = await vm.files.get("/home/user/app.py")
            return (
                file,
                await vm.files.read("/home/user/app.py"),
                await vm.files.read_bytes("/home/user/app.py"),
            )

        return go()

    file, text, raw = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert text == "print('hi')\n"
    assert raw == b"print('hi')\n"
    assert (file.path, file.etag, file.content_type) == ("/home/user/app.py", 'W/"1-11-1"', "text/x-python")
    assert requests[0].url.path == "/home/user/app.py"
    assert requests[0].headers.get("Accept") == "*/*"


def case_write_sends_bytes_and_conditionals(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        return httpx.Response(201)

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            vm.files.write("/home/user/app.py", "print('hi')\n", if_none_match="*")
            vm.files.write("/home/user/app.py", b"\x00\x01", if_match='W/"1-11-1"')
            vm.files.write("/home/user/app.py", io.BytesIO(b"io"))
            return None

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            await vm.files.write("/home/user/app.py", "print('hi')\n", if_none_match="*")
            await vm.files.write("/home/user/app.py", b"\x00\x01", if_match='W/"1-11-1"')
            await vm.files.write("/home/user/app.py", io.BytesIO(b"io"))
            return None

        return go()

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert requests[0].method == "PUT"
    assert requests[0].content == b"print('hi')\n"
    assert requests[0].headers["If-None-Match"] == "*"
    assert requests[1].content == b"\x00\x01"
    assert requests[1].headers["If-Match"] == 'W/"1-11-1"'
    assert requests[2].content == b"io"


def case_write_412_is_precondition_failed(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return httpx.Response(
            412,
            headers={"x-si-error": "precondition_failed"},
            text="the file changed (precondition_failed)\n",
        )

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            vm.files.write("/home/user/app.py", "x", if_match='W/"old"')
            return None

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            await vm.files.write("/home/user/app.py", "x", if_match='W/"old"')
            return None

        return go()

    with pytest.raises(PreconditionFailedError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (raised.value.status, raised.value.code) == (412, "precondition_failed")


def case_list_asks_for_json_and_parses_entries(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        return httpx.Response(
            200,
            json=[
                {"name": "app.py", "type": "file", "size": 11, "mode": 420, "mtime": 1720000000},
                {"name": "out", "type": "dir", "size": 4096, "mode": 493, "mtime": 1720000001},
            ],
        )

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.files.list("/home/user"))

    entries = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert [(entry.name, entry.type, entry.size) for entry in entries] == [
        ("app.py", "file", 11),
        ("out", "dir", 4096),
    ]
    assert requests[0].headers["Accept"] == "application/json"


def case_watch_streams_events(mode: str) -> None:
    chunks = [
        b'data: {"path":"/home/user/out/a.txt","kind":"cre',
        b'ated"}\n\ndata: {"path":"/home/user/out/a.txt","kind":"modified"}\n\n',
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=ChunkStream(chunks))

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.files.watch("/home/user/out"))

    events = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert [(event.path, event.kind) for event in events] == [
        ("/home/user/out/a.txt", "created"),
        ("/home/user/out/a.txt", "modified"),
    ]


def case_read_error_uses_the_svm_error_header(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return httpx.Response(404, headers={"x-si-error": "not_found"}, text="svm: missing (not_found)\n")

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.files.read("/home/user/missing"))

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert raised.value.code == "not_found"


def test_files(monkeypatch) -> None:
    run_modes(monkeypatch, case_read_read_bytes_and_get)
    run_modes(monkeypatch, case_write_sends_bytes_and_conditionals)
    run_modes(monkeypatch, case_write_412_is_precondition_failed)
    run_modes(monkeypatch, case_list_asks_for_json_and_parses_entries)
    run_modes(monkeypatch, case_watch_streams_events)
    run_modes(monkeypatch, case_read_error_uses_the_svm_error_header)
