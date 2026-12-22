"""The API key of this client."""

from __future__ import annotations

from typing import TYPE_CHECKING

from slashinfra import _models

if TYPE_CHECKING:
    from slashinfra._async._client import AsyncSlashinfra


class AsyncKeys:
    """The API key of this client and its identity, for AsyncSlashinfra.

    Example:
        >>> (await si.keys.whoami()).root.org_name
        'Acme Inc.'
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def whoami(self) -> _models.Whoami:
        """Return the organization and key of this client's API key.

        Returns:
            The generated Whoami model.

        Example:
            >>> (await si.keys.whoami()).root.org_name
            'Acme Inc.'
        """
        return await self._client.whoami()
