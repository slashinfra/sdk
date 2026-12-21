"""The disk snapshots of the organization."""

from __future__ import annotations

import asyncio
import builtins
import hashlib
import inspect
import os
import tempfile
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO

import httpx

from slashinfra import _core, _models
from slashinfra._errors import SnapshotFailedError

if TYPE_CHECKING:
    from slashinfra._client import AsyncSlashinfra, Slashinfra

Archive = str | os.PathLike[str] | BinaryIO

_MAX_ARCHIVE_BYTES = 5 * 1024**3


class Snapshots:
    """The disk snapshots of the organization.

    Example:
        >>> [snapshot.name for snapshot in si.snapshots.list()]
        ['before-upgrade']
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def create(  # noqa: PLR0913 - one argument per create option
        self,
        *,
        image: str | None = None,
        archive: Archive | None = None,
        name: str | None = None,
        platform: str | None = None,
        registry: str | None = None,
        wait: bool = True,
        timeout: float = 1800,
        on_progress: Callable[[_models.Snapshot], object] | None = None,
        project: str | None = None,
    ) -> _models.SnapshotCreated:
        """Create a snapshot from a registry image or an uploaded archive.

        Exactly one of `image` and `archive` is required. A failed snapshot
        raises `SnapshotFailedError`; the wait timeout raises `TimeoutError`
        and leaves the snapshot running.

        Args:
            image: The registry image reference, such as `postgres:17`.
            archive: A path or binary file object of a `docker save` or OCI layout tar.
            name: The snapshot name; the server chooses one when omitted.
            platform: The image platform; only `linux/amd64` is supported.
            registry: The registry connection id or host.
            wait: Wait until the snapshot is ready; true by default.
            timeout: How long to wait, in seconds; 1800 by default.
            on_progress: Called with each polled snapshot record.
            project: The project id or name; the client's project when omitted.

        Returns:
            The snapshot record, with `reused` from the create answer.

        Raises:
            SnapshotFailedError: The snapshot failed.
            TimeoutError: The wait deadline passed.
            SlashinfraError: The API rejected a request.

        Example:
            >>> snapshot = si.snapshots.create(image="postgres:17")
            >>> snapshot.state
            'ready'
        """
        _check_source(image, archive)
        upload: _models.UploadCreated | None = None
        temporary: BinaryIO | None = None
        try:
            if archive is not None:
                temporary, size, sha256 = _spool_archive(archive)
                upload = _create_upload(self._client, size, sha256, project)
                _put_upload(self._client, upload, temporary)
                temporary.close()
                temporary = None
            body = _body(image, upload.id if upload is not None else None, name, platform, registry)
            spec = _create_spec(self._client._config, body, project)
            snapshot = _parse_created(self._client._send(spec))
            if not wait:
                return snapshot
            return _wait_created(
                self._client,
                snapshot,
                timeout,
                on_progress,
                project,
            )
        finally:
            if temporary is not None:
                temporary.close()

    def list(self, *, project: str | None = None) -> builtins.list[_models.Snapshot]:
        """Return every snapshot of a project.

        Args:
            project: The project id or name; the client's project when omitted.

        Returns:
            The snapshots, newest first.

        Example:
            >>> si.snapshots.list()[0].state
            'ready'
        """
        return _parse_snapshot_list(self._client._send(_list_spec(self._client._config, project)))

    def get(self, ref: str, *, project: str | None = None) -> _models.Snapshot:
        """Return one snapshot by id or name.

        Args:
            ref: The snapshot id or name.
            project: The project id or name; the client's project when omitted.

        Returns:
            The snapshot.

        Example:
            >>> si.snapshots.get("before-upgrade").state
            'ready'
        """
        return _parse_snapshot(self._client._send(_get_spec(self._client._config, ref, project)))

    def update(self, ref: str, name: str, *, project: str | None = None) -> _models.Snapshot:
        """Rename a snapshot.

        Args:
            ref: The snapshot id or name.
            name: The new name.
            project: The project id or name; the client's project when omitted.

        Returns:
            The updated snapshot.

        Example:
            >>> si.snapshots.update("before-upgrade", "before-v2").name
            'before-v2'
        """
        return _parse_snapshot(self._client._send(_update_spec(self._client._config, ref, name, project)))

    def delete(self, ref: str, *, project: str | None = None) -> None:
        """Delete a snapshot.

        Args:
            ref: The snapshot id or name.
            project: The project id or name; the client's project when omitted.

        Example:
            >>> si.snapshots.delete("before-upgrade")
        """
        _core.api_checked(self._client._send(_delete_spec(self._client._config, ref, project)))


class AsyncSnapshots:
    """The disk snapshots of the organization, for AsyncSlashinfra.

    Example:
        >>> [snapshot.name for snapshot in await si.snapshots.list()]
        ['before-upgrade']
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def create(  # noqa: PLR0913 - one argument per create option
        self,
        *,
        image: str | None = None,
        archive: Archive | None = None,
        name: str | None = None,
        platform: str | None = None,
        registry: str | None = None,
        wait: bool = True,
        timeout: float = 1800,
        on_progress: Callable[[_models.Snapshot], object] | None = None,
        project: str | None = None,
    ) -> _models.SnapshotCreated:
        """Create a snapshot from a registry image or an uploaded archive.

        Exactly one of `image` and `archive` is required. A failed snapshot
        raises `SnapshotFailedError`; the wait timeout raises `TimeoutError`
        and leaves the snapshot running.

        Args:
            image: The registry image reference, such as `postgres:17`.
            archive: A path or binary file object of a `docker save` or OCI layout tar.
            name: The snapshot name; the server chooses one when omitted.
            platform: The image platform; only `linux/amd64` is supported.
            registry: The registry connection id or host.
            wait: Wait until the snapshot is ready; true by default.
            timeout: How long to wait, in seconds; 1800 by default.
            on_progress: Called with each polled snapshot record.
            project: The project id or name; the client's project when omitted.

        Returns:
            The snapshot record, with `reused` from the create answer.

        Raises:
            SnapshotFailedError: The snapshot failed.
            TimeoutError: The wait deadline passed.
            SlashinfraError: The API rejected a request.

        Example:
            >>> snapshot = await si.snapshots.create(image="postgres:17")
            >>> snapshot.state
            'ready'
        """
        _check_source(image, archive)
        upload: _models.UploadCreated | None = None
        temporary: BinaryIO | None = None
        try:
            if archive is not None:
                temporary, size, sha256 = _spool_archive(archive)
                upload = await _acreate_upload(self._client, size, sha256, project)
                await _aput_upload(self._client, upload, temporary)
                temporary.close()
                temporary = None
            body = _body(image, upload.id if upload is not None else None, name, platform, registry)
            spec = _create_spec(self._client._config, body, project)
            snapshot = _parse_created(await self._client._send(spec))
            if not wait:
                return snapshot
            return await _await_created(
                self._client,
                snapshot,
                timeout,
                on_progress,
                project,
            )
        finally:
            if temporary is not None:
                temporary.close()

    async def list(self, *, project: str | None = None) -> builtins.list[_models.Snapshot]:
        """Return every snapshot of a project.

        Args:
            project: The project id or name; the client's project when omitted.

        Returns:
            The snapshots, newest first.

        Example:
            >>> (await si.snapshots.list())[0].state
            'ready'
        """
        return _parse_snapshot_list(await self._client._send(_list_spec(self._client._config, project)))

    async def get(self, ref: str, *, project: str | None = None) -> _models.Snapshot:
        """Return one snapshot by id or name.

        Args:
            ref: The snapshot id or name.
            project: The project id or name; the client's project when omitted.

        Returns:
            The snapshot.

        Example:
            >>> (await si.snapshots.get("before-upgrade")).state
            'ready'
        """
        return _parse_snapshot(await self._client._send(_get_spec(self._client._config, ref, project)))

    async def update(self, ref: str, name: str, *, project: str | None = None) -> _models.Snapshot:
        """Rename a snapshot.

        Args:
            ref: The snapshot id or name.
            name: The new name.
            project: The project id or name; the client's project when omitted.

        Returns:
            The updated snapshot.

        Example:
            >>> (await si.snapshots.update("before-upgrade", "before-v2")).name
            'before-v2'
        """
        return _parse_snapshot(await self._client._send(_update_spec(self._client._config, ref, name, project)))

    async def delete(self, ref: str, *, project: str | None = None) -> None:
        """Delete a snapshot.

        Args:
            ref: The snapshot id or name.
            project: The project id or name; the client's project when omitted.

        Example:
            >>> await si.snapshots.delete("before-upgrade")
        """
        _core.api_checked(await self._client._send(_delete_spec(self._client._config, ref, project)))


def _list_spec(config: _core.Config, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "GET", "/snapshots", query=query)


def _get_spec(config: _core.Config, ref: str, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "GET", f"/snapshots/{_core.quote_path(ref)}", query=query)


def _update_spec(config: _core.Config, ref: str, name: str, project: str | None) -> _core.RequestSpec:
    body = _models.SnapshotUpdate(name=name)
    query = _core.project_query(config, project)
    return _core.api_spec(config, "PATCH", f"/snapshots/{_core.quote_path(ref)}", query=query, body=body)


def _delete_spec(config: _core.Config, ref: str, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "DELETE", f"/snapshots/{_core.quote_path(ref)}", query=query)


def _parse_snapshot_list(response: httpx.Response) -> builtins.list[_models.Snapshot]:
    return _core.api_model_list(response, _models.Snapshot)


def _parse_snapshot(response: httpx.Response) -> _models.Snapshot:
    return _core.api_model(response, _models.Snapshot)


def _check_source(image: str | None, archive: Archive | None) -> None:
    if (image is None) == (archive is None):
        raise TypeError("snapshots.create takes exactly one of image or archive")  # noqa: TRY003 - public error copy


def _body(
    image: str | None,
    upload: str | None,
    name: str | None,
    platform: str | None,
    registry: str | None,
) -> _models.SnapshotCreateFromSource:
    if image is not None:
        source: dict[str, object] = {"kind": "registry", "ref": image}
        if platform is not None:
            source["platform"] = platform
        if registry is not None:
            source["connection"] = registry
    else:
        source = {"kind": "archive", "upload": upload}
    payload: dict[str, object] = {"source": source}
    if name is not None:
        payload["name"] = name
    return _core.validate_model(_models.SnapshotCreateFromSource, payload)


def _spool_archive(archive: Archive) -> tuple[BinaryIO, int, str]:
    temporary = tempfile.TemporaryFile()  # noqa: SIM115 - returned to the caller, which closes it after the upload
    try:
        if isinstance(archive, (str, os.PathLike)):
            with Path(archive).open("rb") as source:
                size, sha256 = _copy_archive(source, temporary)
        else:
            size, sha256 = _copy_archive(archive, temporary)
    except BaseException:
        temporary.close()
        raise
    temporary.seek(0)
    return temporary, size, sha256


def _copy_archive(source: BinaryIO, temporary: BinaryIO) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    while chunk := source.read(1024 * 1024):
        size += len(chunk)
        if size > _MAX_ARCHIVE_BYTES:
            raise ValueError("archive is larger than 5 GiB")  # noqa: TRY003 - public error copy
        digest.update(chunk)
        temporary.write(chunk)
    return size, digest.hexdigest()


def _upload_headers(upload: _models.UploadCreated) -> dict[str, str]:
    return {"content-length": upload.headers.content_length}


def _create_upload(client: Slashinfra, size: int, sha256: str, project: str | None) -> _models.UploadCreated:
    body = _models.UploadCreate(size_bytes=size, sha256=sha256)
    query = _core.project_query(client._config, project)
    spec = _core.api_spec(client._config, "POST", "/uploads", query=query, body=body)
    return _core.api_model(client._send(spec), _models.UploadCreated)


def _put_upload(client: Slashinfra, upload: _models.UploadCreated, archive: BinaryIO) -> None:
    archive.seek(0)
    response = client._http.request(
        upload.method,
        upload.url,
        headers=_upload_headers(upload),
        content=archive,
        timeout=client._config.timeout,
    )
    if response.is_error:
        raise _core.api_error(response.status_code, response.content, response.headers)


async def _acreate_upload(
    client: AsyncSlashinfra, size: int, sha256: str, project: str | None
) -> _models.UploadCreated:
    body = _models.UploadCreate(size_bytes=size, sha256=sha256)
    query = _core.project_query(client._config, project)
    spec = _core.api_spec(client._config, "POST", "/uploads", query=query, body=body)
    return _core.api_model(await client._send(spec), _models.UploadCreated)


class _AsyncFile(httpx.AsyncByteStream):
    def __init__(self, file: BinaryIO) -> None:
        self._file = file

    async def __aiter__(self) -> AsyncIterator[bytes]:
        while chunk := self._file.read(1024 * 1024):
            yield chunk


async def _aput_upload(client: AsyncSlashinfra, upload: _models.UploadCreated, archive: BinaryIO) -> None:
    archive.seek(0)
    response = await client._http.request(
        upload.method,
        upload.url,
        headers=_upload_headers(upload),
        content=_AsyncFile(archive),
        timeout=client._config.timeout,
    )
    if response.is_error:
        raise _core.api_error(response.status_code, response.content, response.headers)


def _create_spec(
    config: _core.Config, body: _models.SnapshotCreateFromSource, project: str | None
) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "POST", "/snapshots", query=query, body=body)


def _parse_created(response: httpx.Response) -> _models.SnapshotCreated:
    return _core.api_model(response, _models.SnapshotCreated)


def _created_from(record: _models.Snapshot, *, reused: bool) -> _models.SnapshotCreated:
    data = record.model_dump()
    data["reused"] = reused
    return _core.validate_model(_models.SnapshotCreated, data)


def _snapshot_of(record: _models.SnapshotCreated) -> _models.Snapshot:
    return _core.validate_model(_models.Snapshot, record.model_dump())


def _wait_created(
    client: Slashinfra,
    initial: _models.SnapshotCreated,
    timeout: float,
    on_progress: Callable[[_models.Snapshot], object] | None,
    project: str | None,
) -> _models.SnapshotCreated:
    if initial.state == "ready":
        return initial
    if initial.state == "failed":
        raise SnapshotFailedError(_snapshot_of(initial))
    deadline = time.monotonic() + timeout
    if timeout <= 0:
        raise TimeoutError(f"snapshot {initial.name} is not ready after {timeout:g} s")  # noqa: TRY003 - public error copy
    current = initial
    while True:
        record = _parse_snapshot(client._send(_get_spec(client._config, current.id, project)))
        if on_progress is not None:
            on_progress(record)
        if record.state == "ready":
            return _created_from(record, reused=initial.reused)
        if record.state == "failed":
            raise SnapshotFailedError(record)
        current = _created_from(record, reused=initial.reused)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"snapshot {current.name} is not ready after {timeout:g} s")  # noqa: TRY003 - public error copy
        time.sleep(min(1.0, remaining))


async def _await_created(
    client: AsyncSlashinfra,
    initial: _models.SnapshotCreated,
    timeout: float,
    on_progress: Callable[[_models.Snapshot], object] | None,
    project: str | None,
) -> _models.SnapshotCreated:
    if initial.state == "ready":
        return initial
    if initial.state == "failed":
        raise SnapshotFailedError(_snapshot_of(initial))
    deadline = time.monotonic() + timeout
    if timeout <= 0:
        raise TimeoutError(f"snapshot {initial.name} is not ready after {timeout:g} s")  # noqa: TRY003 - public error copy
    current = initial
    while True:
        record = _parse_snapshot(await client._send(_get_spec(client._config, current.id, project)))
        if on_progress is not None:
            progress = on_progress(record)
            if inspect.isawaitable(progress):
                await progress
        if record.state == "ready":
            return _created_from(record, reused=initial.reused)
        if record.state == "failed":
            raise SnapshotFailedError(record)
        current = _created_from(record, reused=initial.reused)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"snapshot {current.name} is not ready after {timeout:g} s")  # noqa: TRY003 - public error copy
        await asyncio.sleep(min(1.0, remaining))
