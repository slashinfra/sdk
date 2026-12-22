import json
from typing import Any

import httpx
import pytest
from conftest import Clock, Harness, patch_attr, run_modes, sse_response, svm_payload

from slashinfra import SlashinfraError

SERVICE: dict[str, object] = {
    "name": "web",
    "state": "running",
    "pid": 4242,
    "restarts": 1,
    "port": 3000,
    "command": ["npm", "start"],
    "dir": "/home/user",
    "env": {"DEBUG": "1"},
    "needs": ["db"],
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


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def advance(self, seconds: float) -> None:
        self.now += seconds


def case_services_add_sends_the_exact_argv_and_reads_the_service(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        action = _args(request)[0]
        if action == "ls":
            return _exec("[]")
        if action == "add":
            return _exec("web\n")
        return _exec(json.dumps(SERVICE))

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").services.add(
                "web",
                ["npm", "start"],
                port=3000,
                dir="/home/user",
                env={"DEBUG": "1"},
                needs=["db", "cache"],
                stop_signal="INT",
            )

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.services.add(
                "web",
                ["npm", "start"],
                port=3000,
                dir="/home/user",
                env={"DEBUG": "1"},
                needs=["db", "cache"],
                stop_signal="INT",
            )

        return go()

    service = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert service.name == "web"
    assert service.state == "running"
    assert service.pid == 4242
    assert service.command == ["npm", "start"]
    assert service.needs == ["db"]
    assert requests[1].url.path == "/usr/bin/svc"
    assert [_args(request) for request in requests] == [
        ["ls", "--json"],
        [
            "add",
            "web",
            "--port",
            "3000",
            "--dir",
            "/home/user",
            "--env",
            "DEBUG=1",
            "--needs",
            "db,cache",
            "--stop-signal",
            "INT",
            "--",
            "npm",
            "start",
        ],
        ["get", "web", "--json"],
    ]


def case_services_add_string_command_uses_bash_c(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        action = _args(request)[0]
        if action == "ls":
            return _exec("[]")
        if action == "add":
            return _exec("web\n")
        return _exec(json.dumps(SERVICE))

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").services.add("web", "npm start | tee log")

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.services.add("web", "npm start | tee log")

        return go()

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert _args(requests[1]) == ["add", "web", "--", "/bin/bash", "-c", "npm start | tee log"]


def case_services_list_get_change_remove_and_logs(mode: str) -> None:
    requests: list[httpx.Request] = []
    state = {"value": "running"}

    def handler(  # noqa: PLR0911 - one return per canned route
        request: httpx.Request,
    ) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        action = _args(request)[0]
        if action == "ls":
            return _exec(json.dumps([SERVICE]))
        if action == "get":
            return _exec(json.dumps({**SERVICE, "state": state["value"]}))
        if action == "start":
            state["value"] = "running"
            return _exec("web running\n")
        if action == "stop":
            state["value"] = "stopped"
            return _exec("web stopped\n")
        if action == "restart":
            state["value"] = "running"
            return _exec("web running\n")
        if action == "rm":
            return _exec("web removed\n")
        if action == "logs":
            return _exec("listening on 3000\n")
        return _exec("")

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            listed = vm.services.list()
            got = vm.services.get("web")
            stopped = vm.services.stop("web")
            started = vm.services.start("web")
            restarted = vm.services.restart("web")
            vm.services.remove("web")
            logs = vm.services.logs("web")
            return listed, got, stopped, started, restarted, logs

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            listed = await vm.services.list()
            got = await vm.services.get("web")
            stopped = await vm.services.stop("web")
            started = await vm.services.start("web")
            restarted = await vm.services.restart("web")
            await vm.services.remove("web")
            logs = await vm.services.logs("web")
            return listed, got, stopped, started, restarted, logs

        return go()

    listed, got, stopped, started, restarted, logs = Harness(
        mode, handler, api_key="si_key_test.secret", base_url="https://api.test"
    ).run(run)

    assert [service.name for service in listed] == ["web"]
    assert got.port == 3000
    assert stopped.state == "stopped"
    assert started.state == "running"
    assert restarted.state == "running"
    assert logs == "listening on 3000\n"
    assert [_args(request) for request in requests] == [
        ["ls", "--json"],
        ["get", "web", "--json"],
        ["stop", "web"],
        ["get", "web", "--json"],
        ["start", "web"],
        ["get", "web", "--json"],
        ["restart", "web"],
        ["get", "web", "--json"],
        ["rm", "web"],
        ["logs", "web"],
    ]


def case_services_failure_surfaces_the_svc_message(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        if _args(request)[0] == "ls":
            return _exec("[]")
        return _exec(stderr="svc: service web already exists; use svc restart web\n", exit_code=1)

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").services.add("web", ["npm", "start"])

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.services.add("web", ["npm", "start"])

        return go()

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert raised.value.code == "svc_failed"
    assert raised.value.summary == "svc: service web already exists; use svc restart web"


def _patch_clock(monkeypatch: pytest.MonkeyPatch, mode: str) -> _Clock:
    clock = _Clock()
    patch_attr(monkeypatch, f"slashinfra._{'async' if mode == 'async' else 'sync'}._svm._services", "time", clock)
    if mode == "sync":
        patch_attr(monkeypatch, "slashinfra._wait", "time", clock)
    if mode == "async":

        async def sleep(seconds: float) -> None:
            clock.advance(seconds)

        monkeypatch.setattr("slashinfra._wait.asyncio.sleep", sleep)
    return clock


def case_services_add_with_the_same_definition_keeps_the_running_service(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        if _args(request)[0] == "ls":
            return _exec(json.dumps([SERVICE]))
        return _exec(json.dumps(SERVICE))

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").services.add(
                "web", ["npm", "start"], port=3000, dir="/home/user", env={"DEBUG": "1"}, needs=["db"]
            )

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.services.add(
                "web", ["npm", "start"], port=3000, dir="/home/user", env={"DEBUG": "1"}, needs=["db"]
            )

        return go()

    service = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (service.name, service.state, service.command) == ("web", "running", ["npm", "start"])
    assert [_args(request) for request in requests] == [["ls", "--json"]]

    waiting: list[httpx.Request] = []

    def backoff_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        waiting.append(request)
        if _args(request)[0] == "ls":
            return _exec(json.dumps([{**SERVICE, "state": "backoff"}]))
        return _exec(json.dumps(SERVICE))

    def run_backoff(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").services.add(
                "web", ["npm", "start"], port=3000, dir="/home/user", env={"DEBUG": "1"}, needs=["db"]
            )

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.services.add(
                "web", ["npm", "start"], port=3000, dir="/home/user", env={"DEBUG": "1"}, needs=["db"]
            )

        return go()

    backed_off = Harness(mode, backoff_handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        run_backoff
    )

    assert (backed_off.name, backed_off.state) == ("web", "running")
    assert [_args(request) for request in waiting] == [["ls", "--json"], ["get", "web", "--json"]]


def case_services_add_with_other_arguments_replaces_the_service(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        action = _args(request)[0]
        if action == "ls":
            return _exec(json.dumps([SERVICE]))
        if action == "rm":
            return _exec("web removed\n")
        if action == "add":
            return _exec("web\n")
        return _exec(json.dumps({**SERVICE, "command": ["npm", "run", "dev"]}))

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").services.add(
                "web", ["npm", "run", "dev"], port=3000, dir="/home/user", env={"DEBUG": "1"}, needs=["db"]
            )

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.services.add(
                "web", ["npm", "run", "dev"], port=3000, dir="/home/user", env={"DEBUG": "1"}, needs=["db"]
            )

        return go()

    service = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert service.command == ["npm", "run", "dev"]
    assert [_args(request) for request in requests] == [
        ["ls", "--json"],
        ["rm", "web"],
        [
            "add",
            "web",
            "--port",
            "3000",
            "--dir",
            "/home/user",
            "--env",
            "DEBUG=1",
            "--needs",
            "db",
            "--",
            "npm",
            "run",
            "dev",
        ],
        ["get", "web", "--json"],
    ]


def case_services_add_waits_for_the_port(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_clock(monkeypatch, mode)
    requests: list[httpx.Request] = []
    states = ["starting", "starting", "running"]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        action = _args(request)[0]
        if action == "ls":
            return _exec("[]")
        if action == "add":
            return _exec("web\n")
        return _exec(json.dumps({**SERVICE, "state": states.pop(0)}))

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").services.add("web", ["npm", "start"], port=3000)

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.services.add("web", ["npm", "start"], port=3000)

        return go()

    service = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert service.state == "running"
    assert [_args(request)[0] for request in requests] == ["ls", "add", "get", "get", "get"]


def case_services_add_wait_timeout(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_clock(monkeypatch, mode)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        action = _args(request)[0]
        if action == "ls":
            return _exec("[]")
        if action == "add":
            return _exec("web\n")
        return _exec(json.dumps({**SERVICE, "state": "starting"}))

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").services.add("web", ["npm", "start"], port=3000, timeout=1.0)

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.services.add("web", ["npm", "start"], port=3000, timeout=1.0)

        return go()

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (raised.value.status, raised.value.code) == (408, "wait_timeout")
    assert raised.value.summary == "The state did not change in time."
    assert [_args(request)[0] for request in requests] == [
        "ls",
        "add",
        "get",
        "get",
        "get",
        "get",
        "get",
    ]


def case_services_reject_an_invalid_document(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return _exec('{"name": "web"}')

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").services.get("web")

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.services.get("web")

        return go()

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert raised.value.code == "invalid_response"


def case_ports_share_opens_and_presigns(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/svms/user-ada":
            return httpx.Response(200, json=svm_payload())
        if request.url.path.endswith("/ports/3000/url"):
            return httpx.Response(
                200,
                json={
                    "url": "https://3000-6f1c0f0e8a.slashinfra.dev/?si_access=x",
                    "expires_at": 1767229200000,
                    "jti": "6f1c0f0e8a",
                },
            )
        return httpx.Response(
            200,
            json={
                "port": 3000,
                "access": "authenticated",
                "url": "https://3000-6f1c0f0e8a.slashinfra.dev/?si_access=x",
            },
        )

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").ports.share(3000, ttl=3600)

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.ports.share(3000, ttl=3600)

        return go()

    share = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert share.url == "https://3000-6f1c0f0e8a.slashinfra.dev/?si_access=x"
    assert share.expires_at == 1767229200000
    api_requests = [request for request in requests if request.url.host == "api.test"]
    assert [(request.method, request.url.path) for request in api_requests] == [
        ("GET", "/svms/user-ada"),
        ("PUT", "/svms/6f1c0f0e8a/ports/3000"),
        ("POST", "/svms/6f1c0f0e8a/ports/3000/url"),
    ]
    assert json.loads(api_requests[1].content) == {"access": "authenticated"}
    assert json.loads(api_requests[2].content) == {"ttl_s": 3600}


def case_ports_share_public_has_no_expiry(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/svms/user-ada":
            return httpx.Response(200, json=svm_payload())
        return httpx.Response(
            200,
            json={
                "port": 3000,
                "access": "public",
                "url": "https://3000-6f1c0f0e8a.slashinfra.dev/",
            },
        )

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").ports.share(3000, access="public")

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.ports.share(3000, access="public")

        return go()

    share = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert share.url == "https://3000-6f1c0f0e8a.slashinfra.dev/"
    assert share.expires_at is None
    api_requests = [request for request in requests if request.url.host == "api.test"]
    assert len(api_requests) == 2
    assert json.loads(api_requests[1].content) == {"access": "public"}


def case_jobs_run_returns_exit_code_and_logs(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        if request.url.path.startswith("/var/log/jobs/"):
            return httpx.Response(200, text="build ok\n")
        if request.url.params.get_list("arg")[:1] == ["wait"]:
            return httpx.Response(200, text="job 7 exited: code 0, 1.2s\n")
        return httpx.Response(200, text="7\n")

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").jobs.run("make test", timeout=60)

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.jobs.run("make test", timeout=60)

        return go()

    result = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert result.exit_code == 0
    assert result.logs == "build ok\n"
    assert _args(requests[0]) == ["-q"]
    assert requests[0].content == b"make test"
    assert _args(requests[1]) == ["wait", "7"]
    assert requests[2].url.path == "/var/log/jobs/7.log"


def case_jobs_run_timeout_returns_none_and_partial_logs(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    patch_attr(
        monkeypatch, f"slashinfra._{'async' if mode == 'async' else 'sync'}._svm._jobs", "time", Clock(0.0, 0.0, 100.0)
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        if request.url.path.startswith("/var/log/jobs/"):
            return httpx.Response(200, text="partial\n")
        if request.url.params.get_list("arg")[:1] == ["wait"]:
            return httpx.Response(200, text="timeout", headers={"x-timeout": "1", "x-exit-code": "124"})
        return httpx.Response(200, text="7\n")

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").jobs.run("sleep 60", timeout=10)

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.jobs.run("sleep 60", timeout=10)

        return go()

    result = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert result.exit_code is None
    assert result.logs == "partial\n"


def test_services(monkeypatch) -> None:
    run_modes(monkeypatch, case_services_add_sends_the_exact_argv_and_reads_the_service)
    run_modes(monkeypatch, case_services_add_string_command_uses_bash_c)
    run_modes(monkeypatch, case_services_list_get_change_remove_and_logs)
    run_modes(monkeypatch, case_services_failure_surfaces_the_svc_message)
    run_modes(monkeypatch, case_services_add_with_the_same_definition_keeps_the_running_service)
    run_modes(monkeypatch, case_services_add_with_other_arguments_replaces_the_service)
    run_modes(monkeypatch, case_services_add_waits_for_the_port)
    run_modes(monkeypatch, case_services_add_wait_timeout)
    run_modes(monkeypatch, case_services_reject_an_invalid_document)
    run_modes(monkeypatch, case_ports_share_opens_and_presigns)
    run_modes(monkeypatch, case_ports_share_public_has_no_expiry)
    run_modes(monkeypatch, case_jobs_run_returns_exit_code_and_logs)
    run_modes(monkeypatch, case_jobs_run_timeout_returns_none_and_partial_logs)
