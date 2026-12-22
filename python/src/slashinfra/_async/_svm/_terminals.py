"""The persistent terminals of one SVM and the attach stream."""

from __future__ import annotations

import builtins
import math
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from slashinfra import _core, _program
from slashinfra._svm_stream import TerminalStream
from slashinfra._svm_types import ExecResult, TerminalInfo

if TYPE_CHECKING:
    from ._handle import AsyncSvm


class AsyncTerminal:
    """One persistent terminal of an SVM, for AsyncSvm.

    Example:
        >>> terminal = await vm.terminals.create(name="dev", command="npm run dev")
        >>> await terminal.send("npm test")
    """

    def __init__(self, svm: AsyncSvm, info: TerminalInfo) -> None:
        self._svm = svm
        self.info = info
        self.name = info.name

    async def read(self, *, lines: int | None = None) -> str:
        """Return the screen and history of the terminal as text.

        Args:
            lines: Only the last lines, when given.

        Returns:
            The screen text.

        Example:
            >>> await terminal.read(lines=50)
            '...'
        """
        return _parse_read(await self._svm.exec(_read_argv(self.name, lines)))

    async def send(self, text: str) -> None:
        """Paste text into the terminal and press enter.

        Args:
            text: The text to send.

        Example:
            >>> await terminal.send("npm test")
        """
        _program.require_ok(await self._svm.exec(_send_argv(self.name, text)), "terminal")

    async def keys(self, keys: Sequence[str]) -> None:
        """Press keys in the terminal, such as `enter`, `ctrl+c` or `up`.

        Args:
            keys: The key names.

        Example:
            >>> await terminal.keys(["ctrl+c"])
        """
        _program.require_ok(await self._svm.exec(_keys_argv(self.name, keys)), "terminal")

    async def wait(self, *, output: str | None = None, timeout: float | None = None) -> None:
        """Wait until the terminal is idle, or until the output text is printed.

        Args:
            output: Wait until this text is printed.
            timeout: The longest time to wait in seconds; rounded up to whole seconds.

        Example:
            >>> await terminal.wait(output="ready", timeout=60)
        """
        _program.require_ok(await self._svm.exec(_wait_argv(self.name, output, timeout)), "terminal")

    async def kill(self) -> None:
        """End the program of the terminal.

        Example:
            >>> await terminal.kill()
        """
        _program.require_ok(await self._svm.exec(_kill_argv(self.name)), "terminal")

    async def remove(self) -> None:
        """Remove an exited terminal.

        Example:
            >>> await terminal.remove()
        """
        _program.require_ok(await self._svm.exec(_remove_argv(self.name)), "terminal")

    def attach(self) -> TerminalStream:
        """Attach to this terminal as a byte stream; closing it detaches.

        Returns:
            The stream to use as `async with`.

        Example:
            >>> async with terminal.attach() as stream:
            ...     stream.write("ls\\r")
        """
        return TerminalStream(
            self._svm._origin, self.name, lambda: self._svm._client._auth.host_token(self._svm._origin)
        )


class AsyncSvmTerminals:
    """The persistent terminals of one SVM, for AsyncSvm.

    Example:
        >>> terminal = await vm.terminals.create(name="dev", command="npm run dev")
        >>> await terminal.send("echo ready")
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm

    async def create(
        self,
        *,
        name: str | None = None,
        command: str | Sequence[str] | None = None,
        cwd: str | None = None,
        labels: Mapping[str, str] | None = None,
    ) -> AsyncTerminal:
        """Create a terminal and read it back.

        Args:
            name: The terminal name; the program picks one when omitted.
            command: A shell script run with `bash -c`, or an argv list; a login shell by default.
            cwd: The absolute working directory; the home directory by default.
            labels: The labels of the terminal, for `list(label=...)`.

        Returns:
            A handle of the new terminal.

        Raises:
            SlashinfraError: The guest `terminal` program refused, with its message.

        Example:
            >>> (await vm.terminals.create(name="dev", command=["claude"])).info.state
            'running'
        """
        result = await self._svm.exec(_create_argv(name, command, cwd, labels))
        return await self.get(_parse_created_name(result))

    async def list(self, *, label: Mapping[str, str] | None = None) -> builtins.list[TerminalInfo]:
        """Return the persistent terminals, optionally only those carrying a label.

        Args:
            label: Label filters, ANDed; each becomes a `--label <key>=<value>`.

        Returns:
            One info per terminal.

        Example:
            >>> [info.name for info in await vm.terminals.list(label={"team": "core"})]
            ['dev']
        """
        return _parse_infos(await self._svm.exec(_list_argv(label)))

    async def get(self, name: str) -> AsyncTerminal:
        """Return one terminal by name as a handle.

        Args:
            name: The terminal name.

        Returns:
            A handle of the terminal.

        Raises:
            NotFoundError: No terminal has that name.

        Example:
            >>> await (await vm.terminals.get("dev")).read()
            '...'
        """
        return AsyncTerminal(self._svm, _parse_info(await self._svm.exec(_get_argv(name))))

    def attach(self, name: str) -> TerminalStream:
        """Attach to a terminal by name as a byte stream; a missing name creates it with a login shell.

        Args:
            name: The terminal name.

        Returns:
            The stream to use as `async with`.

        Example:
            >>> async with vm.terminals.attach("dev") as stream:
            ...     stream.write("ls\\r")
        """
        return TerminalStream(self._svm._origin, name, lambda: self._svm._client._auth.host_token(self._svm._origin))


def _read_argv(name: str, lines: int | None) -> builtins.list[str]:
    argv = [_program.TERMINAL, "read", name]
    if lines is not None:
        argv.extend(["--lines", str(lines)])
    return argv


def _send_argv(name: str, text: str) -> builtins.list[str]:
    return [_program.TERMINAL, "send", name, text]


def _keys_argv(name: str, keys: Sequence[str]) -> builtins.list[str]:
    argv = list(keys)
    if not argv:
        raise ValueError("terminals.keys needs at least one key")  # noqa: TRY003 - public error copy
    return [_program.TERMINAL, "keys", name, *argv]


def _wait_argv(name: str, output: str | None, timeout: float | None) -> builtins.list[str]:
    argv = [_program.TERMINAL, "wait", name]
    if output is not None:
        argv.extend(["--output", output])
    if timeout is not None:
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be a positive number of seconds")  # noqa: TRY003 - public error copy
        argv.extend(["--timeout", str(_core.whole_seconds(timeout))])
    return argv


def _kill_argv(name: str) -> builtins.list[str]:
    return [_program.TERMINAL, "kill", name]


def _remove_argv(name: str) -> builtins.list[str]:
    return [_program.TERMINAL, "rm", name]


def _create_argv(
    name: str | None,
    command: str | Sequence[str] | None,
    cwd: str | None,
    labels: Mapping[str, str] | None,
) -> builtins.list[str]:
    argv = [_program.TERMINAL, "new"]
    if name is not None:
        argv.extend(["--name", name])
    if cwd is not None:
        argv.extend(["--cwd", cwd])
    if labels is not None:
        for key, value in labels.items():
            argv.extend(["--label", f"{key}={value}"])
    if command is not None:
        argv.append("--")
        argv.extend(_core.program_argv(command, "terminals.create"))
    return argv


def _list_argv(label: Mapping[str, str] | None) -> builtins.list[str]:
    argv = [_program.TERMINAL, "ls"]
    if label is not None:
        for key, value in label.items():
            argv.extend(["--label", f"{key}={value}"])
    argv.append("--json")
    return argv


def _get_argv(name: str) -> builtins.list[str]:
    return [_program.TERMINAL, "get", name, "--json"]


def _require_ok(result: ExecResult) -> ExecResult:
    return _program.require_ok(result, "terminal")


def _parse_read(result: ExecResult) -> str:
    return _require_ok(result).stdout


def _parse_created_name(result: ExecResult) -> str:
    return _program.parse_terminal_created(_require_ok(result).stdout)


def _parse_infos(result: ExecResult) -> builtins.list[TerminalInfo]:
    return _program.parse_terminal_infos(_require_ok(result).stdout)


def _parse_info(result: ExecResult) -> TerminalInfo:
    return _program.parse_terminal_info(_require_ok(result).stdout)
