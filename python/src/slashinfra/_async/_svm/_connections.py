"""The connections attached to one SVM."""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import quote

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from ._handle import AsyncSvm


class AsyncSvmConnections:
    """The connections attached to one SVM, for AsyncSvm.

    Example:
        >>> detail = await vm.connections.add("github")
        >>> [use.name for use in detail.connections or []]
        ['github']
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm

    async def attach(self, name: str) -> _models.SvmDetail:
        """Attach one connection to the SVM, by id or name.

        Args:
            name: The connection id or its name in the project.

        Returns:
            The SVM detail with its attachments.

        Example:
            >>> detail = await vm.connections.attach("github")
            >>> detail.connections[0].status
            'active'
        """
        return _parse_detail(await self._svm._client._send(_spec(self._svm, "PUT", name)))

    async def detach(self, name: str) -> _models.SvmDetail:
        """Detach one connection from the SVM, by id or name.

        Args:
            name: The connection id or its name in the project.

        Returns:
            The SVM detail with its remaining attachments.

        Example:
            >>> detail = await vm.connections.detach("github")
            >>> detail.connections
            []
        """
        return _parse_detail(await self._svm._client._send(_spec(self._svm, "DELETE", name)))

    async def add(self, name: str) -> _models.SvmDetail:
        """Older name of `attach`: attach one connection to the SVM, by id or name.

        Args:
            name: The connection id or its name in the project.

        Returns:
            The SVM detail with its attachments.

        Example:
            >>> detail = await vm.connections.add("github")
            >>> detail.connections[0].status
            'active'
        """
        return await self.attach(name)

    async def remove(self, name: str) -> _models.SvmDetail:
        """Older name of `detach`: detach one connection from the SVM, by id or name.

        Args:
            name: The connection id or its name in the project.

        Returns:
            The SVM detail with its remaining attachments.

        Example:
            >>> detail = await vm.connections.remove("github")
            >>> detail.connections
            []
        """
        return await self.detach(name)


def _spec(svm: AsyncSvm, method: str, name: str) -> _core.RequestSpec:
    query = _core.project_query(svm._client._config, None)
    return _core.api_spec(
        svm._client._config,
        method,
        f"/svms/{quote(svm.id, safe='')}/connections/{quote(name, safe='')}",
        query=query,
    )


def _parse_detail(response: httpx.Response) -> _models.SvmDetail:
    return _core.api_model(response, _models.SvmDetail)
