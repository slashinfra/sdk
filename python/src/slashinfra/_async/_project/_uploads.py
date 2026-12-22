"""Archive uploads of one project, without a `project` option."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from slashinfra import _models

if TYPE_CHECKING:
    pass


class AsyncProjectUploads(Protocol):
    """Archive uploads of one project, for AsyncProjectClient.

    Example:
        >>> (await acme.uploads.create(size_bytes=5, sha256="a" * 64)).method
        'PUT'
    """

    async def create(self, *, size_bytes: int, sha256: str, region: str | None = None) -> _models.UploadCreated:
        """Create an upload in the view's project.

        Args:
            size_bytes: The archive size, from 1 to 5 GiB.
            sha256: The lowercase hex SHA-256 of the archive.
            region: The region of the bucket; the project default region when omitted.

        Returns:
            The upload id and the presigned PUT URL and headers.

        Example:
            >>> (await acme.uploads.create(size_bytes=5, sha256="a" * 64)).method
            'PUT'
        """
        ...
