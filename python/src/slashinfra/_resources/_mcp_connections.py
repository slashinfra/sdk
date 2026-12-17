"""The MCP connections of the signed-in person."""

from __future__ import annotations

import builtins
from collections.abc import Sequence
from typing import TYPE_CHECKING, Literal

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class McpConnections:
    """The MCP connections of the signed-in person.

    Example:
        >>> si.mcp_connections.list()[0].client_name
        'Claude Code'
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def list(self) -> builtins.list[_models.McpConnection]:
        """Return the MCP connections of the signed-in person, newest first.

        Returns:
            The connections with their client, access and project scope.

        Example:
            >>> [connection.id for connection in si.mcp_connections.list()]
            ['mcp_6f1c0f0e8a']
        """
        spec = _core.api_spec(self._client._config, "GET", "/mcp-connections")
        return _core.api_model_list(self._client._send(spec), _models.McpConnection)

    def save(
        self,
        client_id: str,
        *,
        access: Literal["read", "full"],
        projects: Literal["*"] | Sequence[str],
    ) -> _models.McpConnection:
        """Create or update the person's connection to a discovered OAuth client.

        Args:
            client_id: The client id URL of a stored client discovered by CIMD.
            access: `read` or `full`.
            projects: The project ids that the connection may name, or `*` for all.

        Returns:
            The saved connection.

        Example:
            >>> si.mcp_connections.save(
            ...     "https://claude.ai/oauth/claude-code-client-metadata",
            ...     access="read",
            ...     projects=["proj_6f1c0f0e8a"],
            ... ).access
            <Access.read: 'read'>
        """
        value: object = projects if isinstance(projects, str) else list(projects)
        body = _models.McpConnectionSave.model_validate({"client_id": client_id, "access": access, "projects": value})
        spec = _core.api_spec(self._client._config, "PUT", "/mcp-connections", body=body)
        return _core.api_model(self._client._send(spec), _models.McpConnection)

    def delete(self, id: str) -> None:
        """Delete one of the person's MCP connections.

        Args:
            id: The MCP connection id.

        Example:
            >>> si.mcp_connections.delete("mcp_6f1c0f0e8a")
        """
        spec = _core.api_spec(self._client._config, "DELETE", f"/mcp-connections/{_core.quote_path(id)}")
        _core.api_checked(self._client._send(spec))


class AsyncMcpConnections:
    """The MCP connections of the signed-in person, for AsyncSlashinfra.

    Example:
        >>> connections = await si.mcp_connections.list()
        >>> connections[0].client_name
        'Claude Code'
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def list(self) -> builtins.list[_models.McpConnection]:
        """Return the MCP connections of the signed-in person, newest first.

        Returns:
            The connections with their client, access and project scope.

        Example:
            >>> [connection.id for connection in await si.mcp_connections.list()]
            ['mcp_6f1c0f0e8a']
        """
        spec = _core.api_spec(self._client._config, "GET", "/mcp-connections")
        return _core.api_model_list(await self._client._send(spec), _models.McpConnection)

    async def save(
        self,
        client_id: str,
        *,
        access: Literal["read", "full"],
        projects: Literal["*"] | Sequence[str],
    ) -> _models.McpConnection:
        """Create or update the person's connection to a discovered OAuth client.

        Args:
            client_id: The client id URL of a stored client discovered by CIMD.
            access: `read` or `full`.
            projects: The project ids that the connection may name, or `*` for all.

        Returns:
            The saved connection.

        Example:
            >>> connection = await si.mcp_connections.save(
            ...     "https://claude.ai/oauth/claude-code-client-metadata",
            ...     access="read",
            ...     projects=["proj_6f1c0f0e8a"],
            ... )
            >>> connection.access
            <Access.read: 'read'>
        """
        value: object = projects if isinstance(projects, str) else list(projects)
        body = _models.McpConnectionSave.model_validate({"client_id": client_id, "access": access, "projects": value})
        spec = _core.api_spec(self._client._config, "PUT", "/mcp-connections", body=body)
        return _core.api_model(await self._client._send(spec), _models.McpConnection)

    async def delete(self, id: str) -> None:
        """Delete one of the person's MCP connections.

        Args:
            id: The MCP connection id.

        Example:
            >>> await si.mcp_connections.delete("mcp_6f1c0f0e8a")
        """
        spec = _core.api_spec(self._client._config, "DELETE", f"/mcp-connections/{_core.quote_path(id)}")
        _core.api_checked(await self._client._send(spec))
