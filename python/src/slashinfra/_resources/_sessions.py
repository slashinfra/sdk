"""The console sessions and CLI and agent logins of the signed-in person."""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class Sessions:
    """The console sessions and CLI and agent logins of the signed-in person.

    Example:
        >>> si.sessions.list()[0].kind
        <Kind.cli: 'cli'>
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def list(self) -> builtins.list[_models.Session]:
        """Return the person's unexpired sessions and logins, newest first.

        Returns:
            The sessions, each with its kind and whether it is the current one.

        Example:
            >>> [session.id for session in si.sessions.list()]
            ['grt_6f1c0f0e8a']
        """
        spec = _core.api_spec(self._client._config, "GET", "/sessions")
        return _core.api_model_list(self._client._send(spec), _models.Session)

    def delete(self, id: str) -> None:
        """Sign out one session or login of the person.

        Args:
            id: The session id, `ses_...` or `grt_...`.

        Example:
            >>> si.sessions.delete("grt_6f1c0f0e8a")
        """
        spec = _core.api_spec(self._client._config, "DELETE", f"/sessions/{_core.quote_path(id)}")
        _core.api_checked(self._client._send(spec))


class AsyncSessions:
    """The console sessions and CLI and agent logins of the signed-in person, for AsyncSlashinfra.

    Example:
        >>> sessions = await si.sessions.list()
        >>> sessions[0].kind
        <Kind.cli: 'cli'>
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def list(self) -> builtins.list[_models.Session]:
        """Return the person's unexpired sessions and logins, newest first.

        Returns:
            The sessions, each with its kind and whether it is the current one.

        Example:
            >>> [session.id for session in await si.sessions.list()]
            ['grt_6f1c0f0e8a']
        """
        spec = _core.api_spec(self._client._config, "GET", "/sessions")
        return _core.api_model_list(await self._client._send(spec), _models.Session)

    async def delete(self, id: str) -> None:
        """Sign out one session or login of the person.

        Args:
            id: The session id, `ses_...` or `grt_...`.

        Example:
            >>> await si.sessions.delete("grt_6f1c0f0e8a")
        """
        spec = _core.api_spec(self._client._config, "DELETE", f"/sessions/{_core.quote_path(id)}")
        _core.api_checked(await self._client._send(spec))
