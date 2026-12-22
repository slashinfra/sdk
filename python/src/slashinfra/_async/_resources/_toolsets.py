"""The catalog of the toolsets that an SVM can carry."""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra._async._client import AsyncSlashinfra


class AsyncToolsets:
    """The toolset catalog, for AsyncSlashinfra.

    Example:
        >>> [toolset.name for toolset in (await si.toolsets.list()).items]
        ['node', 'browser']
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def list(self) -> _models.ToolsetList:
        """Return the toolset catalog.

        Returns:
            Every toolset with what it includes, needs and provides.

        Example:
            >>> (await si.toolsets.list()).items[0].name
            'node'
        """
        return _parse_toolset_list(await self._client._send(_list_spec(self._client._config)))


def _list_spec(config: _core.Config) -> _core.RequestSpec:
    return _core.api_spec(config, "GET", "/toolsets")


def _parse_toolset_list(response: httpx.Response) -> _models.ToolsetList:
    return _core.api_model(response, _models.ToolsetList)
