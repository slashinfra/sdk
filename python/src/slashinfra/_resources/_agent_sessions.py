"""The agent sessions of the organization."""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class AgentSessions:
    """The agent sessions of the organization.

    Example:
        >>> [session.agent for session in si.agent_sessions.list().sessions]
        ['claude']
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def list(self, *, project: str | None = None, seen: str | None = None) -> _models.AgentSessionList:
        """Return the agent sessions, newest change first.

        Args:
            project: The project id or name; the client's project when omitted.
            seen: A push subscription endpoint to mark as seen.

        Returns:
            The sessions and their state.

        Example:
            >>> si.agent_sessions.list().sessions[0].state
            'working'
        """
        spec = _list_spec(self._client._config, project, seen)
        return _parse_session_list(self._client._send(spec))

    def delete(self, id: str) -> None:
        """Delete one agent session record.

        Args:
            id: The session record id.

        Example:
            >>> si.agent_sessions.delete("01JCK3AAAAAAAAAAAAAAAAAAAA")
        """
        _core.api_checked(self._client._send(_delete_spec(self._client._config, id)))


class AsyncAgentSessions:
    """The agent sessions of the organization, for AsyncSlashinfra.

    Example:
        >>> [session.agent for session in (await si.agent_sessions.list()).sessions]
        ['claude']
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def list(self, *, project: str | None = None, seen: str | None = None) -> _models.AgentSessionList:
        """Return the agent sessions, newest change first.

        Args:
            project: The project id or name; the client's project when omitted.
            seen: A push subscription endpoint to mark as seen.

        Returns:
            The sessions and their state.

        Example:
            >>> (await si.agent_sessions.list()).sessions[0].state
            'working'
        """
        spec = _list_spec(self._client._config, project, seen)
        return _parse_session_list(await self._client._send(spec))

    async def delete(self, id: str) -> None:
        """Delete one agent session record.

        Args:
            id: The session record id.

        Example:
            >>> await si.agent_sessions.delete("01JCK3AAAAAAAAAAAAAAAAAAAA")
        """
        _core.api_checked(await self._client._send(_delete_spec(self._client._config, id)))


def _list_spec(config: _core.Config, project: str | None, seen: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    if seen is not None:
        query.append(("seen", seen))
    return _core.api_spec(config, "GET", "/agent-sessions", query=query)


def _delete_spec(config: _core.Config, id: str) -> _core.RequestSpec:
    return _core.api_spec(config, "DELETE", f"/agent-sessions/{_core.quote_path(id)}")


def _parse_session_list(response: httpx.Response) -> _models.AgentSessionList:
    return _core.api_model(response, _models.AgentSessionList)
