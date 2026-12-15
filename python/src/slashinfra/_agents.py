"""The coding agents of an SVM: runs in kept terminals, events, interrupts and sessions.

The guest `agent` program starts a run headless in a persistent terminal and
normalises Claude Code, Codex and opencode to one JSON Lines contract; this
module parses it and resumes a dropped stream from the last line received.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast

import httpx

from ._errors import NotFoundError, SlashinfraError

if TYPE_CHECKING:
    from ._svm._handle import AsyncSvm, Svm
    from ._svm._types import ExecEvent, ExecResult

AGENT = "/usr/local/bin/agent"
ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"
SESSION_TIMEOUT = 10.0
SESSION_POLL = 0.1
_AGENT_NOT_FOUND_EXIT = 3

AgentName = Literal["claude", "codex", "opencode"]
AgentState = Literal["working", "blocked", "done", "error"]

_AGENTS: tuple[str, ...] = ("claude", "codex", "opencode")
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


class AgentRun:
    """One agent run in a kept terminal: its events, completion and interrupt.

    Example:
        >>> run = vm.agents.run(agent="claude", prompt="Build a counter page")
        >>> for event in run.events():
        ...     if isinstance(event, AgentText):
        ...         print(event.text)
        >>> run.wait().exit_code
        0
    """

    def __init__(self, svm: Svm, name: str, session: str, source: _AgentSource) -> None:
        self._svm = svm
        self.name = name
        self.session = session
        self._source = source

    def events(self) -> Iterator[AgentEvent]:
        """Stream the run's events, from the first line a dropped stream missed.

        The stream ends after the `AgentDone` event.

        Returns:
            The events of the run.

        Example:
            >>> for event in run.events():
            ...     print(event.type)
        """
        return self._source.events()

    def wait(self) -> AgentRunResult:
        """Wait for the run to end.

        Returns:
            The exit code of the agent and its session.

        Example:
            >>> run.wait().session
            's-1'
        """
        return self._source.wait()

    def interrupt(self) -> None:
        """Stop the running turn; the session stays for `vm.agents.send`.

        Example:
            >>> run.interrupt()
        """
        _agent_checked(self._svm.exec([AGENT, "interrupt", self.name]))


class SvmAgents:
    """The coding agents of one SVM, run headless in kept terminals.

    Example:
        >>> run = vm.agents.run(agent="claude", prompt="Build a counter page")
        >>> for event in run.events():
        ...     if isinstance(event, AgentText):
        ...         print(event.text)
    """

    def __init__(self, svm: Svm) -> None:
        self._svm = svm

    def run(
        self,
        *,
        agent: AgentName,
        prompt: str,
        cwd: str | None = None,
        session: str | None = None,
    ) -> AgentRun:
        """Start a coding agent in a kept terminal and return its run.

        Args:
            agent: The coding agent to run.
            prompt: The prompt of the turn.
            cwd: The absolute working directory; the SVM home by default.
            session: Resume this session in the new run.

        Returns:
            The run, with the terminal name and the session.

        Raises:
            NotFoundError: The guest `agent` program has no such run.
            SlashinfraError: The agent program failed or its stream broke the contract.

        Example:
            >>> run = vm.agents.run(agent="claude", prompt="Build a counter page")
            >>> run.name.startswith("agent-")
            True
        """
        name = _run_name()
        argv = [AGENT, "run", "--agent", agent, "--name", name]
        if cwd is not None:
            argv.extend(["--cwd", cwd])
        if session is not None:
            argv.extend(["--session", session])
        argv.extend(["--json", "--", prompt])
        source = _AgentSource(self._svm, name, self._svm.exec_stream(argv))
        source.started()
        found = session if session is not None else self._wait_for_session(name)
        return AgentRun(self._svm, name, found, source)

    def send(self, session: str, prompt: str) -> AgentRun:
        """Send the next prompt of a session; the run keeps the session's terminal.

        Args:
            session: The session to resume.
            prompt: The prompt of the turn.

        Returns:
            The run of the new turn.

        Raises:
            NotFoundError: No session has that id.
            SlashinfraError: The agent program failed or its stream broke the contract.

        Example:
            >>> run = vm.agents.send("s-1", "Add a reset button")
            >>> run.wait().exit_code
            0
        """
        source = _AgentSource(self._svm, "", self._svm.exec_stream([AGENT, "send", session, "--json", "--", prompt]))
        source.started()
        found = next((row for row in self.sessions() if row.session == session), None)
        if found is None:
            raise SlashinfraError(0, "invalid_response", f"The agent session {session} has no run.")
        source.name = found.name
        return AgentRun(self._svm, found.name, session, source)

    def sessions(self) -> list[AgentSessionInfo]:
        """Return the agent sessions of the SVM, newest change first.

        Returns:
            One row per session.

        Raises:
            SlashinfraError: The agent program failed or its answer broke the contract.

        Example:
            >>> [session.state for session in vm.agents.sessions()]
            ['done']
        """
        return _sessions(_agent_checked(self._svm.exec([AGENT, "sessions", "--json"])).stdout)

    def _wait_for_session(self, name: str) -> str:
        deadline = time.monotonic() + SESSION_TIMEOUT
        while True:
            found = next((row for row in self.sessions() if row.name == name), None)
            if found is not None:
                return found.session
            if time.monotonic() >= deadline:
                raise SlashinfraError(0, "agent_session", f"The agent run {name} did not report a session.")
            time.sleep(SESSION_POLL)


class AsyncAgentRun:
    """One agent run of an AsyncSvm.

    Example:
        >>> run = await vm.agents.run(agent="claude", prompt="Build a counter page")
        >>> async for event in run.events():
        ...     print(event.type)
        >>> (await run.wait()).exit_code
        0
    """

    def __init__(self, svm: AsyncSvm, name: str, session: str, source: _AsyncAgentSource) -> None:
        self._svm = svm
        self.name = name
        self.session = session
        self._source = source

    def events(self) -> AsyncIterator[AgentEvent]:
        """Stream the run's events, from the first line a dropped stream missed.

        Returns:
            An async iterator of the run's events.

        Example:
            >>> async for event in run.events():
            ...     print(event.type)
        """
        return self._source.events()

    async def wait(self) -> AgentRunResult:
        """Wait for the run to end.

        Returns:
            The exit code of the agent and its session.

        Example:
            >>> (await run.wait()).session
            's-1'
        """
        return await self._source.wait()

    async def interrupt(self) -> None:
        """Stop the running turn; the session stays for `vm.agents.send`.

        Example:
            >>> await run.interrupt()
        """
        _agent_checked(await self._svm.exec([AGENT, "interrupt", self.name]))


class AsyncSvmAgents:
    """The coding agents of one AsyncSvm.

    Example:
        >>> run = await vm.agents.run(agent="claude", prompt="Build a counter page")
        >>> async for event in run.events():
        ...     print(event.type)
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm

    async def run(
        self,
        *,
        agent: AgentName,
        prompt: str,
        cwd: str | None = None,
        session: str | None = None,
    ) -> AsyncAgentRun:
        """Start a coding agent in a kept terminal and return its run.

        Args:
            agent: The coding agent to run.
            prompt: The prompt of the turn.
            cwd: The absolute working directory; the SVM home by default.
            session: Resume this session in the new run.

        Returns:
            The run, with the terminal name and the session.

        Raises:
            NotFoundError: The guest `agent` program has no such run.
            SlashinfraError: The agent program failed or its stream broke the contract.

        Example:
            >>> run = await vm.agents.run(agent="claude", prompt="Build a counter page")
            >>> run.name.startswith("agent-")
            True
        """
        name = _run_name()
        argv = [AGENT, "run", "--agent", agent, "--name", name]
        if cwd is not None:
            argv.extend(["--cwd", cwd])
        if session is not None:
            argv.extend(["--session", session])
        argv.extend(["--json", "--", prompt])
        source = _AsyncAgentSource(self._svm, name, self._svm.exec_stream(argv))
        await source.started()
        found = session if session is not None else await self._wait_for_session(name)
        return AsyncAgentRun(self._svm, name, found, source)

    async def send(self, session: str, prompt: str) -> AsyncAgentRun:
        """Send the next prompt of a session; the run keeps the session's terminal.

        Args:
            session: The session to resume.
            prompt: The prompt of the turn.

        Returns:
            The run of the new turn.

        Raises:
            NotFoundError: No session has that id.
            SlashinfraError: The agent program failed or its stream broke the contract.

        Example:
            >>> run = await vm.agents.send("s-1", "Add a reset button")
            >>> (await run.wait()).exit_code
            0
        """
        source = _AsyncAgentSource(
            self._svm,
            "",
            self._svm.exec_stream([AGENT, "send", session, "--json", "--", prompt]),
        )
        await source.started()
        found = next((row for row in await self.sessions() if row.session == session), None)
        if found is None:
            raise SlashinfraError(0, "invalid_response", f"The agent session {session} has no run.")
        source.name = found.name
        return AsyncAgentRun(self._svm, found.name, session, source)

    async def sessions(self) -> list[AgentSessionInfo]:
        """Return the agent sessions of the SVM, newest change first.

        Returns:
            One row per session.

        Raises:
            SlashinfraError: The agent program failed or its answer broke the contract.

        Example:
            >>> [session.state for session in await vm.agents.sessions()]
            ['done']
        """
        result = await self._svm.exec([AGENT, "sessions", "--json"])
        return _sessions(_agent_checked(result).stdout)

    async def _wait_for_session(self, name: str) -> str:
        deadline = time.monotonic() + SESSION_TIMEOUT
        while True:
            found = next((row for row in await self.sessions() if row.name == name), None)
            if found is not None:
                return found.session
            if time.monotonic() >= deadline:
                raise SlashinfraError(0, "agent_session", f"The agent run {name} did not report a session.")
            await asyncio.sleep(SESSION_POLL)


class _AgentSource:
    def __init__(self, svm: Svm, name: str, initial: Iterator[ExecEvent]) -> None:
        self._svm = svm
        self._name = name
        self._iterator = self._walk(initial)
        self._lines = _Lines()
        self._first: AgentEvent | None = None
        self._done: AgentRunResult | None = None
        self._received = 0
        self._stderr = ""
        self._begun = False

    @property
    def name(self) -> str:
        return self._name

    @name.setter
    def name(self, name: str) -> None:
        self._name = name

    def started(self) -> None:
        try:
            self._first = next(self._iterator)
        except StopIteration as error:
            raise SlashinfraError(0, "agent_failed", self._message("The agent run ended before it started.")) from error

    def events(self) -> Iterator[AgentEvent]:
        if self._first is not None:
            first = self._first
            self._first = None
            yield first
        yield from self._iterator

    def wait(self) -> AgentRunResult:
        for event in self.events():
            if isinstance(event, AgentDone):
                return AgentRunResult(event.exit_code, event.session)
        if self._done is None:
            raise SlashinfraError(0, "stream_ended", "The agent stream ended before its done event.")
        return self._done

    def _walk(self, stream: Iterator[ExecEvent]) -> Iterator[AgentEvent]:
        from ._svm._types import ExecExit, ExecOutput  # noqa: PLC0415 - avoids an import cycle

        current = stream
        while True:
            exit_code: int | None = None
            timed_out = False
            try:
                for chunk in current:
                    if isinstance(chunk, ExecOutput):
                        if chunk.type == "stdout":
                            for event in self._buffer(chunk.data):
                                yield event
                                if isinstance(event, AgentDone):
                                    return
                        else:
                            self._stderr += chunk.data
                    elif isinstance(chunk, ExecExit):
                        exit_code = chunk.exit_code
                        timed_out = chunk.timed_out
            except (httpx.HTTPError, SlashinfraError) as error:
                if not self._begun or not _resumable(error):
                    raise
                self._lines.clear()
            if exit_code is not None and exit_code != 0 and not timed_out:
                message = self._message(f"agent exited with {exit_code}.")
                if exit_code == _AGENT_NOT_FOUND_EXIT:
                    raise NotFoundError(404, "not_found", message)
                raise SlashinfraError(0, "agent_failed", message)
            current = self._svm.exec_stream(_follow_argv(self._name, self._received))

    def _buffer(self, data: str) -> Iterator[AgentEvent]:
        for line in self._lines.feed(data):
            event = _event(line)
            self._begun = True
            self._received += 1
            if isinstance(event, AgentDone):
                self._done = AgentRunResult(event.exit_code, event.session)
            yield event
            if isinstance(event, AgentDone):
                return

    def _message(self, fallback: str) -> str:
        return self._stderr.strip() or fallback


class _AsyncAgentSource:
    def __init__(self, svm: AsyncSvm, name: str, initial: AsyncIterator[ExecEvent]) -> None:
        self._svm = svm
        self._name = name
        self._iterator = self._walk(initial)
        self._lines = _Lines()
        self._first: AgentEvent | None = None
        self._done: AgentRunResult | None = None
        self._received = 0
        self._stderr = ""
        self._begun = False

    @property
    def name(self) -> str:
        return self._name

    @name.setter
    def name(self, name: str) -> None:
        self._name = name

    async def started(self) -> None:
        try:
            self._first = await anext(self._iterator)
        except StopAsyncIteration as error:
            raise SlashinfraError(0, "agent_failed", self._message("The agent run ended before it started.")) from error

    async def events(self) -> AsyncIterator[AgentEvent]:
        if self._first is not None:
            first = self._first
            self._first = None
            yield first
        async for event in self._iterator:
            yield event

    async def wait(self) -> AgentRunResult:
        async for event in self.events():
            if isinstance(event, AgentDone):
                return AgentRunResult(event.exit_code, event.session)
        if self._done is None:
            raise SlashinfraError(0, "stream_ended", "The agent stream ended before its done event.")
        return self._done

    async def _walk(self, stream: AsyncIterator[ExecEvent]) -> AsyncIterator[AgentEvent]:
        from ._svm._types import ExecExit, ExecOutput  # noqa: PLC0415 - avoids an import cycle

        current = stream
        while True:
            exit_code: int | None = None
            timed_out = False
            try:
                async for chunk in current:
                    if isinstance(chunk, ExecOutput):
                        if chunk.type == "stdout":
                            for event in self._buffer(chunk.data):
                                yield event
                                if isinstance(event, AgentDone):
                                    return
                        else:
                            self._stderr += chunk.data
                    elif isinstance(chunk, ExecExit):
                        exit_code = chunk.exit_code
                        timed_out = chunk.timed_out
            except (httpx.HTTPError, SlashinfraError) as error:
                if not self._begun or not _resumable(error):
                    raise
                self._lines.clear()
            if exit_code is not None and exit_code != 0 and not timed_out:
                message = self._message(f"agent exited with {exit_code}.")
                if exit_code == _AGENT_NOT_FOUND_EXIT:
                    raise NotFoundError(404, "not_found", message)
                raise SlashinfraError(0, "agent_failed", message)
            current = self._svm.exec_stream(_follow_argv(self._name, self._received))

    def _buffer(self, data: str) -> Iterator[AgentEvent]:
        for line in self._lines.feed(data):
            event = _event(line)
            self._begun = True
            self._received += 1
            if isinstance(event, AgentDone):
                self._done = AgentRunResult(event.exit_code, event.session)
            yield event
            if isinstance(event, AgentDone):
                return

    def _message(self, fallback: str) -> str:
        return self._stderr.strip() or fallback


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


def _sessions(text: str) -> list[AgentSessionInfo]:
    try:
        value = json.loads(text)
    except json.JSONDecodeError as error:
        raise SlashinfraError(0, "invalid_response", "agent sessions did not return JSON.") from error
    if not isinstance(value, list):
        raise SlashinfraError(0, "invalid_response", "agent sessions returned an invalid list.")
    return [_session(row) for row in value]


def _session(value: object) -> AgentSessionInfo:
    if not isinstance(value, dict):
        raise SlashinfraError(0, "invalid_response", "agent sessions returned an invalid session.")
    session = value.get("session")
    agent = value.get("agent")
    state = value.get("state")
    name = value.get("name")
    cwd = value.get("cwd")
    updated_ms = value.get("updated_ms")
    if (
        not isinstance(session, str)
        or agent not in _AGENTS
        or state not in _STATES
        or not isinstance(name, str)
        or not isinstance(cwd, str)
        or not isinstance(updated_ms, int)
        or isinstance(updated_ms, bool)
    ):
        raise SlashinfraError(0, "invalid_response", "agent sessions returned an invalid session.")
    return AgentSessionInfo(session, cast(AgentName, agent), cast(AgentState, state), name, cwd, updated_ms)


def _agent_checked(result: ExecResult) -> ExecResult:
    if result.exit_code == 0:
        return result
    message = result.stderr.strip() or result.stdout.strip() or f"agent exited with {result.exit_code}."
    if result.exit_code == _AGENT_NOT_FOUND_EXIT:
        raise NotFoundError(404, "not_found", message)
    raise SlashinfraError(0, "agent_failed", message)


def _resumable(error: BaseException) -> bool:
    return isinstance(error, httpx.HTTPError) or getattr(error, "code", "") in ("stream_ended", "network_error")


def _run_name() -> str:
    return "agent-" + "".join(secrets.choice(ALPHABET) for _ in range(4))


def _follow_argv(name: str, received: int) -> list[str]:
    return [AGENT, "follow", name, "--from", str(received), "--json"]
