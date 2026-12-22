"""The coding agents of an SVM: runs in kept terminals, events, interrupts and sessions.

The guest `agent` program starts a run headless in a persistent terminal and
normalises Claude Code, Codex and opencode to one JSON Lines contract; this
module parses it and resumes a dropped stream from the last line received.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal, cast

import httpx

from ._errors import SlashinfraError
from ._shared import PROGRAMS

AGENT = str(PROGRAMS["agent"]["path"])
ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"
SESSION_TIMEOUT = 10.0
SESSION_POLL = 0.1
_AGENT_NOT_FOUND_EXIT = cast(int, PROGRAMS["agent"]["not_found_exit"])

AgentName = Literal["claude", "codex", "opencode"]
AgentState = Literal["working", "blocked", "done", "error"]

_STATES: tuple[str, ...] = ("working", "blocked", "done", "error")


@dataclass(frozen=True)
class AgentText:
    """One piece of the agent's text.

    Attributes:
        text: The text the agent wrote.
        type: Always `text`.

    Example:
        >>> for event in run.events():
        ...     if isinstance(event, AgentText):
        ...         print(event.text)
    """

    text: str
    type: Literal["text"] = "text"


@dataclass(frozen=True)
class AgentTool:
    """One tool call of the agent.

    Attributes:
        name: The agent's own tool name.
        input: The tool's input as the agent sent it.
        type: Always `tool`.

    Example:
        >>> [event.name for event in run.events() if isinstance(event, AgentTool)]
        ['Write']
    """

    name: str
    input: object
    type: Literal["tool"] = "tool"


@dataclass(frozen=True)
class AgentStatus:
    """A change of the state of the run.

    Attributes:
        state: `working`, `blocked`, `done` or `error`.
        type: Always `status`.

    Example:
        >>> [event.state for event in run.events() if isinstance(event, AgentStatus)]
        ['working', 'done']
    """

    state: AgentState
    type: Literal["status"] = "status"


@dataclass(frozen=True)
class AgentDone:
    """The last event of a run.

    Attributes:
        session: The agent's session, for `vm.agents.send`.
        exit_code: The exit code of the agent.
        type: Always `done`.

    Example:
        >>> done = [event for event in run.events() if isinstance(event, AgentDone)][-1]
        >>> done.exit_code
        0
    """

    session: str
    exit_code: int
    type: Literal["done"] = "done"


AgentEvent = AgentText | AgentTool | AgentStatus | AgentDone


@dataclass(frozen=True)
class AgentSessionInfo:
    """One agent session of an SVM, as the guest `agent` program reports it.

    Attributes:
        session: The agent's session id.
        agent: The coding agent of the session.
        state: The state of the last turn.
        name: The terminal that holds the run.
        cwd: The working directory of the run.
        updated_ms: The last change, as Unix epoch milliseconds.

    Example:
        >>> for session in vm.agents.sessions():
        ...     print(session.name, session.agent, session.state)
    """

    session: str
    agent: AgentName
    state: AgentState
    name: str
    cwd: str
    updated_ms: int


@dataclass(frozen=True)
class AgentRunResult:
    """The outcome of `AgentRun.wait`.

    Attributes:
        exit_code: The exit code of the agent.
        session: The agent's session.

    Example:
        >>> result = run.wait()
        >>> result.exit_code, result.session
        (0, 's-1')
    """

    exit_code: int
    session: str


class _Lines:
    def __init__(self) -> None:
        self._buffer = ""

    def feed(self, data: str) -> Iterator[str]:
        self._buffer += data
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            line = line.strip()
            if line:
                yield line

    def clear(self) -> None:
        self._buffer = ""


def _event(line: str) -> AgentEvent:
    try:
        value = json.loads(line)
    except json.JSONDecodeError as error:
        raise SlashinfraError(0, "invalid_response", "The agent stream carried invalid JSON.") from error
    if not isinstance(value, dict):
        raise SlashinfraError(0, "invalid_response", "The agent stream carried an invalid event.")
    kind = value.get("type")
    if kind == "text" and isinstance(value.get("text"), str):
        return AgentText(value["text"])
    if kind == "tool" and isinstance(value.get("name"), str):
        return AgentTool(value["name"], value.get("input"))
    if kind == "status" and value.get("state") in _STATES:
        return AgentStatus(cast(AgentState, value["state"]))
    code = value.get("exit_code")
    if (
        kind == "done"
        and isinstance(value.get("session"), str)
        and isinstance(code, int)
        and not isinstance(code, bool)
    ):
        return AgentDone(value["session"], code)
    raise SlashinfraError(0, "invalid_response", "The agent stream carried an invalid event.")


def _resumable(error: BaseException) -> bool:
    return isinstance(error, httpx.HTTPError) or getattr(error, "code", "") in ("stream_ended", "network_error")


def _run_name() -> str:
    return "agent-" + "".join(secrets.choice(ALPHABET) for _ in range(4))


def _follow_argv(name: str, received: int) -> list[str]:
    return [AGENT, "follow", name, "--from", str(received), "--json"]
