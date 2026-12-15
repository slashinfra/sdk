from typing import Any

import httpx
import pytest
from conftest import Clock, Harness, svm_payload, with_svm

from slashinfra import NotFoundError

JOB_LIST = (
    "JOB\tSTATE\tCODE\tPID\tCPU_S\tMEM_MIB\tSTARTED\tCOMMAND\n"
    "3\texited\t0\t-\t0.12\t12.3\t2026-12-10T10:00:00Z\tnpm run build\n"
    "4\trunning\t-\t123\t0.01\t5.0\t2026-12-10T10:01:00Z\tsleep 60\n"
)


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_start_script_sends_body_and_parses_the_number(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        return httpx.Response(200, text="7\n", headers={"location": "/var/log/jobs/7.log"})

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.jobs.start("npm run build"))

    job = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert job.id == 7
    assert requests[0].url.path == "/usr/bin/job"
    assert requests[0].url.params.get_list("arg") == ["-q"]
    assert requests[0].content == b"npm run build"


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_start_with_a_key_and_argv(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        return httpx.Response(200, text="8\n")

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.jobs.start(["npm", "run", "build"], key="build"))

    job = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert job.id == 8
    assert requests[0].url.params.get_list("arg") == ["-q", "--key", "build", "npm", "run", "build"]
    assert requests[0].content == b""


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_start_falls_back_to_the_location_header(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return httpx.Response(200, text="", headers={"location": "/var/log/jobs/9.log"})

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.jobs.start("true"))

    assert Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run).id == 9


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_list_parses_the_tab_separated_rows(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        assert request.url.params.get_list("arg") == ["ls"]
        return httpx.Response(200, text=JOB_LIST)

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.jobs.list())

    jobs = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert [(job.id, job.state, job.code, job.pid) for job in jobs] == [
        (3, "exited", 0, None),
        (4, "running", None, 123),
    ]
    assert jobs[0].cpu_s == 0.12
    assert jobs[0].mem_mib == 12.3
    assert jobs[0].command == "npm run build"


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_get_returns_a_job_or_raises_not_found(mode: str) -> None:
    responses = [
        httpx.Response(200, text=JOB_LIST, headers={"x-exit-code": "0"}),
        httpx.Response(200, text="job: no job 99\n", headers={"x-exit-code": "127"}),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return responses.pop(0)

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").jobs.get(3)

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.jobs.get(3)

        return go()

    assert Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run).id == 3


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_get_of_a_missing_job_raises_not_found(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return httpx.Response(200, text="job: no job 99\n", headers={"x-exit-code": "127"})

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").jobs.get(99)

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.jobs.get(99)

        return go()

    with pytest.raises(NotFoundError):
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_wait_polls_while_the_server_reports_a_timeout(mode: str) -> None:
    requests: list[httpx.Request] = []
    responses = [
        httpx.Response(200, text="timeout", headers={"x-timeout": "1", "x-exit-code": "124"}),
        httpx.Response(200, text="job 3 exited: code 0, 1.5s", headers={"x-exit-code": "0"}),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        if request.url.params.get_list("arg") == ["ls", "3"]:
            return httpx.Response(200, text=JOB_LIST, headers={"x-exit-code": "0"})
        requests.append(request)
        return responses.pop(0)

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").jobs.get(3).wait()

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await (await vm.jobs.get(3)).wait()

        return go()

    result = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (result.exit_code, result.state) == (0, "exited")
    assert len(requests) == 2
    assert requests[0].url.params.get_list("arg") == ["wait", "3"]
    assert requests[0].url.params["timeout"] == "25"


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_wait_returns_running_at_the_deadline(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("slashinfra._svm._jobs.time", Clock(0.0, 0.0, 100.0))
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        if request.url.params.get_list("arg") == ["ls", "3"]:
            return httpx.Response(200, text=JOB_LIST, headers={"x-exit-code": "0"})
        requests.append(request)
        return httpx.Response(200, text="timeout", headers={"x-timeout": "1", "x-exit-code": "124"})

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").jobs.get(3).wait(timeout=10)

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await (await vm.jobs.get(3)).wait(timeout=10)

        return go()

    result = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (result.exit_code, result.state) == (None, "running")
    assert len(requests) == 1
    assert requests[0].url.params.get_list("arg") == ["wait", "3"]
    assert requests[0].url.params["timeout"] == "10"


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_wait_parses_a_killed_job(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        if request.url.params.get_list("arg") == ["ls", "3"]:
            return httpx.Response(200, text=JOB_LIST, headers={"x-exit-code": "0"})
        return httpx.Response(200, text="job 3 killed: code 137, out of memory", headers={"x-exit-code": "137"})

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").jobs.get(3).wait()

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await (await vm.jobs.get(3)).wait()

        return go()

    result = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (result.exit_code, result.state) == (137, "oom")


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_logs_and_kill(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        if request.url.params.get_list("arg") == ["ls", "3"]:
            return httpx.Response(200, text=JOB_LIST, headers={"x-exit-code": "0"})
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(200, text="built\n")
        return httpx.Response(200, text="job 3 killed\n")

    def run(si: Any) -> object:
        if mode == "sync":
            job = si.svms.get("user-ada").jobs.get(3)
            logs = job.logs()
            job.kill()
            return logs

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            job = await vm.jobs.get(3)
            logs = await job.logs()
            await job.kill()
            return logs

        return go()

    logs = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert logs == "built\n"
    assert requests[0].url.path == "/var/log/jobs/3.log"
    assert requests[1].url.params.get_list("arg") == ["kill", "3"]
