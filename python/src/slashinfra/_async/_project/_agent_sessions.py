"""The agent sessions of one project, without a `project` option."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from slashinfra import _models

if TYPE_CHECKING:
    pass


class AsyncProjectAgentSessions(Protocol):
    """The agent sessions of one project, for AsyncProjectClient."""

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
        ...

    async def delete(self, id: str) -> None:
        """Delete one agent session record.

        Args:
            id: The agent session id.

        Example:
            >>> await acme.agent_sessions.delete("01JCK3AAAAAAAAAAAAAAAAAAAA")
        """
        ...
