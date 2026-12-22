"""The supervised services of one SVM."""

from __future__ import annotations

import builtins
import time
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Literal

from slashinfra import _core, _program
from slashinfra._errors import SlashinfraError
from slashinfra._svm_types import ExecResult, Service
from slashinfra._wait import AsyncSleep

if TYPE_CHECKING:
    from ._handle import AsyncSvm

_WAIT_INTERVAL_S = 0.25
_WAIT_TIMEOUT_SUMMARY = "The state did not change in time."
_WAIT_TIMEOUT_FIX = "Wait again."


class AsyncSvmServices:
    """The supervised services of one SVM, for AsyncSvm.

    Example:
        >>> service = await vm.services.add("web", ["npm", "start"], port=3000)
        >>> service.state
        'running'
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm

    async def add(  # noqa: PLR0913 - public API
        self,
        name: str,
        command: str | Sequence[str],
        *,
        port: int | None = None,
        dir: str | None = None,
        env: Mapping[str, str] | None = None,
        needs: Sequence[str] | None = None,
        stop_signal: Literal["TERM", "INT"] | None = None,
        timeout: float = 60.0,
    ) -> Service:
        """Add or replace a service and start it.

        A service of the same name is replaced. A call whose command, port,
        directory, environment and needs match the stored definition keeps a
        running service as it is. When `port` is given, the call returns only
        once the port accepts connections.

        Args:
            name: The service name.
            command: A shell script run with `bash -c`, or an argv list.
            port: The TCP port the service listens on.
            dir: The working directory; the home directory when omitted.
            env: The environment variables of the service.
            needs: The services that must run before this one starts.
            stop_signal: The leader's first signal at a stop: `TERM` (default) or `INT`.
            timeout: The longest wait for the port to accept connections, in seconds.

        Returns:
            The service after the change.

        Raises:
            SlashinfraError: `svc` refused, with its message; `wait_timeout` when the
                port does not accept connections within `timeout`.

        Example:
            >>> (await vm.services.add("web", "npm start", port=3000)).state
            'running'
        """
        return await self._add(name, command, port, dir, env, needs, stop_signal, timeout)

    async def list(self) -> builtins.list[Service]:
        """Return the services of the SVM.

        Returns:
            The services, by name.

        Example:
            >>> [service.name for service in await vm.services.list()]
            ['web']
        """
        return _parse_services(await self._svm.exec(_list_argv()))

    async def get(self, name: str) -> Service:
        """Return one service by name.

        Args:
            name: The service name.

        Returns:
            The service.

        Example:
            >>> (await vm.services.get("web")).port
            3000
        """
        return _parse_service(await self._svm.exec(_get_argv(name)))

    async def start(self, name: str) -> Service:
        """Start a service now and after every wake.

        Args:
            name: The service name.

        Returns:
            The service after the change.

        Example:
            >>> (await vm.services.start("web")).state
            'running'
        """
        return await self._change("start", name)

    async def stop(self, name: str) -> Service:
        """Stop a service; it stays stopped across sleep and wake.

        Args:
            name: The service name.

        Returns:
            The service after the change.

        Example:
            >>> (await vm.services.stop("web")).state
            'stopped'
        """
        return await self._change("stop", name)

    async def restart(self, name: str) -> Service:
        """Restart a service and wait until it runs again.

        Args:
            name: The service name.

        Returns:
            The service after the change.

        Example:
            >>> (await vm.services.restart("web")).restarts
            1
        """
        return await self._change("restart", name)

    async def remove(self, name: str) -> None:
        """Remove a service definition and stop the service.

        Args:
            name: The service name.

        Example:
            >>> await vm.services.remove("web")
        """
        _program.require_ok(await self._svm.exec(_remove_argv(name)), "svc")

    async def logs(self, name: str) -> str:
        """Return the log of a service.

        Args:
            name: The service name.

        Returns:
            The whole log so far.

        Example:
            >>> await vm.services.logs("web")
            'listening on 3000\\n'
        """
        return _parse_service_logs(await self._svm.exec(_logs_argv(name)))

    async def _add(  # noqa: PLR0913, PLR0917 - one argument per service field
        self,
        name: str,
        command: str | Sequence[str],
        port: int | None,
        dir: str | None,
        env: Mapping[str, str] | None,
        needs: Sequence[str] | None,
        stop_signal: Literal["TERM", "INT"] | None,
        timeout: float,
    ) -> Service:
        program = _core.program_argv(command, "services.add")
        add_argv = _add_argv(name, command, port, dir, env, needs, stop_signal)
        existing = next((service for service in await self.list() if service.name == name), None)
        if existing is not None and _same_definition(existing, program, port, dir, env, needs, stop_signal):
            if existing.state == "running":
                return existing
            if existing.state in ("starting", "backoff") and port is not None:
                return await self._wait_running(name, timeout)
        if existing is not None:
            _program.require_ok(await self._svm.exec(_remove_argv(name)), "svc")
        _program.require_ok(await self._svm.exec(add_argv), "svc")
        if port is not None:
            return await self._wait_running(name, timeout)
        return await self.get(name)

    async def _wait_running(self, name: str, timeout: float) -> Service:
        deadline = time.monotonic() + timeout
        while True:
            service = await self.get(name)
            if service.state == "running":
                return service
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise SlashinfraError(408, "wait_timeout", _WAIT_TIMEOUT_SUMMARY, fix=_WAIT_TIMEOUT_FIX)
            await AsyncSleep(min(_WAIT_INTERVAL_S, remaining))

    async def _change(self, action: str, name: str) -> Service:
        _program.require_ok(await self._svm.exec(_change_argv(action, name)), "svc")
        return await self.get(name)


def _same_definition(  # noqa: PLR0913, PLR0917 - one argument per service field
    service: Service,
    program: Sequence[str],
    port: int | None,
    dir: str | None,
    env: Mapping[str, str] | None,
    needs: Sequence[str] | None,
    stop_signal: Literal["TERM", "INT"] | None,
) -> bool:
    return (
        stop_signal is None
        and service.command == list(program)
        and service.port == port
        and service.dir == dir
        and service.env == dict(env or {})
        and service.needs == list(needs or [])
    )


def _add_argv(  # noqa: PLR0913, PLR0917 - one argument per service field
    name: str,
    command: str | Sequence[str],
    port: int | None,
    dir: str | None,
    env: Mapping[str, str] | None,
    needs: Sequence[str] | None,
    stop_signal: Literal["TERM", "INT"] | None,
) -> builtins.list[str]:
    argv = [_program.SVC, "add", name]
    if port is not None:
        argv.extend(["--port", str(port)])
    if dir is not None:
        argv.extend(["--dir", dir])
    if env is not None:
        for key, value in env.items():
            argv.extend(["--env", f"{key}={value}"])
    if needs:
        argv.extend(["--needs", ",".join(needs)])
    if stop_signal is not None:
        argv.extend(["--stop-signal", stop_signal])
    argv.append("--")
    argv.extend(_core.program_argv(command, "services.add"))
    return argv


def _list_argv() -> builtins.list[str]:
    return [_program.SVC, "ls", "--json"]


def _get_argv(name: str) -> builtins.list[str]:
    return [_program.SVC, "get", name, "--json"]


def _change_argv(action: str, name: str) -> builtins.list[str]:
    return [_program.SVC, action, name]


def _remove_argv(name: str) -> builtins.list[str]:
    return [_program.SVC, "rm", name]


def _logs_argv(name: str) -> builtins.list[str]:
    return [_program.SVC, "logs", name]


def _require_ok(result: ExecResult) -> ExecResult:
    return _program.require_ok(result, "svc")


def _parse_services(result: ExecResult) -> builtins.list[Service]:
    return _program.parse_services(_require_ok(result).stdout)


def _parse_service(result: ExecResult) -> Service:
    return _program.parse_service(_require_ok(result).stdout)


def _parse_service_logs(result: ExecResult) -> str:
    return _require_ok(result).stdout


def _svc_checked(result: ExecResult) -> ExecResult:
    return _program.require_ok(result, "svc")
