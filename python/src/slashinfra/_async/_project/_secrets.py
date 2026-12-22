"""The secrets of one project, without a `project` option."""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING, Protocol, Unpack

from slashinfra import _models

if TYPE_CHECKING:
    from ._types import SecretCreateFields


class AsyncProjectSecrets(Protocol):
    """The secrets of one project, for AsyncProjectClient.

    Example:
        >>> (await acme.secrets.create(name="openai", value="sk-...")).name
        'openai'
    """

    async def list(self) -> builtins.list[_models.Secret]:
        """Return every secret of the view's project, without its value.

        Returns:
            The secrets.

        Example:
            >>> [secret.name for secret in await acme.secrets.list()]
            ['openai']
        """
        ...

    async def create(self, **fields: Unpack[SecretCreateFields]) -> _models.Secret:
        """Create a secret in the view's project.

        Args:
            **fields: The create fields, `name` and `value`, and an optional `description`.

        Returns:
            The new secret, without its value.

        Example:
            >>> (await acme.secrets.create(name="openai", value="sk-...")).version
            1
        """
        ...

    async def update(self, ref: str, description: str | None) -> _models.Secret:
        """Change the description of a secret of the view's project.

        Args:
            ref: The secret id or name.
            description: The new description, or None to remove it.

        Returns:
            The updated secret.

        Example:
            >>> (await acme.secrets.update("openai", "production key")).description
            'production key'
        """
        ...

    async def replace(self, ref: str, value: str) -> _models.Secret:
        """Replace the value of a secret of the view's project.

        Args:
            ref: The secret id or name.
            value: The new value; it is never returned.

        Returns:
            The updated secret.

        Example:
            >>> (await acme.secrets.replace("openai", "sk-new")).version
            2
        """
        ...

    async def delete(self, ref: str) -> None:
        """Delete a secret of the view's project.

        Args:
            ref: The secret id or name.

        Example:
            >>> await acme.secrets.delete("openai")
        """
        ...
