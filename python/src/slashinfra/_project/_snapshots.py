"""The disk snapshots of one project, without a `project` option."""

from __future__ import annotations

import builtins
from collections.abc import Callable
from typing import TYPE_CHECKING

from slashinfra import _models

if TYPE_CHECKING:
    from slashinfra._resources._snapshots import Archive, AsyncSnapshots, Snapshots


class ProjectSnapshots:
    """The disk snapshots of one project, without a `project` option.

    Example:
        >>> acme.snapshots.get("before-upgrade").name
        'before-upgrade'
    """

    def __init__(self, inner: Snapshots) -> None:
        self._inner = inner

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
    ) -> _models.SnapshotCreated:
        """Create a snapshot in the view's project from an image or an archive.

        Args:
            image: The registry image reference, such as `postgres:17`.
            archive: A path or binary file object of a docker save or OCI layout tar.
            name: The snapshot name; the server chooses one when omitted.
            platform: The image platform; only `linux/amd64` is supported.
            registry: The registry connection id or host.
            wait: Wait until the snapshot is ready; true by default.
            timeout: How long to wait, in seconds; 1800 by default.
            on_progress: Called with each polled snapshot record.

        Returns:
            The snapshot record, with `reused` from the create answer.

        Example:
            >>> acme.snapshots.create(image="postgres:17").state
            'ready'
        """
        return self._inner.create(
            image=image,
            archive=archive,
            name=name,
            platform=platform,
            registry=registry,
            wait=wait,
            timeout=timeout,
            on_progress=on_progress,
        )

    def list(self) -> builtins.list[_models.Snapshot]:
        """Return every snapshot of the view's project, newest first.

        Returns:
            The snapshots.

        Example:
            >>> [snapshot.name for snapshot in acme.snapshots.list()]
            ['before-upgrade']
        """
        return self._inner.list()

    def get(self, ref: str) -> _models.Snapshot:
        """Return one snapshot of the view's project by id or name.

        Args:
            ref: The snapshot id or name.

        Returns:
            The snapshot.

        Example:
            >>> acme.snapshots.get("before-upgrade").state
            'ready'
        """
        return self._inner.get(ref)

    def update(self, ref: str, name: str) -> _models.Snapshot:
        """Rename a snapshot of the view's project.

        Args:
            ref: The snapshot id or name.
            name: The new name.

        Returns:
            The updated snapshot.

        Example:
            >>> acme.snapshots.update("before-upgrade", "before-v2").name
            'before-v2'
        """
        return self._inner.update(ref, name)

    def delete(self, ref: str) -> None:
        """Delete a snapshot of the view's project.

        Args:
            ref: The snapshot id or name.

        Example:
            >>> acme.snapshots.delete("before-upgrade")
        """
        self._inner.delete(ref)


class AsyncProjectSnapshots:
    """The disk snapshots of one project, for AsyncProjectClient.

    Example:
        >>> (await acme.snapshots.get("before-upgrade")).name
        'before-upgrade'
    """

    def __init__(self, inner: AsyncSnapshots) -> None:
        self._inner = inner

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
    ) -> _models.SnapshotCreated:
        """Create a snapshot in the view's project from an image or an archive.

        Args:
            image: The registry image reference, such as `postgres:17`.
            archive: A path or binary file object of a docker save or OCI layout tar.
            name: The snapshot name; the server chooses one when omitted.
            platform: The image platform; only `linux/amd64` is supported.
            registry: The registry connection id or host.
            wait: Wait until the snapshot is ready; true by default.
            timeout: How long to wait, in seconds; 1800 by default.
            on_progress: Called with each polled snapshot record.

        Returns:
            The snapshot record, with `reused` from the create answer.

        Example:
            >>> (await acme.snapshots.create(image="postgres:17")).state
            'ready'
        """
        return await self._inner.create(
            image=image,
            archive=archive,
            name=name,
            platform=platform,
            registry=registry,
            wait=wait,
            timeout=timeout,
            on_progress=on_progress,
        )

    async def list(self) -> builtins.list[_models.Snapshot]:
        """Return every snapshot of the view's project, newest first.

        Returns:
            The snapshots.

        Example:
            >>> [snapshot.name for snapshot in await acme.snapshots.list()]
            ['before-upgrade']
        """
        return await self._inner.list()

    async def get(self, ref: str) -> _models.Snapshot:
        """Return one snapshot of the view's project by id or name.

        Args:
            ref: The snapshot id or name.

        Returns:
            The snapshot.

        Example:
            >>> (await acme.snapshots.get("before-upgrade")).state
            'ready'
        """
        return await self._inner.get(ref)

    async def update(self, ref: str, name: str) -> _models.Snapshot:
        """Rename a snapshot of the view's project.

        Args:
            ref: The snapshot id or name.
            name: The new name.

        Returns:
            The updated snapshot.

        Example:
            >>> (await acme.snapshots.update("before-upgrade", "before-v2")).name
            'before-v2'
        """
        return await self._inner.update(ref, name)

    async def delete(self, ref: str) -> None:
        """Delete a snapshot of the view's project.

        Args:
            ref: The snapshot id or name.

        Example:
            >>> await acme.snapshots.delete("before-upgrade")
        """
        await self._inner.delete(ref)
