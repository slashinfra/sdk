import json
from typing import Any

import httpx
from conftest import Harness, run_modes


def case_commands_resource(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        if path == "/exec":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "svm": "build-1",
                            "id": "6f1c0f0e8a",
                            "exit_code": 0,
                            "stdout": "hi\n",
                            "stderr": "",
                            "truncated": False,
                            "timed_out": False,
                        }
                    ]
                },
            )
        if path == "/jobs":
            return httpx.Response(
                200, json={"results": [{"svm": "build-1", "id": "6f1c0f0e8a", "state": "started", "job": 7}]}
            )
        if path == "/jobs/wait":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "svm": "build-1",
                            "id": "6f1c0f0e8a",
                            "job": 7,
                            "state": "exited",
                            "exit_code": 0,
                            "log": "done\n",
                            "truncated": False,
                        }
                    ]
                },
            )
        if path == "/jobs/stop":
            return httpx.Response(
                200,
                json={"results": [{"svm": "build-1", "id": "6f1c0f0e8a", "job": 7, "stopped": True}]},
            )
        if path == "/files/read":
            return httpx.Response(
                200,
                json={
                    "svm": "build-1",
                    "id": "6f1c0f0e8a",
                    "path": "/home/user/notes.txt",
                    "content": "hello",
                    "encoding": "utf8",
                    "size": 5,
                    "truncated": False,
                },
            )
        return httpx.Response(
            200,
            json={"results": [{"svm": "build-1", "id": "6f1c0f0e8a", "path": "/home/user/notes.txt", "size": 5}]},
        )

    def run(si: Any) -> object:
        if mode == "sync":
            executed = si.commands.exec(
                ["build-1"],
                "echo hi",
                cwd="/home/user",
                env={"DEBUG": "1"},
                timeout=5,
            )
            started = si.commands.start_jobs(["build-1"], "make test", cwd="/home/user/app", env={"DEBUG": "1"})
            waited = si.commands.wait_jobs([{"svm": "build-1", "job": 7}], project="other", timeout=0)
            stopped = si.commands.stop_jobs([{"svm": "build-1", "job": 7}])
            read = si.commands.read_file("build-1", "/home/user/notes.txt")
            written = si.commands.write_files(
                ["build-1"],
                "/home/user/notes.txt",
                "aGVsbG8=",
                encoding="base64",
            )
            return executed, started, waited, stopped, read, written

        async def go() -> object:
            executed = await si.commands.exec(
                ["build-1"],
                "echo hi",
                cwd="/home/user",
                env={"DEBUG": "1"},
                timeout=5,
            )
            started = await si.commands.start_jobs(["build-1"], "make test", cwd="/home/user/app", env={"DEBUG": "1"})
            waited = await si.commands.wait_jobs([{"svm": "build-1", "job": 7}], project="other", timeout=0)
            stopped = await si.commands.stop_jobs([{"svm": "build-1", "job": 7}])
            read = await si.commands.read_file("build-1", "/home/user/notes.txt")
            written = await si.commands.write_files(
                ["build-1"],
                "/home/user/notes.txt",
                "aGVsbG8=",
                encoding="base64",
            )
            return executed, started, waited, stopped, read, written

        return go()

    executed, started, waited, stopped, read, written = Harness(
        mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging"
    ).run(run)

    assert (executed.results[0].exit_code, executed.results[0].stdout) == (0, "hi\n")
    assert (started.results[0].state, started.results[0].job) == ("started", 7)
    assert (waited.results[0].state, waited.results[0].log) == ("exited", "done\n")
    assert stopped.results[0].stopped is True
    assert (read.content, read.encoding, read.size) == ("hello", "utf8", 5)
    assert written.results[0].size == 5
    assert [(request.method, request.url.path) for request in requests] == [
        ("POST", "/exec"),
        ("POST", "/jobs"),
        ("POST", "/jobs/wait"),
        ("POST", "/jobs/stop"),
        ("POST", "/files/read"),
        ("POST", "/files/write"),
    ]
    assert json.loads(requests[0].content) == {
        "svms": ["build-1"],
        "script": "echo hi",
        "project": "staging",
        "cwd": "/home/user",
        "env": {"DEBUG": "1"},
        "timeout_s": 5,
    }
    assert json.loads(requests[1].content) == {
        "svms": ["build-1"],
        "script": "make test",
        "project": "staging",
        "cwd": "/home/user/app",
        "env": {"DEBUG": "1"},
    }
    assert json.loads(requests[2].content) == {
        "jobs": [{"svm": "build-1", "job": 7}],
        "project": "other",
        "timeout_s": 0,
    }
    assert json.loads(requests[3].content) == {"jobs": [{"svm": "build-1", "job": 7}], "project": "staging"}
    assert json.loads(requests[4].content) == {
        "svm": "build-1",
        "path": "/home/user/notes.txt",
        "project": "staging",
    }
    assert json.loads(requests[5].content) == {
        "svms": ["build-1"],
        "path": "/home/user/notes.txt",
        "content": "aGVsbG8=",
        "project": "staging",
        "encoding": "base64",
    }


def test_commands(monkeypatch) -> None:
    run_modes(monkeypatch, case_commands_resource)
