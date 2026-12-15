"""The persistent terminals of one SVM and the attach stream."""

from __future__ import annotations

import asyncio
import builtins
import json
import math
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import suppress
from typing import TYPE_CHECKING, Literal, cast
from urllib.parse import urlencode, urlsplit, urlunsplit

from websockets.asyncio.client import ClientConnection, connect

from slashinfra import _core
from slashinfra._errors import NotFoundError, SlashinfraError

from ._types import ExecResult, TerminalInfo

if TYPE_CHECKING:
    from ._handle import AsyncSvm, Svm

_MAX_TERMINAL_SIZE = 65_535
_NOT_FOUND_EXIT = 3


class Terminal:
    """One persistent terminal of an SVM, kept running by the guest `terminal` program.

    Detaching (`attach` close) leaves it running; `kill` ends its program and
    `remove` deletes an exited terminal.

    Example:
        >>> terminal = vm.terminals.create(name="dev", command="npm run dev")
        >>> terminal.send("npm test")
        >>> terminal.read()
        '...'
    """

    def __init__(self, svm: Svm, info: TerminalInfo) -> None:
        self._svm = svm
        self.info = info
        self.name = info.name

    def read(self, *, lines: int | None = None) -> str:
        """Return the screen and history of the terminal as text.

        Args:
            lines: Only the last lines, when given.

        Returns:
            The screen text.

        Example:
            >>> terminal.read(lines=50)
            '...'
        """
        return _parse_read(self._svm.exec(_read_argv(self.name, lines)))

    def send(self, text: str) -> None:
        """Paste text into the terminal and press enter.

        Args:
            text: The text to send.

        Example:
            >>> terminal.send("npm test")
        """
        _require_ok(self._svm.exec(_send_argv(self.name, text)))

    def keys(self, keys: Sequence[str]) -> None:
        """Press keys in the terminal, such as `enter`, `ctrl+c` or `up`.

        Args:
            keys: The key names.

        Example:
            >>> terminal.keys(["ctrl+c"])
        """
        _require_ok(self._svm.exec(_keys_argv(self.name, keys)))

    def wait(self, *, output: str | None = None, timeout: float | None = None) -> None:
        """Wait until the terminal is idle, or until the output text is printed.

        Args:
            output: Wait until this text is printed.
            timeout: The longest time to wait in seconds; rounded up to whole seconds.

        Example:
            >>> terminal.wait(output="ready", timeout=60)
        """
        _require_ok(self._svm.exec(_wait_argv(self.name, output, timeout)))

    def kill(self) -> None:
        """End the program of the terminal.

        Example:
            >>> terminal.kill()
        """
        _require_ok(self._svm.exec(_kill_argv(self.name)))

    def remove(self) -> None:
        """Remove an exited terminal.

        Example:
            >>> terminal.remove()
        """
        _require_ok(self._svm.exec(_remove_argv(self.name)))


class SvmTerminals:
    """The persistent terminals of one SVM, kept by the guest `terminal` program.

    Example:
        >>> terminal = vm.terminals.create(name="dev", command="npm run dev")
        >>> terminal.send("echo ready")
    """

    def __init__(self, svm: Svm) -> None:
        self._svm = svm

    def create(
        self,
        *,
        name: str | None = None,
        command: str | Sequence[str] | None = None,
        cwd: str | None = None,
        labels: Mapping[str, str] | None = None,
    ) -> Terminal:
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
            >>> vm.terminals.create(name="dev", command=["claude"]).info.state
            'running'
        """
        result = self._svm.exec(_create_argv(name, command, cwd, labels))
        return self.get(_parse_created_name(result))

    def list(self, *, label: Mapping[str, str] | None = None) -> builtins.list[TerminalInfo]:
        """Return the persistent terminals, optionally only those carrying a label.

        Args:
            label: Label filters, ANDed; each becomes a `--label <key>=<value>`.

        Returns:
            One info per terminal.

        Example:
            >>> [info.name for info in vm.terminals.list(label={"team": "core"})]
            ['dev']
        """
        return _parse_infos(self._svm.exec(_list_argv(label)))

    def get(self, name: str) -> Terminal:
        """Return one terminal by name as a handle.

        Args:
            name: The terminal name.

        Returns:
            A handle of the terminal.

        Raises:
            NotFoundError: No terminal has that name.

        Example:
            >>> vm.terminals.get("dev").read()
            '...'
        """
        return Terminal(self._svm, _parse_info(self._svm.exec(_get_argv(name))))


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
        _require_ok(await self._svm.exec(_send_argv(self.name, text)))

    async def keys(self, keys: Sequence[str]) -> None:
        """Press keys in the terminal, such as `enter`, `ctrl+c` or `up`.

        Args:
            keys: The key names.

        Example:
            >>> await terminal.keys(["ctrl+c"])
        """
        _require_ok(await self._svm.exec(_keys_argv(self.name, keys)))

    async def wait(self, *, output: str | None = None, timeout: float | None = None) -> None:
        """Wait until the terminal is idle, or until the output text is printed.

        Args:
            output: Wait until this text is printed.
            timeout: The longest time to wait in seconds; rounded up to whole seconds.

        Example:
            >>> await terminal.wait(output="ready", timeout=60)
        """
        _require_ok(await self._svm.exec(_wait_argv(self.name, output, timeout)))

    async def kill(self) -> None:
        """End the program of the terminal.

        Example:
            >>> await terminal.kill()
        """
        _require_ok(await self._svm.exec(_kill_argv(self.name)))

    async def remove(self) -> None:
        """Remove an exited terminal.

        Example:
            >>> await terminal.remove()
        """
        _require_ok(await self._svm.exec(_remove_argv(self.name)))

    def attach(self) -> TerminalStream:
        """Attach to this terminal as a byte stream; closing it detaches.

        Returns:
            The stream to use as `async with`.

        Example:
            >>> async with terminal.attach() as stream:
            ...     stream.write("ls\\r")
        """
        return TerminalStream(
            self._svm._origin,
            self.name,
            lambda: self._svm._client._auth.host_token(self._svm._origin),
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
        return TerminalStream(
            self._svm._origin,
            name,
            lambda: self._svm._client._auth.host_token(self._svm._origin),
        )


class TerminalStream:
    """An attached persistent terminal: a byte stream that detaches without ending the program.

    Iterate it for the output bytes. Closing it (leaving the `async with`) detaches;
    the terminal keeps running.

    Example:
        >>> async with vm.terminals.attach("dev") as stream:
        ...     stream.write("ls\\r")
        ...     async for chunk in stream:
        ...         print(chunk.decode())
    """

    def __init__(
        self,
        origin: str,
        name: str,
        token_for: Callable[[], Awaitable[str]],
    ) -> None:
        self._origin = origin
        self._name = name
        self._token_for = token_for
        self._ws: ClientConnection | None = None
        self._queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._pending: list[str | bytes] = []
        self._send_tasks: set[asyncio.Task[None]] = set()
        self._reader_task: asyncio.Task[None] | None = None
        self._closed = False
        self._sentinel_sent = False

    async def __aenter__(self) -> TerminalStream:
        await self._connect()
        return self

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> bool:
        await self.close()
        return False

    def __aiter__(self) -> AsyncIterator[bytes]:
        return self._iterate()

    async def _iterate(self) -> AsyncIterator[bytes]:
        while True:
            item = await self._queue.get()
            if item is None:
                return
            yield item

    def write(self, data: str | bytes) -> None:
        """Send input bytes, or text encoded as UTF-8. Input before open is queued.

        Args:
            data: The input to send.

        Example:
            >>> stream.write("ls\\r")
        """
        self._send_or_queue(data.encode() if isinstance(data, str) else bytes(data))

    def resize(self, cols: int, rows: int) -> None:
        """Resize the pseudo-terminal.

        Args:
            cols: The columns, 1 to 65535.
            rows: The rows, 1 to 65535.

        Example:
            >>> stream.resize(120, 40)
        """
        if not (1 <= cols <= _MAX_TERMINAL_SIZE) or not (1 <= rows <= _MAX_TERMINAL_SIZE):
            raise ValueError("resize needs cols and rows from 1 to 65535")  # noqa: TRY003 - public error copy
        self._send_or_queue(json.dumps({"cols": cols, "rows": rows}))

    async def close(self) -> None:
        """Detach; the terminal keeps running."""
        if self._closed:
            return
        self._closed = True
        if self._ws is not None:
            with suppress(Exception):
                await self._ws.close()
        if self._reader_task is not None:
            self._reader_task.cancel()
        self._signal_end()

    async def _connect(self) -> None:
        token = await self._token_for()
        uri = _terminal_uri(self._origin, self._name)
        try:
            self._ws = await connect(uri, additional_headers={"Authorization": f"Bearer {token}"})
            for payload in self._pending:
                await self._ws.send(payload)
        except Exception as error:
            raise _core.connection_error(error) from error
        self._pending.clear()
        self._reader_task = asyncio.create_task(self._read_loop())

    async def _read_loop(self) -> None:
        ws = self._ws
        if ws is None:
            return
        with suppress(Exception):
            async for message in ws:
                if isinstance(message, bytes):
                    self._queue.put_nowait(message)
        self._signal_end()

    def _send_or_queue(self, payload: str | bytes) -> None:
        if self._closed:
            return
        if self._ws is None:
            self._pending.append(payload)
            return
        task = asyncio.get_event_loop().create_task(self._send(payload))
        self._send_tasks.add(task)
        task.add_done_callback(self._send_tasks.discard)

    async def _send(self, payload: str | bytes) -> None:
        ws = self._ws
        if ws is None:
            return
        with suppress(Exception):
            await ws.send(payload)

    def _signal_end(self) -> None:
        if not self._sentinel_sent:
            self._sentinel_sent = True
            self._queue.put_nowait(None)


def _read_argv(name: str, lines: int | None) -> builtins.list[str]:
    argv = ["/usr/local/bin/terminal", "read", name]
    if lines is not None:
        argv.extend(["--lines", str(lines)])
    return argv


def _send_argv(name: str, text: str) -> builtins.list[str]:
    return ["/usr/local/bin/terminal", "send", name, text]


def _keys_argv(name: str, keys: Sequence[str]) -> builtins.list[str]:
    argv = list(keys)
    if not argv:
        raise ValueError("terminals.keys needs at least one key")  # noqa: TRY003 - public error copy
    return ["/usr/local/bin/terminal", "keys", name, *argv]


def _wait_argv(name: str, output: str | None, timeout: float | None) -> builtins.list[str]:
    argv = ["/usr/local/bin/terminal", "wait", name]
    if output is not None:
        argv.extend(["--output", output])
    if timeout is not None:
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be a positive number of seconds")  # noqa: TRY003 - public error copy
        argv.extend(["--timeout", str(_core.whole_seconds(timeout))])
    return argv


def _kill_argv(name: str) -> builtins.list[str]:
    return ["/usr/local/bin/terminal", "kill", name]


def _remove_argv(name: str) -> builtins.list[str]:
    return ["/usr/local/bin/terminal", "rm", name]


def _create_argv(
    name: str | None,
    command: str | Sequence[str] | None,
    cwd: str | None,
    labels: Mapping[str, str] | None,
) -> builtins.list[str]:
    argv = ["/usr/local/bin/terminal", "new"]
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
    argv = ["/usr/local/bin/terminal", "ls"]
    if label is not None:
        for key, value in label.items():
            argv.extend(["--label", f"{key}={value}"])
    argv.append("--json")
    return argv


def _get_argv(name: str) -> builtins.list[str]:
    return ["/usr/local/bin/terminal", "get", name, "--json"]


def _terminal_uri(origin: str, name: str) -> str:
    parts = urlsplit(origin)
    scheme = "wss" if parts.scheme == "https" else "ws"
    return urlunsplit((scheme, parts.netloc, "/bin/terminal", urlencode({"name": name}), ""))


def _require_ok(result: ExecResult) -> None:
    _terminal_checked(result)


def _parse_read(result: ExecResult) -> str:
    return _terminal_checked(result).stdout


def _parse_created_name(result: ExecResult) -> str:
    return _terminal_created_name(_terminal_checked(result).stdout)


def _parse_infos(result: ExecResult) -> builtins.list[TerminalInfo]:
    return _terminal_infos(_terminal_checked(result).stdout)


def _parse_info(result: ExecResult) -> TerminalInfo:
    return _terminal_info_text(_terminal_checked(result).stdout)


def _program_message(result: ExecResult) -> str:
    return result.stderr.strip() or result.stdout.strip() or f"program exited with {result.exit_code}"


def _terminal_checked(result: ExecResult) -> ExecResult:
    if result.exit_code == 0:
        return result
    message = _program_message(result)
    if result.exit_code == _NOT_FOUND_EXIT:
        raise NotFoundError(404, "not_found", message)
    raise SlashinfraError(200, "terminal_failed", message)


def _terminal_created_name(text: str) -> str:
    body = _core.decode_json(text.encode())
    if not isinstance(body, dict) or not isinstance(body.get("name"), str) or not body["name"]:
        raise SlashinfraError(0, "invalid_response", "terminal new returned no name.")
    return body["name"]


def _terminal_infos(text: str) -> builtins.list[TerminalInfo]:
    body = _core.decode_json(text.encode())
    if not isinstance(body, list):
        raise SlashinfraError(0, "invalid_response", "terminal ls did not return a list.")
    return [_terminal_info(item) for item in body]


def _terminal_info_text(text: str) -> TerminalInfo:
    return _terminal_info(_core.decode_json(text.encode()))


def _terminal_info(item: object) -> TerminalInfo:
    if not isinstance(item, dict):
        raise SlashinfraError(0, "invalid_response", "terminal returned an invalid terminal.")
    name = item.get("name")
    command = item.get("command")
    state = item.get("state")
    exit_code = item.get("exit_code")
    labels = item.get("labels")
    created_ms = item.get("created_ms")
    if (
        not isinstance(name, str)
        or not isinstance(command, list)
        or not all(isinstance(word, str) for word in command)
        or state not in {"running", "exited"}
        or not (exit_code is None or isinstance(exit_code, int))
        or not isinstance(labels, dict)
        or not all(isinstance(key, str) and isinstance(value, str) for key, value in labels.items())
        or not isinstance(created_ms, int)
    ):
        raise SlashinfraError(0, "invalid_response", "terminal returned an invalid terminal.")
    return TerminalInfo(
        name=name,
        command=command,
        state=cast(Literal["running", "exited"], state),
        exit_code=exit_code,
        labels=labels,
        created_ms=created_ms,
    )
