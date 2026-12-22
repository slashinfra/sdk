from typing import Any

import httpx
import pytest
from conftest import Clock, Harness, patch_attr, run_modes, svm_payload, with_svm

from slashinfra import NotFoundError, SlashinfraError

JOB_LIST = (
    "JOB\tSTATE\tCODE\tPID\tCPU_S\tMEM_MIB\tSTARTED\tCOMMAND\n"
    "3\texited\t0\t-\t0.12\t12.3\t2026-12-10T10:00:00Z\tnpm run build\n"
    "4\trunning\t-\t123\t0.01\t5.0\t2026-12-10T10:01:00Z\tsleep 60\n"
)


def case_start_script_sends_body_and_parses_the_number(mode: str) -> None:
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


def case_start_reports_a_job_tool_that_did_not_start(mode: str) -> None:
    replies: list[httpx.Response] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return replies.pop(0)

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.jobs.start("echo hi"))

    replies[:] = [
        httpx.Response(
            200,
            text="job: /bin/bash: No such file or directory\n",
            headers={"x-exit-code": "127"},
        )
    ]
    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (raised.value.status, raised.value.code) == (0, "invalid_response")
    assert raised.value.summary == "job: /bin/bash: No such file or directory"

    replies[:] = [httpx.Response(200, text="/usr/bin/job: line 129: sudo: command not found\n")]
    with pytest.raises(SlashinfraError) as not_number:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (not_number.value.status, not_number.value.code) == (0, "invalid_response")
    assert not_number.value.summary == "/usr/bin/job: line 129: sudo: command not found"

    replies[:] = [
        httpx.Response(
            422,
            text="svm: cd: /missing: No such file or directory\n",
            headers={"x-si-error": "cwd_not_found"},
        )
    ]
    with pytest.raises(SlashinfraError) as missing_cwd:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (missing_cwd.value.status, missing_cwd.value.code) == (422, "cwd_not_found")


def case_start_with_a_key_and_argv(mode: str) -> None:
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


def case_start_falls_back_to_the_location_header(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return httpx.Response(200, text="", headers={"location": "/var/log/jobs/9.log"})

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.jobs.start("true"))

    assert Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run).id == 9


def case_list_parses_the_tab_separated_rows(mode: str) -> None:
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


def case_get_returns_a_job_or_raises_not_found(mode: str) -> None:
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


def case_get_of_a_missing_job_raises_not_found(mode: str) -> None:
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


def case_wait_polls_while_the_server_reports_a_timeout(mode: str) -> None:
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


def case_wait_returns_running_at_the_deadline(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    patch_attr(
        monkeypatch, f"slashinfra._{'async' if mode == 'async' else 'sync'}._svm._jobs", "time", Clock(0.0, 0.0, 100.0)
    )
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


def case_wait_parses_a_killed_job(mode: str) -> None:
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


def case_logs_and_kill(mode: str) -> None:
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


def test_jobs(monkeypatch) -> None:
    run_modes(monkeypatch, case_start_script_sends_body_and_parses_the_number)
    run_modes(monkeypatch, case_start_reports_a_job_tool_that_did_not_start)
    run_modes(monkeypatch, case_start_with_a_key_and_argv)
    run_modes(monkeypatch, case_start_falls_back_to_the_location_header)
    run_modes(monkeypatch, case_list_parses_the_tab_separated_rows)
    run_modes(monkeypatch, case_get_returns_a_job_or_raises_not_found)
    run_modes(monkeypatch, case_get_of_a_missing_job_raises_not_found)
    run_modes(monkeypatch, case_wait_polls_while_the_server_reports_a_timeout)
    run_modes(monkeypatch, case_wait_returns_running_at_the_deadline)
    run_modes(monkeypatch, case_wait_parses_a_killed_job)
    run_modes(monkeypatch, case_logs_and_kill)
