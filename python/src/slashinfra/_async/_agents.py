"""The async coding-agent clients of one SVM."""

from __future__ import annotations

import collections.abc
import time
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

import httpx

from slashinfra import _program
from slashinfra._agents import (
    _AGENT_NOT_FOUND_EXIT,
    AGENT,
    SESSION_POLL,
    SESSION_TIMEOUT,
    AgentDone,
    AgentEvent,
    AgentName,
    AgentRunResult,
    AgentSessionInfo,
    _event,
    _follow_argv,
    _Lines,
    _resumable,
    _run_name,
)
from slashinfra._errors import NotFoundError, SlashinfraError
from slashinfra._wait import AsyncSleep

if TYPE_CHECKING:
    from slashinfra._async._svm._handle import AsyncSvm
    from slashinfra._svm_types import ExecEvent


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
        _program.require_ok(await self._svm.exec([AGENT, "interrupt", self.name]), "agent")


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
        return _program.parse_agent_sessions(
            _program.require_ok(await self._svm.exec([AGENT, "sessions", "--json"]), "agent").stdout
        )

    async def _wait_for_session(self, name: str) -> str:
        deadline = time.monotonic() + SESSION_TIMEOUT
        while True:
            found = next((row for row in await self.sessions() if row.name == name), None)
            if found is not None:
                return found.session
            if time.monotonic() >= deadline:
                raise SlashinfraError(0, "agent_session", f"The agent run {name} did not report a session.")
            await AsyncSleep(SESSION_POLL)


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
        from slashinfra._svm_types import ExecExit, ExecOutput  # noqa: PLC0415 - avoids an import cycle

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

    def _buffer(self, data: str) -> collections.abc.Iterator[AgentEvent]:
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
