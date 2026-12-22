import json
from typing import Any

import httpx
import pytest
from conftest import Harness, run_modes, sse_response, svm_payload

from slashinfra import (
    AgentDone,
    AgentRunResult,
    AgentSessionInfo,
    AgentStatus,
    AgentText,
    AgentTool,
    NotFoundError,
    SlashinfraError,
)

EVENTS: list[dict[str, object]] = [
    {"type": "status", "state": "working"},
    {"type": "text", "text": "Hi"},
    {"type": "tool", "name": "Write", "input": {"file_path": "/home/user/a.txt", "content": "hi"}},
    {"type": "status", "state": "done"},
    {"type": "done", "session": "s-1", "exit_code": 0},
]

LINES = [json.dumps(event) + "\n" for event in EVENTS]


def _stdout(line: str) -> tuple[str, str]:
    return ("stdout", json.dumps(line))


def _exit(code: int = 0, *, timed_out: bool = False) -> tuple[str, str]:
    return ("exit", json.dumps({"code": code, "timed_out": timed_out}))


def _exec(stdout: str = "", *, stderr: str = "", exit_code: int = 0) -> httpx.Response:
    events: list[tuple[str, str]] = []
    if stdout:
        events.append(_stdout(stdout))
    if stderr:
        events.append(("stderr", json.dumps(stderr)))
    events.append(_exit(exit_code))
    return sse_response(events)


def _args(request: httpx.Request) -> list[str]:
    return request.url.params.get_list("arg")


def _name_of_run(request: httpx.Request) -> str:
    args = _args(request)
    return args[args.index("--name") + 1]


def _follow(args: list[str]) -> httpx.Response:
    start = int(args[args.index("--from") + 1])
    return sse_response([*(_stdout(line) for line in LINES[start:]), _exit()])


def _session_row(name: str, **overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "session": "s-1",
        "agent": "claude",
        "state": "working",
        "name": name,
        "cwd": "/home/user",
        "updated_ms": 1767225600000,
    }
    row.update(overrides)
    return row


def case_agents_run_streams_and_resumes_with_from(mode: str) -> None:
    requests: list[httpx.Request] = []
    run_name = ""

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal run_name
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        args = _args(request)
        if args[0] == "run":
            run_name = _name_of_run(request)
            line = LINES[0]
            return sse_response([_stdout(line[:9]), _stdout(line[9:]), _exit()])
        if args[0] == "sessions":
            return _exec(json.dumps([_session_row(run_name)]))
        if args[0] == "follow":
            return _follow(args)
        return _exec()

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            agent_run = vm.agents.run(agent="claude", prompt="Say hi")
            events = list(agent_run.events())
            return agent_run, events, agent_run.wait()

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            agent_run = await vm.agents.run(agent="claude", prompt="Say hi")
            events = [event async for event in agent_run.events()]
            return agent_run, events, await agent_run.wait()

        return go()

    agent_run, events, result = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        run
    )

    assert agent_run.name == run_name
    assert agent_run.name.startswith("agent-")
    assert len(agent_run.name) == 10
    assert agent_run.session == "s-1"
    assert events == [
        AgentStatus("working"),
        AgentText("Hi"),
        AgentTool("Write", {"file_path": "/home/user/a.txt", "content": "hi"}),
        AgentStatus("done"),
        AgentDone("s-1", 0),
    ]
    assert result == AgentRunResult(0, "s-1")
    assert [_args(request) for request in requests] == [
        ["run", "--agent", "claude", "--name", agent_run.name, "--json", "--", "Say hi"],
        ["sessions", "--json"],
        ["follow", agent_run.name, "--from", "1", "--json"],
    ]


def case_agents_resume_a_body_that_ended_without_an_exit_event(mode: str) -> None:
    requests: list[httpx.Request] = []
    run_name = ""

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal run_name
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        args = _args(request)
        if args[0] == "run":
            run_name = _name_of_run(request)
            return sse_response([_stdout(LINES[0])])
        if args[0] == "sessions":
            return _exec(json.dumps([_session_row(run_name)]))
        if args[0] == "follow":
            return _follow(args)
        return _exec()

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            agent_run = vm.agents.run(agent="claude", prompt="Say hi")
            return list(agent_run.events())

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            agent_run = await vm.agents.run(agent="claude", prompt="Say hi")
            return [event async for event in agent_run.events()]

        return go()

    events = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert len(events) == 5
    assert events[-1] == AgentDone("s-1", 0)
    assert _args(requests[-1]) == ["follow", run_name, "--from", "1", "--json"]


def case_agents_send_resumes_the_session_and_returns_its_run(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        args = _args(request)
        if args[0] == "send":
            return sse_response([_stdout(LINES[0]), _stdout(LINES[1]), _exit()])
        if args[0] == "sessions":
            return _exec(json.dumps([_session_row("agent-known")]))
        if args[0] == "follow":
            return _follow(args)
        return _exec()

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            agent_run = vm.agents.send("s-1", "Again")
            events = list(agent_run.events())
            return agent_run, events

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            agent_run = await vm.agents.send("s-1", "Again")
            events = [event async for event in agent_run.events()]
            return agent_run, events

        return go()

    agent_run, events = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert agent_run.name == "agent-known"
    assert agent_run.session == "s-1"
    assert events[0] == AgentStatus("working")
    assert events[-1] == AgentDone("s-1", 0)
    assert [_args(request) for request in requests] == [
        ["send", "s-1", "--json", "--", "Again"],
        ["sessions", "--json"],
        ["follow", "agent-known", "--from", "2", "--json"],
    ]


def case_agents_pass_cwd_and_a_resumed_session_and_do_not_look_the_session_up(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        args = _args(request)
        if args[0] == "run":
            return sse_response(
                [
                    _stdout(LINES[0]),
                    _stdout(json.dumps({"type": "done", "session": "s-9", "exit_code": 0}) + "\n"),
                    _exit(),
                ]
            )
        return _exec()

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            agent_run = vm.agents.run(agent="codex", prompt="Add tests", cwd="/home/user/app", session="s-9")
            return agent_run, agent_run.wait()

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            agent_run = await vm.agents.run(agent="codex", prompt="Add tests", cwd="/home/user/app", session="s-9")
            return agent_run, await agent_run.wait()

        return go()

    agent_run, result = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert agent_run.session == "s-9"
    assert result == AgentRunResult(0, "s-9")
    assert [_args(request) for request in requests] == [
        [
            "run",
            "--agent",
            "codex",
            "--name",
            agent_run.name,
            "--cwd",
            "/home/user/app",
            "--session",
            "s-9",
            "--json",
            "--",
            "Add tests",
        ],
    ]


def case_agents_interrupt_and_list_sessions(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        args = _args(request)
        if args[0] == "sessions":
            return _exec(json.dumps([_session_row("agent-known", state="done", updated_ms=7)]))
        if args[0] == "run":
            return sse_response([_stdout(LINES[0]), _stdout(LINES[4]), _exit()])
        return _exec()

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            sessions = vm.agents.sessions()
            agent_run = vm.agents.run(agent="claude", prompt="Say hi", session="s-1")
            agent_run.interrupt()
            return sessions, agent_run

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            sessions = await vm.agents.sessions()
            agent_run = await vm.agents.run(agent="claude", prompt="Say hi", session="s-1")
            await agent_run.interrupt()
            return sessions, agent_run

        return go()

    sessions, agent_run = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert sessions == [AgentSessionInfo("s-1", "claude", "done", "agent-known", "/home/user", 7)]
    assert [_args(request) for request in requests] == [
        ["sessions", "--json"],
        ["run", "--agent", "claude", "--name", agent_run.name, "--session", "s-1", "--json", "--", "Say hi"],
        ["interrupt", agent_run.name],
    ]


def case_agents_raise_not_found_for_a_missing_run_or_session(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return sse_response([("stderr", json.dumps("no agent run agent-x\n")), _exit(3)])

    def run(si: Any) -> object:
        if mode == "sync":
            with pytest.raises(NotFoundError) as caught:
                si.svms.get("user-ada").agents.run(agent="claude", prompt="hi")
            return caught.value

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            with pytest.raises(NotFoundError) as caught:
                await vm.agents.run(agent="claude", prompt="hi")
            return caught.value

        return go()

    error = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert error.status == 404
    assert error.code == "not_found"
    assert error.summary == "no agent run agent-x"
    assert str(error) == (
        "no agent run agent-x (not_found)\n  docs: https://slashinfra.com/docs/reference/errors#not_found"
    )


def case_agents_reject_an_answer_that_is_not_the_contract(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        args = _args(request)
        if args[0] == "sessions":
            return _exec(json.dumps([{"session": 3}]))
        return sse_response([_stdout(json.dumps({"type": "mystery"}) + "\n"), _exit()])

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            with pytest.raises(SlashinfraError) as caught:
                vm.agents.run(agent="claude", prompt="hi")
            with pytest.raises(SlashinfraError) as sessions:
                vm.agents.sessions()
            return caught.value, sessions.value

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            with pytest.raises(SlashinfraError) as caught:
                await vm.agents.run(agent="claude", prompt="hi")
            with pytest.raises(SlashinfraError) as sessions:
                await vm.agents.sessions()
            return caught.value, sessions.value

        return go()

    run_error, sessions_error = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        run
    )

    assert run_error.code == "invalid_response"
    assert sessions_error.code == "invalid_response"


def test_agents(monkeypatch) -> None:
    run_modes(monkeypatch, case_agents_run_streams_and_resumes_with_from)
    run_modes(monkeypatch, case_agents_resume_a_body_that_ended_without_an_exit_event)
    run_modes(monkeypatch, case_agents_send_resumes_the_session_and_returns_its_run)
    run_modes(monkeypatch, case_agents_pass_cwd_and_a_resumed_session_and_do_not_look_the_session_up)
    run_modes(monkeypatch, case_agents_interrupt_and_list_sessions)
    run_modes(monkeypatch, case_agents_raise_not_found_for_a_missing_run_or_session)
    run_modes(monkeypatch, case_agents_reject_an_answer_that_is_not_the_contract)
