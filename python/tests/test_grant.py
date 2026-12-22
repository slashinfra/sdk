from __future__ import annotations

import asyncio
import inspect
from collections.abc import AsyncIterable, Callable, Iterator
from typing import Any

import httpx
import pytest
from conftest import run_modes, sse_response

from slashinfra import PermissionDeniedError
from slashinfra.grant import AsyncSvm, Svm

GRANT = "https://6f1c0f0e8a.slashinfra.dev/?si_access=jwt.token"
ORIGIN = "https://6f1c0f0e8a.slashinfra.dev"

JOB_LIST = (
    "JOB\tSTATE\tCODE\tPID\tCPU_S\tMEM_MIB\tSTARTED\tCOMMAND\n"
    "3\texited\t0\t-\t0.12\t12.3\t2026-12-10T10:00:00Z\tnpm run build\n"
    "4\trunning\t-\t123\t0.01\t5.0\t2026-12-10T10:01:00Z\tsleep 60\n"
)


def run(mode: str, handler: Callable[[httpx.Request], httpx.Response], fn: Callable[[Any], object]) -> Any:
    transport = httpx.MockTransport(handler)
    if mode == "sync":
        http = httpx.Client(transport=transport)
        try:
            with Svm.from_grant(GRANT, http_client=http) as vm:
                result = fn(vm)
                if inspect.isawaitable(result):
                    raise TypeError("the sync grant handle returned an awaitable")  # noqa: TRY003 - test fixture
                if isinstance(result, Iterator):
                    result = list(result)
                return result
        finally:
            http.close()

    async def go() -> object:
        http = httpx.AsyncClient(transport=transport)
        try:
            async with AsyncSvm.from_grant(GRANT, http_client=http) as vm:
                result = fn(vm)
                if inspect.isawaitable(result):
                    result = await result
                if isinstance(result, AsyncIterable):
                    return [item async for item in result]
                if isinstance(result, Iterator):
                    return list(result)
                return result
        finally:
            await http.aclose()

    return asyncio.run(go())


def check_refusals(cls: Any, http: Any) -> None:
    with pytest.raises(ValueError, match="si_access"):
        cls.from_grant(f"{ORIGIN}/", http_client=http)
    with pytest.raises(ValueError, match="si_"):
        cls.from_grant(f"{ORIGIN}/?si_access=si_live_key", http_client=http)
    with pytest.raises(ValueError, match="grant URL"):
        cls.from_grant("not a url", http_client=http)


def assert_grant_request(request: httpx.Request) -> None:
    assert request.headers["X-Si-Authorization"] == "Bearer jwt.token"
    assert "Authorization" not in request.headers
    assert request.url.params.get("si_access") is None


def case_from_grant_parses_the_origin_and_refuses_bad_urls(mode: str) -> None:
    cls: Any = Svm if mode == "sync" else AsyncSvm
    if mode == "sync":
        http: Any = httpx.Client(transport=httpx.MockTransport(lambda _request: httpx.Response(200)))
        try:
            with cls.from_grant(f"{ORIGIN}/path?si_access=jwt.token", http_client=http) as vm:
                assert vm.url == ORIGIN
            check_refusals(cls, http)
        finally:
            http.close()
        return

    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda _request: httpx.Response(200)))

    async def go() -> None:
        try:
            async with cls.from_grant(f"{ORIGIN}/path?si_access=jwt.token", http_client=http) as vm:
                assert vm.url == ORIGIN
            check_refusals(cls, http)
        finally:
            await http.aclose()

    asyncio.run(go())


def case_exec_sends_the_grant_header_and_a_clean_url(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return sse_response([("stdout", '"hi\\n"'), ("exit", '{"code":0,"timed_out":false}')])

    result = run(mode, handler, lambda vm: vm.exec("echo hi"))

    assert (result.exit_code, result.stdout, result.stderr, result.timed_out) == (0, "hi\n", "", False)
    assert str(requests[0].url) == f"{ORIGIN}/bin/bash?arg=-c&arg=echo+hi"
    assert requests[0].method == "POST"
    assert_grant_request(requests[0])


def case_file_read_uses_the_same_grant_transport(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text="hello")

    content = run(mode, handler, lambda vm: vm.files.read("/home/user/notes.txt"))

    assert content == "hello"
    assert str(requests[0].url) == f"{ORIGIN}/home/user/notes.txt"
    assert requests[0].method == "GET"
    assert_grant_request(requests[0])


def case_jobs_start_and_list_use_the_same_grant_transport(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.params.get_list("arg") == ["-q"]:
            return httpx.Response(200, text="7\n", headers={"location": "/var/log/jobs/7.log"})
        return httpx.Response(200, text=JOB_LIST)

    def call(vm: Any) -> object:
        if mode == "sync":
            job = vm.jobs.start("npm run build")
            return job.id, [(row.id, row.state) for row in vm.jobs.list()]

        async def go() -> object:
            job = await vm.jobs.start("npm run build")
            return job.id, [(row.id, row.state) for row in await vm.jobs.list()]

        return go()

    job_id, rows = run(mode, handler, call)

    assert job_id == 7
    assert rows == [(3, "exited"), (4, "running")]
    assert str(requests[0].url) == f"{ORIGIN}/usr/bin/job?arg=-q"
    assert requests[0].content == b"npm run build"
    assert_grant_request(requests[0])
    assert str(requests[1].url) == f"{ORIGIN}/usr/bin/job?arg=ls"
    assert_grant_request(requests[1])


def case_a_403_maps_to_permission_denied(mode: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            headers={"x-si-error": "permission_denied"},
            text="svm: outside the grant (permission_denied)\n",
        )

    with pytest.raises(PermissionDeniedError) as raised:
        run(mode, handler, lambda vm: vm.files.read("/root/secret"))

    assert (raised.value.status, raised.value.code) == (403, "permission_denied")


def test_grant(monkeypatch) -> None:
    run_modes(monkeypatch, case_from_grant_parses_the_origin_and_refuses_bad_urls)
    run_modes(monkeypatch, case_exec_sends_the_grant_header_and_a_clean_url)
    run_modes(monkeypatch, case_file_read_uses_the_same_grant_transport)
    run_modes(monkeypatch, case_jobs_start_and_list_use_the_same_grant_transport)
    run_modes(monkeypatch, case_a_403_maps_to_permission_denied)
