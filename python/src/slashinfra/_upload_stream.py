"""The streams of one snapshot archive upload, sync and async."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from typing import BinaryIO

import httpx


class UploadStream(httpx.SyncByteStream):
    def __init__(self, file: BinaryIO) -> None:
        self._file = file

    def __iter__(self) -> Iterator[bytes]:
        while chunk := self._file.read(1024 * 1024):
            yield chunk


class AsyncUploadStream(httpx.AsyncByteStream):
    def __init__(self, file: BinaryIO) -> None:
        self._file = file

    async def __aiter__(self) -> AsyncIterator[bytes]:
        while chunk := self._file.read(1024 * 1024):
            yield chunk
