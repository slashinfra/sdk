"""The disk snapshots of the organization."""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class Snapshots:
    """The disk snapshots of the organization.

    Example:
        >>> [snapshot.name for snapshot in si.snapshots.list()]
        ['before-upgrade']
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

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
