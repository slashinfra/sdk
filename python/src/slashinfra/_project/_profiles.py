"""The workload profiles of one project, without a `project` option."""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING, Unpack

from slashinfra import _models

if TYPE_CHECKING:
    from slashinfra import _fields
    from slashinfra._resources._profiles import AsyncProfiles, Profiles

    from ._types import ProfileCreateFields


class ProjectProfiles:
    """The workload profiles of one project, without a `project` option.

    Example:
        >>> acme.profiles.create(name="worker").name
        'worker'
    """

    def __init__(self, inner: Profiles) -> None:
        self._inner = inner

    def list(self) -> builtins.list[_models.Profile]:
        """Return every profile of the view's project.

        Returns:
            The profiles of the project.

        Example:
            >>> [profile.name for profile in acme.profiles.list()]
            ['worker']
        """
        return self._inner.list()

    def create(self, **fields: Unpack[ProfileCreateFields]) -> _models.Profile:
        """Create a profile in the view's project.

        Args:
            **fields: The create fields, such as `name`, `env` or `toolsets`.

        Returns:
            The new profile.

        Example:
            >>> acme.profiles.create(name="worker", toolsets=["node"]).name
            'worker'
        """
        return self._inner.create(**fields)

    def get(self, ref: str) -> _models.Profile:
        """Return one profile of the view's project.

        Args:
            ref: The profile id or name.

        Returns:
            The profile.

        Example:
            >>> acme.profiles.get("worker").name
            'worker'
        """
        return self._inner.get(ref)

    def update(self, ref: str, **fields: Unpack[_fields.ProfileUpdate]) -> _models.Profile:
        """Update a profile of the view's project.

        Args:
            ref: The profile id or name.
            **fields: The fields to change, such as `name` or `env`.

        Returns:
            The updated profile.

        Example:
            >>> acme.profiles.update("worker", concurrency=2).concurrency
            2
        """
        return self._inner.update(ref, **fields)

    def delete(self, ref: str) -> None:
        """Delete a profile of the view's project.

        Args:
            ref: The profile id or name.

        Example:
            >>> acme.profiles.delete("worker")
        """
        self._inner.delete(ref)


class AsyncProjectProfiles:
    """The workload profiles of one project, for AsyncProjectClient.

    Example:
        >>> (await acme.profiles.create(name="worker")).name
        'worker'
    """

    def __init__(self, inner: AsyncProfiles) -> None:
        self._inner = inner

    async def list(self) -> builtins.list[_models.Profile]:
        """Return every profile of the view's project.

        Returns:
            The profiles of the project.

        Example:
            >>> [profile.name for profile in await acme.profiles.list()]
            ['worker']
        """
        return await self._inner.list()

    async def create(self, **fields: Unpack[ProfileCreateFields]) -> _models.Profile:
        """Create a profile in the view's project.

        Args:
            **fields: The create fields, such as `name`, `env` or `toolsets`.

        Returns:
            The new profile.

        Example:
            >>> (await acme.profiles.create(name="worker", toolsets=["node"])).name
            'worker'
        """
        return await self._inner.create(**fields)

    async def get(self, ref: str) -> _models.Profile:
        """Return one profile of the view's project.

        Args:
            ref: The profile id or name.

        Returns:
            The profile.

        Example:
            >>> (await acme.profiles.get("worker")).name
            'worker'
        """
        return await self._inner.get(ref)

    async def update(self, ref: str, **fields: Unpack[_fields.ProfileUpdate]) -> _models.Profile:
        """Update a profile of the view's project.

        Args:
            ref: The profile id or name.
            **fields: The fields to change, such as `name` or `env`.

        Returns:
            The updated profile.

        Example:
            >>> (await acme.profiles.update("worker", concurrency=2)).concurrency
            2
        """
        return await self._inner.update(ref, **fields)

    async def delete(self, ref: str) -> None:
        """Delete a profile of the view's project.

        Args:
            ref: The profile id or name.

        Example:
            >>> await acme.profiles.delete("worker")
        """
        await self._inner.delete(ref)
