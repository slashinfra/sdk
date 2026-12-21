import contextlib
import io
import json
import pathlib
import re
from typing import Any

import httpx
import pytest
from conftest import Harness, sse_response, svm_payload

SKILL = pathlib.Path(__file__).resolve().parents[2] / "skills" / "si-sdk" / "SKILL.md"

SNAPSHOT = {
    "id": "0zs0pshr3x",
    "project": "proj_6f1c0f0e8a",
    "name": "base",
    "state": "ready",
    "kind": "user",
    "error": None,
    "source": "6f1c0f0e8a",
    "created_ms": 1767225600000,
    "expires_ms": None,
    "logical_bytes": 0,
    "stored_bytes": 0,
    "used_by": [],
    "error_detail": None,
    "phase": None,
    "progress": None,
    "image": None,
}

PORT = {
    "port": 3000,
    "access": "public",
    "url": "https://3000-6f1c0f0e8a.slashinfra.dev/",
}

EVENTS = [
    {"type": "status", "state": "working"},
    {"type": "text", "text": "Answer"},
    {"type": "done", "session": "s-1", "exit_code": 0},
]
LINES = [json.dumps(event) + "\n" for event in EVENTS]


def blocks() -> list[str]:
    text = SKILL.read_text()
    return re.findall(r"```python\n(.*?)```", text, re.DOTALL)


def exec_text(text: str, code: int = 0) -> httpx.Response:
    events = [("stdout", json.dumps(text))] if text else []
    events.append(("exit", json.dumps({"code": code, "timed_out": False})))
    return sse_response(events)


def session_row(name: str) -> dict[str, object]:
    return {
        "session": "s-1",
        "agent": "claude",
        "state": "working",
        "name": name,
        "cwd": "/home/user/app",
        "updated_ms": 1767225600000,
    }


def args_of(request: httpx.Request) -> list[str]:
    return request.url.params.get_list("arg")


def handler(state: dict[str, Any]):
    def handle(request: httpx.Request) -> httpx.Response:  # noqa: PLR0911
        if request.url.host == "api.test":
            if request.method == "POST" and request.url.path == "/svms":
                body = json.loads(request.content)
                state["svm"] = body.get("name", "web")
                return httpx.Response(201, json=svm_payload(name=state["svm"]))
            if request.url.path.endswith("/snapshots"):
                return httpx.Response(200, json=SNAPSHOT)
            if request.url.path.endswith("/ports/3000"):
                return httpx.Response(200, json=PORT)
            return httpx.Response(200, json=svm_payload(name=state.get("svm", "web")))
        args = args_of(request)
        if request.url.path == "/usr/bin/env" and args[:1] == ["uname"]:
            return exec_text("Linux web 6.6\n")
        if request.url.path == "/home/user/app.py":
            if request.method == "PUT":
                return httpx.Response(201)
            return httpx.Response(200, content=b"print('hi')\n", headers={"content-type": "text/plain"})
        if request.url.path == "/usr/local/bin/agent":
            if args[0] == "run":
                state["run"] = args[args.index("--name") + 1]
                events = [("stdout", json.dumps(LINES[0])), ("exit", json.dumps({"code": 0, "timed_out": False}))]
                return sse_response(events)
            if args[0] == "sessions":
                return exec_text(json.dumps([session_row(state["run"])]))
            if args[0] == "follow":
                start = int(args[args.index("--from") + 1])
                events = [("stdout", json.dumps(line)) for line in LINES[start:]]
                events.append(("exit", json.dumps({"code": 0, "timed_out": False})))
                return sse_response(events)
            if args[0] == "send":
                events = [("stdout", json.dumps(line)) for line in LINES]
                events.append(("exit", json.dumps({"code": 0, "timed_out": False})))
                return sse_response(events)
            return exec_text("")
        raise AssertionError(f"unexpected request {request.method} {request.url}")  # noqa: TRY003 - test fixture

    return handle


def test_the_client_construction_snippet_runs() -> None:
    snippets = blocks()
    assert len(snippets) == 6
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        namespace: dict[str, Any] = {}
        exec(compile(snippets[0], str(SKILL), "exec"), namespace)  # noqa: S102 - runs the skill snippet
        namespace["si"].close()
    assert output.getvalue() == ""


@pytest.mark.parametrize(
    ("index", "expected"),
    [
        (1, "Linux web 6.6\n\n"),
        (2, "print('hi')\n\n"),
        (3, "https://3000-6f1c0f0e8a.slashinfra.dev/\n"),
        (4, "Answer\n0 s-1\n"),
        (5, "0zs0pshr3x web-fork\n"),
    ],
)
def test_each_python_snippet_runs(index: int, expected: str) -> None:
    snippets = blocks()
    state: dict[str, Any] = {}
    snippet = snippets[index]

    def run(si: Any) -> None:
        exec(compile(snippet, str(SKILL), "exec"), {"si": si})  # noqa: S102 - runs the skill snippet

    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        Harness("sync", handler(state), api_key="si_key_test.secret", base_url="https://api.test").run(run)
    assert output.getvalue() == expected
