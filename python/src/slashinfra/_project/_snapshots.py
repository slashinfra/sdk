"""The disk snapshots of one project, without a `project` option."""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING

from slashinfra import _models

if TYPE_CHECKING:
    from slashinfra._resources._snapshots import AsyncSnapshots, Snapshots


class ProjectSnapshots:
    """The disk snapshots of one project, without a `project` option.

    Example:
        >>> acme.snapshots.get("before-upgrade").name
        'before-upgrade'
    """

    def __init__(self, inner: Snapshots) -> None:
        self._inner = inner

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
