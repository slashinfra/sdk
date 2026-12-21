"""Archive uploads for image snapshots."""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class Uploads:
    """Archive uploads for snapshots.

    Example:
        >>> upload = si.uploads.create(size_bytes=5, sha256="a" * 64)
        >>> upload.method
        'PUT'
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def create(
        self,
        *,
        size_bytes: int,
        sha256: str,
        region: str | None = None,
        project: str | None = None,
    ) -> _models.UploadCreated:
        """Create an upload for a docker save or OCI layout tar.

        Args:
            size_bytes: The archive size, from 1 to 5 GiB.
            sha256: The lowercase hex SHA-256 of the archive.
            region: The region of the bucket; the project default region when omitted.
            project: The project id or name; the client's project when omitted.

        Returns:
            The upload id and the presigned PUT URL and headers.

        Example:
            >>> upload = si.uploads.create(size_bytes=5, sha256="a" * 64)
            >>> upload.headers.content_length
            '5'
        """
        body = _models.UploadCreate(size_bytes=size_bytes, sha256=sha256, region=region)
        return _parse_upload(self._client._send(_create_spec(self._client._config, body, project)))


class AsyncUploads:
    """Archive uploads for snapshots, for AsyncSlashinfra.

    Example:
        >>> upload = await si.uploads.create(size_bytes=5, sha256="a" * 64)
        >>> upload.method
        'PUT'
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def create(
        self,
        *,
        size_bytes: int,
        sha256: str,
        region: str | None = None,
        project: str | None = None,
    ) -> _models.UploadCreated:
        """Create an upload for a docker save or OCI layout tar.

        Args:
            size_bytes: The archive size, from 1 to 5 GiB.
            sha256: The lowercase hex SHA-256 of the archive.
            region: The region of the bucket; the project default region when omitted.
            project: The project id or name; the client's project when omitted.

        Returns:
            The upload id and the presigned PUT URL and headers.

        Example:
            >>> upload = await si.uploads.create(size_bytes=5, sha256="a" * 64)
            >>> upload.headers.content_length
            '5'
        """
        body = _models.UploadCreate(size_bytes=size_bytes, sha256=sha256, region=region)
        return _parse_upload(await self._client._send(_create_spec(self._client._config, body, project)))


def _create_spec(config: _core.Config, body: _models.UploadCreate, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "POST", "/uploads", query=query, body=body)


def _parse_upload(response: httpx.Response) -> _models.UploadCreated:
    return _core.api_model(response, _models.UploadCreated)
