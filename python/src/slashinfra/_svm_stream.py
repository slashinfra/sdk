"""The attach stream of one persistent terminal."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import suppress
from urllib.parse import urlencode, urlsplit, urlunsplit

from websockets.asyncio.client import ClientConnection, connect

from . import _core

_MAX_TERMINAL_SIZE = 65_535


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


def _terminal_uri(origin: str, name: str) -> str:
    parts = urlsplit(origin)
    scheme = "wss" if parts.scheme == "https" else "ws"
    return urlunsplit((scheme, parts.netloc, "/bin/terminal", urlencode({"name": name}), ""))
