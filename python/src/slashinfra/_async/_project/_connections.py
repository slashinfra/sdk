"""The connections of one project, without a `project` option."""

from __future__ import annotations

import builtins
from collections.abc import Mapping
from typing import TYPE_CHECKING, Protocol, Unpack

from slashinfra import _models

if TYPE_CHECKING:
    from slashinfra import _fields

    from ._types import ProjectConnectionCreateFields


class AsyncProjectConnections(Protocol):
    """The connections of one project, for AsyncProjectClient.

    Example:
        >>> [connection.name for connection in await acme.connections.list()]
        ['github']
    """

    async def list(self, *, provider: str | None = None) -> builtins.list[_models.Connection]:
        """Return the connections of the view's project.

        Args:
            provider: Keep only the connections of this provider id.

        Returns:
            The connections of the project.

        Example:
            >>> [connection.name for connection in await acme.connections.list()]
            ['github']
        """
        ...

    async def create(
        self,
        **fields: Unpack[ProjectConnectionCreateFields],
    ) -> _models.ConnectionAuthorization | _models.ConnectionTailscaleAuthorization | _models.Connection:
        """Start a connection in the view's project.

        Args:
            **fields: The create fields, such as `provider`.

        Returns:
            The authorization answer or the created connection.

        Example:
            >>> await acme.connections.create(provider="github")
        """
        ...

    async def attach(
        self,
        ref: str,
        *,
        svms: builtins.list[str] | None = None,
        labels: Mapping[str, str] | None = None,
        cursor: str | None = None,
    ) -> _models.ConnectionAttachAnswer:
        """Attach one connection to up to 100 SVMs, named or selected by labels.

        Each SVM is changed on its own: check failed.

        Args:
            ref: The connection id or its name in the project.
            svms: 1 to 100 SVM names or ids.
            labels: 1 to 32 labels that every SVM must carry.
            cursor: The `next_cursor` of the previous label page.

        Returns:
            The SVMs that changed and the failures.

        Example:
            >>> page = await acme.connections.attach("sentry", labels={"role": "agent"})
            >>> [svm.name for svm in page.attached]
            ['api']
        """
        ...

    async def detach(
        self,
        ref: str,
        *,
        svms: builtins.list[str] | None = None,
        labels: Mapping[str, str] | None = None,
        cursor: str | None = None,
    ) -> _models.ConnectionDetachAnswer:
        """Detach one connection from up to 100 SVMs, named or selected by labels.

        Each SVM is changed on its own: check failed.

        Args:
            ref: The connection id or its name in the project.
            svms: 1 to 100 SVM names or ids.
            labels: 1 to 32 labels that every SVM must carry.
            cursor: The `next_cursor` of the previous label page.

        Returns:
            The SVMs that changed and the failures.

        Example:
            >>> page = await acme.connections.detach("sentry", svms=["api"])
            >>> [svm.name for svm in page.detached]
            ['api']
        """
        ...

    async def get(self, ref: str) -> _models.ConnectionDetail:
        """Return one connection of the view's project.

        Args:
            ref: The connection id or its name in the project.

        Returns:
            The connection detail.

        Example:
            >>> await acme.connections.get("github")
        """
        ...

    async def update(
        self,
        ref: str,
        **fields: Unpack[_fields.ConnectionUpdate],
    ) -> _models.Connection:
        """Update a connection of the view's project: its name or client secret.

        Args:
            ref: The connection id or its name in the project.
            **fields: The new `name` or `client_secret`.

        Returns:
            The changed connection.

        Example:
            >>> (await acme.connections.update("github", name="work-github")).name
            'work-github'
        """
        ...

    async def delete(self, ref: str) -> None:
        """Delete a connection of the view's project.

        Args:
            ref: The connection id or its name in the project.

        Example:
            >>> await acme.connections.delete("github")
        """
        ...

    async def reconnect(
        self, ref: str
    ) -> _models.ConnectionAuthorization | _models.ConnectionTailscaleAuthorization | _models.Connection:
        """Reconnect a connection of the view's project.

        Args:
            ref: The connection id or its name in the project.

        Returns:
            The authorization answer or the reconnected connection.

        Example:
            >>> await acme.connections.reconnect("github")
        """
        ...

    async def uses(
        self,
        ref: str,
        *,
        cursor: str | None = None,
    ) -> _models.ConnectionUses:
        """Return one page of the SVMs and profiles that use a connection.

        Args:
            ref: The connection id or its name in the project.
            cursor: The `next_cursor` of the previous page.

        Returns:
            One page of uses.

        Example:
            >>> await acme.connections.uses("github")
        """
        ...

    async def repositories(self, ref: str) -> _models.ConnectionRepositoryList:
        """Return every repository that a GitHub connection reaches, the last pushed first.

        Args:
            ref: The connection id or its name in the project.

        Returns:
            The repository names, and `manage_url`, the page at GitHub that changes them.

        Example:
            >>> (await acme.connections.repositories("github")).repositories
        """
        ...

    async def wait(self, id: str, timeout: float) -> _models.ConnectionDetail:
        """Wait until the redirect flow of a connection finishes.

        Args:
            id: The connection id that the flow started.
            timeout: The longest wait in seconds.

        Returns:
            The finished connection detail.

        Example:
            >>> await acme.connections.wait("conn_6f1c0f0e8a", 120)
        """
        ...
