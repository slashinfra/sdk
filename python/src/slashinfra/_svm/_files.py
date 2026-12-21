"""The files of one SVM."""

from __future__ import annotations

import builtins
import io
import os
import tarfile
import tempfile
from collections.abc import AsyncIterator, Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO

import httpx

from slashinfra import _core
from slashinfra._errors import SlashinfraError

from ._types import DirEntry, File, WatchEvent

if TYPE_CHECKING:
    from ._base import _AsyncSvmBase, _SvmBase


class SvmFiles:
    """The files of one SVM.

    Example:
        >>> vm.files.write("/home/user/app.py", "print('hi')")
        >>> vm.files.read("/home/user/app.py")
        "print('hi')"
    """

    def __init__(self, svm: _SvmBase) -> None:
        self._svm = svm

    def read(self, path: str) -> str:
        """Read a file as text.

        Args:
            path: The absolute path of the file.

        Returns:
            The text, with non-UTF-8 bytes decoded lossily.

        Example:
            >>> vm.files.read("/home/user/app.py")
            "print('hi')"
        """
        return self.get(path).text()

    def read_bytes(self, path: str) -> bytes:
        """Read a file as raw bytes.

        Args:
            path: The absolute path of the file.

        Returns:
            The bytes of the file.

        Example:
            >>> vm.files.read_bytes("/home/user/logo.png")[:4]
            b'\\x89PNG'
        """
        return self.get(path).bytes()

    def get(self, path: str) -> File:
        """Read a file with its ETag for a conditional write.

        Args:
            path: The absolute path of the file.

        Returns:
            The content, ETag and Content-Type.

        Example:
            >>> file = vm.files.get("/home/user/app.py")
            >>> file.etag is not None
            True
        """
        return _parse_file(self._svm._send(_get_spec(self._svm, path)), path)

    def upload_dir(self, local: str | os.PathLike[str], remote: str) -> None:
        """Upload a directory tree to an SVM, keeping modes and owners.

        Args:
            local: The local directory path.
            remote: The absolute directory path in the SVM.

        Raises:
            SlashinfraError: The API rejected the upload.

        Example:
            >>> vm.files.upload_dir("./site", "/home/user/site")
        """
        archive = _tar_directory(local)
        _core.svm_checked(self._svm._send(_tree_spec(self._svm, "PUT", remote, content=archive)))

    def download_dir(self, remote: str, local: str | os.PathLike[str]) -> None:
        """Download a directory tree from an SVM, keeping modes and owners.

        Args:
            remote: The absolute directory path in the SVM.
            local: The local directory path to extract into.

        Raises:
            SlashinfraError: The API rejected the download.

        Example:
            >>> vm.files.download_dir("/home/user/out", "./out")
        """
        response = self._svm._send(_tree_spec(self._svm, "GET", remote))
        _core.svm_checked(response)
        _extract_tree(response.content, local)

    def write(
        self,
        path: str,
        data: str | bytes | BinaryIO,
        *,
        if_match: str | None = None,
        if_none_match: str | None = None,
    ) -> None:
        """Write a file atomically.

        Args:
            path: The absolute path of the file; its parent must exist.
            data: Text, bytes, or a binary file object.
            if_match: A weak ETag from `get`; the write fails with 412 when the file changed.
            if_none_match: `*` creates the file only when it does not exist.

        Raises:
            PreconditionFailedError: A condition did not match.

        Example:
            >>> vm.files.write("/home/user/app.py", "print('hi')")
            >>> vm.files.write("/home/user/app.py", data, if_match=file.etag)
        """
        _core.svm_checked(self._svm._send(_write_spec(self._svm, path, data, if_match, if_none_match)))

    def list(self, path: str) -> builtins.list[DirEntry]:
        """List a directory.

        Args:
            path: The absolute path of the directory.

        Returns:
            The entries, sorted by name.

        Example:
            >>> [entry.name for entry in vm.files.list("/home/user")]
            ['app.py']
        """
        return _parse_dir_list(self._svm._send(_list_spec(self._svm, path)))

    def watch(self, path: str) -> Iterator[WatchEvent]:
        """Stream the changes of a file or a directory tree.

        Args:
            path: The absolute path of the file or directory.

        Yields:
            One event per changed path.

        Example:
            >>> for event in vm.files.watch("/home/user/out"):
            ...     print(event.path, event.kind)
        """
        with self._svm._stream(_watch_spec(self._svm, path), retry=False) as response:
            _core.svm_checked(response)
            yield from _watch_events(response.iter_bytes())


class AsyncSvmFiles:
    """The files of one SVM, for AsyncSvm.

    Example:
        >>> await vm.files.write("/home/user/app.py", "print('hi')")
        >>> await vm.files.read("/home/user/app.py")
        "print('hi')"
    """

    def __init__(self, svm: _AsyncSvmBase) -> None:
        self._svm = svm

    async def read(self, path: str) -> str:
        """Read a file as text.

        Args:
            path: The absolute path of the file.

        Returns:
            The text, with non-UTF-8 bytes decoded lossily.

        Example:
            >>> await vm.files.read("/home/user/app.py")
            "print('hi')"
        """
        return (await self.get(path)).text()

    async def read_bytes(self, path: str) -> bytes:
        """Read a file as raw bytes.

        Args:
            path: The absolute path of the file.

        Returns:
            The bytes of the file.

        Example:
            >>> (await vm.files.read_bytes("/home/user/logo.png"))[:4]
            b'\\x89PNG'
        """
        return (await self.get(path)).bytes()

    async def get(self, path: str) -> File:
        """Read a file with its ETag for a conditional write.

        Args:
            path: The absolute path of the file.

        Returns:
            The content, ETag and Content-Type.

        Example:
            >>> file = await vm.files.get("/home/user/app.py")
            >>> file.etag is not None
            True
        """
        return _parse_file(await self._svm._send(_get_spec(self._svm, path)), path)

    async def upload_dir(self, local: str | os.PathLike[str], remote: str) -> None:
        """Upload a directory tree to an SVM, keeping modes and owners.

        Args:
            local: The local directory path.
            remote: The absolute directory path in the SVM.

        Raises:
            SlashinfraError: The API rejected the upload.

        Example:
            >>> await vm.files.upload_dir("./site", "/home/user/site")
        """
        archive = _tar_directory(local)
        _core.svm_checked(await self._svm._send(_tree_spec(self._svm, "PUT", remote, content=archive)))

    async def download_dir(self, remote: str, local: str | os.PathLike[str]) -> None:
        """Download a directory tree from an SVM, keeping modes and owners.

        Args:
            remote: The absolute directory path in the SVM.
            local: The local directory path to extract into.

        Raises:
            SlashinfraError: The API rejected the download.

        Example:
            >>> await vm.files.download_dir("/home/user/out", "./out")
        """
        response = await self._svm._send(_tree_spec(self._svm, "GET", remote))
        _core.svm_checked(response)
        _extract_tree(response.content, local)

    async def write(
        self,
        path: str,
        data: str | bytes | BinaryIO,
        *,
        if_match: str | None = None,
        if_none_match: str | None = None,
    ) -> None:
        """Write a file atomically.

        Args:
            path: The absolute path of the file; its parent must exist.
            data: Text, bytes, or a binary file object.
            if_match: A weak ETag from `get`; the write fails with 412 when the file changed.
            if_none_match: `*` creates the file only when it does not exist.

        Raises:
            PreconditionFailedError: A condition did not match.

        Example:
            >>> await vm.files.write("/home/user/app.py", "print('hi')")
        """
        _core.svm_checked(await self._svm._send(_write_spec(self._svm, path, data, if_match, if_none_match)))

    async def list(self, path: str) -> builtins.list[DirEntry]:
        """List a directory.

        Args:
            path: The absolute path of the directory.

        Returns:
            The entries, sorted by name.

        Example:
            >>> [entry.name for entry in await vm.files.list("/home/user")]
            ['app.py']
        """
        return _parse_dir_list(await self._svm._send(_list_spec(self._svm, path)))

    async def watch(self, path: str) -> AsyncIterator[WatchEvent]:
        """Stream the changes of a file or a directory tree.

        Args:
            path: The absolute path of the file or directory.

        Yields:
            One event per changed path.

        Example:
            >>> async for event in vm.files.watch("/home/user/out"):
            ...     print(event.path, event.kind)
        """
        async with self._svm._stream(_watch_spec(self._svm, path), retry=False) as response:
            _core.svm_checked(response)
            async for event in _awatch_events(response.aiter_bytes()):
                yield event


def _tree_spec(
    svm: _SvmBase | _AsyncSvmBase,
    method: str,
    path: str,
    *,
    content: bytes | None = None,
) -> _core.RequestSpec:
    if method == "GET":
        return _file_spec(svm, method, path, accept="application/x-tar")
    return _file_spec(
        svm,
        method,
        path,
        content=content,
        headers={"Content-Type": "application/x-tar"},
    )


def _tar_directory(local: str | os.PathLike[str]) -> bytes:
    root = Path(local)
    with tempfile.TemporaryFile() as temporary:
        with tarfile.open(fileobj=temporary, mode="w") as archive:
            for child in sorted(root.iterdir(), key=lambda entry: entry.name):
                archive.add(child, arcname=child.name)
        temporary.seek(0)
        return temporary.read()


def _extract_tree(data: bytes, local: str | os.PathLike[str]) -> None:
    target = Path(local)
    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as archive:
        archive.extractall(target, filter="fully_trusted")  # noqa: S202 - the tree comes from the user's SVM


def _file_spec(  # noqa: PLR0913 - one argument per request field
    svm: _SvmBase | _AsyncSvmBase,
    method: str,
    path: str,
    *,
    query: Sequence[tuple[str, str]] = (),
    content: bytes | None = None,
    accept: str | None = None,
    headers: Mapping[str, str] | None = None,
) -> _core.RequestSpec:
    return svm._spec(
        method,
        path,
        query=query,
        content=content,
        accept=accept,
        headers=headers,
    )


def _get_spec(svm: _SvmBase | _AsyncSvmBase, path: str) -> _core.RequestSpec:
    return _file_spec(svm, "GET", path)


def _write_spec(
    svm: _SvmBase | _AsyncSvmBase,
    path: str,
    data: str | bytes | BinaryIO,
    if_match: str | None,
    if_none_match: str | None,
) -> _core.RequestSpec:
    headers: dict[str, str] = {}
    if if_match is not None:
        headers["If-Match"] = if_match
    if if_none_match is not None:
        headers["If-None-Match"] = if_none_match
    return _file_spec(svm, "PUT", path, content=_file_bytes(data), headers=headers)


def _list_spec(svm: _SvmBase | _AsyncSvmBase, path: str) -> _core.RequestSpec:
    return _file_spec(svm, "GET", path, accept="application/json")


def _watch_spec(svm: _SvmBase | _AsyncSvmBase, path: str) -> _core.RequestSpec:
    return _file_spec(svm, "GET", path, query=[("watch", "")], accept="text/event-stream")


def _parse_file(response: httpx.Response, path: str) -> File:
    _core.svm_checked(response)
    return File(path, response.headers.get("etag"), response.headers.get("content-type"), response.content)


def _parse_dir_list(response: httpx.Response) -> builtins.list[DirEntry]:
    _core.svm_checked(response)
    body = response.json()
    if not isinstance(body, list):
        raise SlashinfraError(0, "invalid_response", "The directory listing was not a list.")
    return [_dir_entry(item) for item in body]


def _watch_events(chunks: Iterable[bytes]) -> Iterator[WatchEvent]:
    decoder = _core.SseDecoder()
    for chunk in chunks:
        for event in decoder.feed(chunk):
            yield _watch_event(event)


async def _awatch_events(chunks: AsyncIterator[bytes]) -> AsyncIterator[WatchEvent]:
    decoder = _core.SseDecoder()
    async for chunk in chunks:
        for event in decoder.feed(chunk):
            yield _watch_event(event)


def _file_bytes(data: str | bytes | BinaryIO) -> bytes:
    if isinstance(data, str):
        return data.encode()
    if isinstance(data, bytes):
        return data
    content = data.read()
    if not isinstance(content, bytes):
        raise TypeError(  # noqa: TRY003 - public error copy
            "files.write needs text, bytes, or a binary file object"
        )
    return content


def _dir_entry(item: object) -> DirEntry:
    if not isinstance(item, dict):
        raise SlashinfraError(0, "invalid_response", "The directory listing had an unknown entry.")
    return DirEntry(
        name=str(item["name"]),
        type=str(item["type"]),
        size=int(item["size"]),
        mode=int(item["mode"]),
        mtime=int(item["mtime"]),
    )


def _watch_event(event: _core.SseEvent) -> WatchEvent:
    body = _core.decode_json(event.data.encode())
    if not isinstance(body, dict):
        raise SlashinfraError(0, "invalid_response", "The watch stream sent an unknown event.")
    path = body.get("path")
    kind = body.get("kind")
    if not isinstance(path, str) or not isinstance(kind, str):
        raise SlashinfraError(0, "invalid_response", "The watch stream sent an unknown event.")
    return WatchEvent(path, kind)
