"""The shared base of the sync and async SVM handles: the origin, exec, and the files and jobs wiring."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, AbstractContextManager
from urllib.parse import urlsplit

import httpx

from slashinfra import _core

from ._exec import _acollect_exec, _aexec_events, _collect_exec, _exec_events, _exec_spec
from ._files import AsyncSvmFiles, SvmFiles
from ._jobs import AsyncSvmJobs, SvmJobs
from ._types import ExecEvent, ExecResult


class _SvmBase:
    def __init__(self, origin: str) -> None:
        self._origin = origin
        self.files = SvmFiles(self)
        self.jobs = SvmJobs(self)

    @property
    def url(self) -> str:
        """The origin of the SVM API, such as `https://6f1c0f0e8a.slashinfra.dev`.

        Example:
            >>> vm.url
            'https://6f1c0f0e8a.slashinfra.dev'
        """
        return self._origin

    @property
    def host(self) -> str:
        """The host name of the SVM, such as `6f1c0f0e8a.slashinfra.dev`.

        Example:
            >>> vm.host
            '6f1c0f0e8a.slashinfra.dev'
        """
        host = urlsplit(self._origin).hostname
        if host is None:
            raise ValueError("the SVM URL has no host name")  # noqa: TRY003 - public error copy
        return host

    def _spec(  # noqa: PLR0913 - one argument per request field
        self,
        method: str,
        path: str,
        *,
        query: Sequence[tuple[str, str]] = (),
        content: bytes | None = None,
        accept: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> _core.RequestSpec:
        raise NotImplementedError

    def _send(self, spec: _core.RequestSpec, *, timeout: float | None = None) -> httpx.Response:
        raise NotImplementedError

    def _stream(self, spec: _core.RequestSpec, *, retry: bool = True) -> AbstractContextManager[httpx.Response]:
        raise NotImplementedError

    def exec(  # noqa: PLR0913 - one argument per exec option
        self,
        command: str | Sequence[str],
        *,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
        stdin: str | bytes | None = None,
        timeout: float | None = None,
        user: str | None = None,
    ) -> ExecResult:
        """Run a program and collect its output.

        Args:
            command: A shell script, or an argv list; a relative program is found in PATH.
            cwd: The absolute working directory; `/home/user` when omitted.
            env: Variables for this process only.
            stdin: The standard input.
            timeout: The time limit in seconds, 1 to 30; rounded up to whole seconds.
            user: Run as this user, a name or uid in the SVM; the image's user or the default user otherwise.

        Returns:
            The exit code and the collected output; a non-zero exit does not raise.

        Raises:
            ValueError: The timeout is outside 1 to 30 seconds.
            SlashinfraError: The stream ended without an exit event.

        Example:
            >>> vm.exec("echo hi").stdout
            'hi\\n'
        """
        return _collect_exec(self.exec_stream(command, cwd=cwd, env=env, stdin=stdin, timeout=timeout, user=user))

    def exec_stream(  # noqa: PLR0913 - one argument per exec option
        self,
        command: str | Sequence[str],
        *,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
        stdin: str | bytes | None = None,
        timeout: float | None = None,
        user: str | None = None,
    ) -> Iterator[ExecEvent]:
        """Stream a program's output as server-sent events.

        Args:
            command: A shell script, or an argv list; a relative program is found in PATH.
            cwd: The absolute working directory; `/home/user` when omitted.
            env: Variables for this process only.
            stdin: The standard input.
            timeout: The time limit in seconds, 1 to 30; rounded up to whole seconds.
            user: Run as this user, a name or uid in the SVM; the image's user or the default user otherwise.

        Yields:
            Output chunks, then exactly one exit event.

        Raises:
            ValueError: The timeout is outside 1 to 30 seconds.
            SlashinfraError: The stream ended without an exit event.

        Example:
            >>> for event in vm.exec_stream("echo hi"):
            ...     print(event.type, getattr(event, "data", ""))
        """
        request = _core.build_exec_request(command, cwd=cwd, env=env, stdin=stdin, timeout=timeout, user=user)
        spec = _exec_spec(self, request)
        with self._stream(spec) as response:
            _core.svm_checked(response)
            yield from _exec_events(response.iter_bytes())


class _AsyncSvmBase:
    def __init__(self, origin: str) -> None:
        self._origin = origin
        self.files = AsyncSvmFiles(self)
        self.jobs = AsyncSvmJobs(self)

    @property
    def url(self) -> str:
        """The origin of the SVM API, such as `https://6f1c0f0e8a.slashinfra.dev`.

        Example:
            >>> vm.url
            'https://6f1c0f0e8a.slashinfra.dev'
        """
        return self._origin

    @property
    def host(self) -> str:
        """The host name of the SVM, such as `6f1c0f0e8a.slashinfra.dev`.

        Example:
            >>> vm.host
            '6f1c0f0e8a.slashinfra.dev'
        """
        host = urlsplit(self._origin).hostname
        if host is None:
            raise ValueError("the SVM URL has no host name")  # noqa: TRY003 - public error copy
        return host

    def _spec(  # noqa: PLR0913 - one argument per request field
        self,
        method: str,
        path: str,
        *,
        query: Sequence[tuple[str, str]] = (),
        content: bytes | None = None,
        accept: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> _core.RequestSpec:
        raise NotImplementedError

    async def _send(self, spec: _core.RequestSpec, *, timeout: float | None = None) -> httpx.Response:
        raise NotImplementedError

    def _stream(self, spec: _core.RequestSpec, *, retry: bool = True) -> AbstractAsyncContextManager[httpx.Response]:
        raise NotImplementedError

    async def exec(  # noqa: PLR0913 - one argument per exec option
        self,
        command: str | Sequence[str],
        *,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
        stdin: str | bytes | None = None,
        timeout: float | None = None,
        user: str | None = None,
    ) -> ExecResult:
        """Run a program and collect its output.

        Args:
            command: A shell script, or an argv list; a relative program is found in PATH.
            cwd: The absolute working directory; `/home/user` when omitted.
            env: Variables for this process only.
            stdin: The standard input.
            timeout: The time limit in seconds, 1 to 30; rounded up to whole seconds.
            user: Run as this user, a name or uid in the SVM; the image's user or the default user otherwise.

        Returns:
            The exit code and the collected output; a non-zero exit does not raise.

        Raises:
            ValueError: The timeout is outside 1 to 30 seconds.
            SlashinfraError: The stream ended without an exit event.

        Example:
            >>> (await vm.exec("echo hi")).stdout
            'hi\\n'
        """
        return await _acollect_exec(
            self.exec_stream(command, cwd=cwd, env=env, stdin=stdin, timeout=timeout, user=user)
        )

    async def exec_stream(  # noqa: PLR0913 - one argument per exec option
        self,
        command: str | Sequence[str],
        *,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
        stdin: str | bytes | None = None,
        timeout: float | None = None,
        user: str | None = None,
    ) -> AsyncIterator[ExecEvent]:
        """Stream a program's output as server-sent events.

        Args:
            command: A shell script, or an argv list; a relative program is found in PATH.
            cwd: The absolute working directory; `/home/user` when omitted.
            env: Variables for this process only.
            stdin: The standard input.
            timeout: The time limit in seconds, 1 to 30; rounded up to whole seconds.
            user: Run as this user, a name or uid in the SVM; the image's user or the default user otherwise.

        Yields:
            Output chunks, then exactly one exit event.

        Raises:
            ValueError: The timeout is outside 1 to 30 seconds.
            SlashinfraError: The stream ended without an exit event.

        Example:
            >>> async for event in vm.exec_stream("echo hi"):
            ...     print(event.type)
        """
        request = _core.build_exec_request(command, cwd=cwd, env=env, stdin=stdin, timeout=timeout, user=user)
        spec = _exec_spec(self, request)
        async with self._stream(spec) as response:
            _core.svm_checked(response)
            async for event in _aexec_events(response.aiter_bytes()):
                yield event
