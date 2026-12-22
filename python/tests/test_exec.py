from typing import Any

import httpx
import pytest
from conftest import ChunkStream, Harness, modes, run_modes, sse_response, svm_payload, with_svm

from slashinfra import ExecExit, ExecOutput, SlashinfraError


def svm_handler(requests: list[httpx.Request], events: list[tuple[str, str]]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        return sse_response(events)

    return httpx.MockTransport(handler)


def case_exec_string_uses_bash_dash_c_and_sse(mode: str) -> None:
    requests: list[httpx.Request] = []
    transport = svm_handler(
        requests,
        [("stdout", '"hi\\n"'), ("exit", '{"code":0,"timed_out":false}')],
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return transport.handle_request(request)

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.exec("echo hi"))

    result = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (result.exit_code, result.stdout, result.stderr, result.timed_out) == (0, "hi\n", "", False)
    assert str(requests[0].url) == "https://6f1c0f0e8a.slashinfra.dev/bin/bash?arg=-c&arg=echo+hi"
    assert requests[0].headers["Accept"] == "text/event-stream"
    assert requests[0].headers["Authorization"] == "Bearer si_test"
    assert requests[0].content == b""


def case_exec_relative_argv_uses_env(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        return sse_response([("exit", '{"code":0,"timed_out":false}')])

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.exec(["python3", "-c", "print(1)"]))

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert requests[0].url.path == "/usr/bin/env"
    assert requests[0].url.params.get_list("arg") == ["python3", "-c", "print(1)"]


def case_exec_absolute_argv_runs_the_program(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        return sse_response([("exit", '{"code":0,"timed_out":false}')])

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.exec(["/bin/echo", "hi"]))

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert requests[0].url.path == "/bin/echo"
    assert requests[0].url.params.get_list("arg") == ["hi"]


def case_exec_encodes_cwd_env_stdin_and_timeout(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        return sse_response([("exit", '{"code":0,"timed_out":false}')])

    def run(si: Any) -> object:
        return with_svm(
            mode,
            si,
            lambda vm: vm.exec(
                ["make", "test"],
                cwd="/home/user/app",
                env={"DEBUG": "1", "PATH": "/home/user/.local/bin:/usr/bin"},
                stdin="input\n",
                timeout=1.9,
            ),
        )

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    url = requests[0].url
    assert url.path == "/usr/bin/env"
    assert url.params.get_list("arg") == ["make", "test"]
    assert url.params["cwd"] == "/home/user/app"
    assert url.params["timeout"] == "2"
    assert url.params.get_list("env") == ["DEBUG=1", "PATH=/home/user/.local/bin:/usr/bin"]
    assert requests[0].content == b"input\n"


def case_exec_rejects_a_timeout_outside_one_to_thirty(mode: str, timeout: float) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        raise AssertionError("exec must validate the timeout before it sends")  # noqa: TRY003 - test fixture

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.exec("true", timeout=timeout))

    with pytest.raises(ValueError, match="jobs"):
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)


def case_exec_decodes_sse_split_across_chunks_and_base64(mode: str) -> None:
    chunks = [
        b"event: std",
        b'out\ndata: "hel',
        b'lo"\n\nevent: stderr\nda',
        b'ta: {"encoding":"base64","data":"//4="}\n\n',
        b'event: exit\ndata: {"code": 3, "timed_out": false}\n\n',
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=ChunkStream(chunks),
        )

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.exec("true"))

    result = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (result.exit_code, result.stdout, result.stderr, result.timed_out) == (3, "hello", "\ufffd\ufffd", False)


def case_exec_stream_yields_events_ending_in_exit(mode: str) -> None:
    events = [
        ("stdout", '"out\\n"'),
        ("stderr", '"err\\n"'),
        ("stdout", '"more\\n"'),
        ("exit", '{"code":0,"timed_out":false}'),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return sse_response(events)

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.exec_stream("true"))

    streamed = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert [event.type for event in streamed] == ["stdout", "stderr", "stdout", "exit"]
    assert [event.data for event in streamed if isinstance(event, ExecOutput)] == ["out\n", "err\n", "more\n"]
    assert isinstance(streamed[-1], ExecExit)


def case_exec_timed_out_exit_does_not_raise(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return sse_response([("exit", '{"code":124,"timed_out":true}')])

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.exec("sleep 60", timeout=30))

    result = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (result.exit_code, result.timed_out) == (124, True)


def case_eof_without_exit_is_stream_ended(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return sse_response([("stdout", '"partial"')])

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.exec("true"))

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (raised.value.status, raised.value.code) == (0, "stream_ended")


def test_exec(monkeypatch) -> None:
    run_modes(monkeypatch, case_exec_string_uses_bash_dash_c_and_sse)
    run_modes(monkeypatch, case_exec_relative_argv_uses_env)
    run_modes(monkeypatch, case_exec_absolute_argv_runs_the_program)
    run_modes(monkeypatch, case_exec_encodes_cwd_env_stdin_and_timeout)
    for timeout in [0, 0.5, 30.1, 31]:
        modes(
            monkeypatch,
            "test_exec_rejects_a_timeout_outside_one_to_thirty",
            lambda mode, _, timeout=timeout: case_exec_rejects_a_timeout_outside_one_to_thirty(mode, timeout),
        )
    run_modes(monkeypatch, case_exec_decodes_sse_split_across_chunks_and_base64)
    run_modes(monkeypatch, case_exec_stream_yields_events_ending_in_exit)
    run_modes(monkeypatch, case_exec_timed_out_exit_does_not_raise)
    run_modes(monkeypatch, case_eof_without_exit_is_stream_ended)
