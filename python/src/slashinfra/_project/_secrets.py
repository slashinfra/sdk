"""The secrets of one project, without a `project` option."""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING, Unpack

from slashinfra import _models

if TYPE_CHECKING:
    from slashinfra._resources._secrets import AsyncSecrets, Secrets

    from ._types import SecretCreateFields


class ProjectSecrets:
    """The secrets of one project, without a `project` option and its catalog.

    Example:
        >>> acme.secrets.create(name="openai", value="sk-...").name
        'openai'
    """

    def __init__(self, inner: Secrets) -> None:
        self._inner = inner

    def list(self) -> builtins.list[_models.Secret]:
        """Return every secret of the view's project, without its value.

        Returns:
            The secrets.

        Example:
            >>> [secret.name for secret in acme.secrets.list()]
            ['openai']
        """
        return self._inner.list()

    def create(self, **fields: Unpack[SecretCreateFields]) -> _models.Secret:
        """Create a secret in the view's project.

        Args:
            **fields: The create fields, `name` and `value`, and an optional `description`.

        Returns:
            The new secret, without its value.

        Example:
            >>> acme.secrets.create(name="openai", value="sk-...").version
            1
        """
        return self._inner.create(**fields)

    def update(self, ref: str, description: str | None) -> _models.Secret:
        """Change the description of a secret of the view's project.

        Args:
            ref: The secret id or name.
            description: The new description, or None to remove it.

        Returns:
            The updated secret.

        Example:
            >>> acme.secrets.update("openai", "production key").description
            'production key'
        """
        return self._inner.update(ref, description)

    def replace(self, ref: str, value: str) -> _models.Secret:
        """Replace the value of a secret of the view's project.

        Args:
            ref: The secret id or name.
            value: The new value; it is never returned.

        Returns:
            The updated secret.

        Example:
            >>> acme.secrets.replace("openai", "sk-new").version
            2
        """
        return self._inner.replace(ref, value)

    def delete(self, ref: str) -> None:
        """Delete a secret of the view's project.

        Args:
            ref: The secret id or name.

        Example:
            >>> acme.secrets.delete("openai")
        """
        self._inner.delete(ref)


class AsyncProjectSecrets:
    """The secrets of one project, for AsyncProjectClient.

    Example:
        >>> (await acme.secrets.create(name="openai", value="sk-...")).name
        'openai'
    """

    def __init__(self, inner: AsyncSecrets) -> None:
        self._inner = inner

    async def list(self) -> builtins.list[_models.Secret]:
        """Return every secret of the view's project, without its value.

        Returns:
            The secrets.

        Example:
            >>> [secret.name for secret in await acme.secrets.list()]
            ['openai']
        """
        return await self._inner.list()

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
        return await self._inner.create(**fields)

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
        return await self._inner.update(ref, description)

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
        return await self._inner.replace(ref, value)

    async def delete(self, ref: str) -> None:
        """Delete a secret of the view's project.

        Args:
            ref: The secret id or name.

        Example:
            >>> await acme.secrets.delete("openai")
        """
        await self._inner.delete(ref)
