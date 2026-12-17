"""The audit log of the organization."""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class Audit:
    """The audit log of the organization.

    Example:
        >>> [entry.action for entry in si.audit.list().entries]
        ['project.create']
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def list(  # noqa: PLR0913 - public API
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        action: str | None = None,
        resource: str | None = None,
        actor: str | None = None,
        from_: int | None = None,
        to: int | None = None,
    ) -> _models.AuditPage:
        """Return one page of the audit log, newest first.

        Args:
            limit: The most rows to return, 1 to 200.
            cursor: The `next_cursor` of the previous page.
            action: Only the rows of this action, such as `project.create`.
            resource: Only the rows of this resource, such as "svm" or "project".
            actor: Only the rows of this actor, exactly.
            from_: Only the rows at or after this Unix epoch millisecond.
            to: Only the rows before this Unix epoch millisecond.

        Returns:
            The entries and the next cursor.

        Example:
            >>> si.audit.list(limit=50).entries[0].action
            'svm.create'
        """
        spec = _list_spec(self._client._config, limit, cursor, action, resource, actor, from_, to)
        return _parse_audit_page(self._client._send(spec))

    def actors(self) -> _models.AuditActors:
        """Return every actor of the organization's audit rows.

        Returns:
            The actors with their kind and display name, sorted by kind and then by name.

        Example:
            >>> si.audit.actors().actors[0].name
            'Ada Byron'
        """
        return _parse_audit_actors(self._client._send(_actors_spec(self._client._config)))


class AsyncAudit:
    """The audit log of the organization, for AsyncSlashinfra.

    Example:
        >>> [entry.action for entry in (await si.audit.list()).entries]
        ['project.create']
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def list(  # noqa: PLR0913 - public API
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        action: str | None = None,
        resource: str | None = None,
        actor: str | None = None,
        from_: int | None = None,
        to: int | None = None,
    ) -> _models.AuditPage:
        """Return one page of the audit log, newest first.

        Args:
            limit: The most rows to return, 1 to 200.
            cursor: The `next_cursor` of the previous page.
            action: Only the rows of this action, such as `project.create`.
            resource: Only the rows of this resource, such as "svm" or "project".
            actor: Only the rows of this actor, exactly.
            from_: Only the rows at or after this Unix epoch millisecond.
            to: Only the rows before this Unix epoch millisecond.

        Returns:
            The entries and the next cursor.

        Example:
            >>> (await si.audit.list(limit=50)).entries[0].action
            'svm.create'
        """
        spec = _list_spec(self._client._config, limit, cursor, action, resource, actor, from_, to)
        return _parse_audit_page(await self._client._send(spec))

    async def actors(self) -> _models.AuditActors:
        """Return every actor of the organization's audit rows.

        Returns:
            The actors with their kind and display name, sorted by kind and then by name.

        Example:
            >>> (await si.audit.actors()).actors[0].name
            'Ada Byron'
        """
        return _parse_audit_actors(await self._client._send(_actors_spec(self._client._config)))


def _list_spec(  # noqa: PLR0913, PLR0917 - one argument per query field
    config: _core.Config,
    limit: int | None,
    cursor: str | None,
    action: str | None,
    resource: str | None,
    actor: str | None,
    from_: int | None,
    to: int | None,
) -> _core.RequestSpec:
    query: list[tuple[str, str]] = []
    if limit is not None:
        query.append(("limit", str(limit)))
    if cursor is not None:
        query.append(("cursor", cursor))
    if action is not None:
        query.append(("action", action))
    if resource is not None:
        query.append(("resource", resource))
    if actor is not None:
        query.append(("actor", actor))
    if from_ is not None:
        query.append(("from", str(from_)))
    if to is not None:
        query.append(("to", str(to)))
    return _core.api_spec(config, "GET", "/audit", query=query)


def _actors_spec(config: _core.Config) -> _core.RequestSpec:
    return _core.api_spec(config, "GET", "/audit/actors")


def _parse_audit_page(response: httpx.Response) -> _models.AuditPage:
    return _core.api_model(response, _models.AuditPage)


def _parse_audit_actors(response: httpx.Response) -> _models.AuditActors:
    return _core.api_model(response, _models.AuditActors)
