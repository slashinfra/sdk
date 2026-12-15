"""The agent sessions of one project, without a `project` option."""

from __future__ import annotations

from typing import TYPE_CHECKING

from slashinfra import _models

if TYPE_CHECKING:
    from slashinfra._resources._agent_sessions import AgentSessions, AsyncAgentSessions


class ProjectAgentSessions:
    """The agent sessions of one project, without a `project` option."""

    def __init__(self, inner: AgentSessions) -> None:
        self._inner = inner

    def list(self, *, seen: str | None = None) -> _models.AgentSessionList:
        """Return the agent sessions of the view's project, newest change first.

        Args:
            seen: The cursor of the previous list.

        Returns:
            One page of agent sessions.

        Example:
            >>> acme.agent_sessions.list().sessions
            []
        """
        return self._inner.list(seen=seen)

    def delete(self, id: str) -> None:
        """Delete one agent session record.

        Args:
            id: The agent session id.

        Example:
            >>> acme.agent_sessions.delete("01JCK3AAAAAAAAAAAAAAAAAAAA")
        """
        self._inner.delete(id)


class AsyncProjectAgentSessions:
    """The agent sessions of one project, for AsyncProjectClient."""

    def __init__(self, inner: AsyncAgentSessions) -> None:
        self._inner = inner

    async def list(self, *, seen: str | None = None) -> _models.AgentSessionList:
        """Return the agent sessions of the view's project, newest change first.

        Args:
            seen: The cursor of the previous list.

        Returns:
            One page of agent sessions.

        Example:
            >>> (await acme.agent_sessions.list()).sessions
            []
        """
        return await self._inner.list(seen=seen)

    async def delete(self, id: str) -> None:
        """Delete one agent session record.

        Args:
            id: The agent session id.

        Example:
            >>> await acme.agent_sessions.delete("01JCK3AAAAAAAAAAAAAAAAAAAA")
        """
        await self._inner.delete(id)
