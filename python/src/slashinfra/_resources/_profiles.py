"""The workload profiles of a project."""

from __future__ import annotations

import builtins
from collections.abc import Mapping
from typing import TYPE_CHECKING, Unpack

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra import _fields
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class Profiles:
    """The workload profiles of a project.

    Example:
        >>> profile = si.profiles.create(name="worker", env={"DEBUG": "1"})
        >>> profile.name
        'worker'
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def list(self, *, project: str | None = None) -> builtins.list[_models.Profile]:
        """Return every profile of a project.

        Args:
            project: The project id or name; the client's project when omitted.

        Returns:
            The profiles of the project.

        Example:
            >>> [profile.name for profile in si.profiles.list()]
            ['dev']
        """
        return _parse_profile_list(self._client._send(_list_spec(self._client._config, project)))

    def create(self, **fields: Unpack[_fields.ProfileCreate]) -> _models.Profile:
        """Create a profile.

        Args:
            **fields: The create fields, such as `name`, `env` or `toolsets`.

        Returns:
            The new profile.

        Example:
            >>> si.profiles.create(name="worker", toolsets=["node"]).id
            'prof_6f1c0f0e8a'
        """
        return _parse_profile(self._client._send(_create_spec(self._client._config, fields)))

    def get(self, ref: str, *, project: str | None = None) -> _models.Profile:
        """Return one profile.

        Args:
            ref: The profile id or name.
            project: The project id or name; the client's project when omitted.

        Returns:
            The profile.

        Example:
            >>> si.profiles.get("worker").name
            'worker'
        """
        return _parse_profile(self._client._send(_get_spec(self._client._config, ref, project)))

    def update(
        self,
        ref: str,
        *,
        project: str | None = None,
        **fields: Unpack[_fields.ProfileUpdate],
    ) -> _models.Profile:
        """Update a profile.

        Args:
            ref: The profile id or name.
            project: The project id or name; the client's project when omitted.
            **fields: The fields to change, such as `name` or `env`.

        Returns:
            The updated profile.

        Example:
            >>> si.profiles.update("worker", toolsets=["node", "browser"]).toolsets
            ['node', 'browser']
        """
        return _parse_profile(self._client._send(_update_spec(self._client._config, ref, project, fields)))

    def delete(self, ref: str, *, project: str | None = None) -> None:
        """Delete a profile.

        Args:
            ref: The profile id or name.
            project: The project id or name; the client's project when omitted.

        Example:
            >>> si.profiles.delete("worker")
        """
        _core.api_checked(self._client._send(_delete_spec(self._client._config, ref, project)))


class AsyncProfiles:
    """The workload profiles of a project, for AsyncSlashinfra.

    Example:
        >>> profile = await si.profiles.create(name="worker", env={"DEBUG": "1"})
        >>> profile.name
        'worker'
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def list(self, *, project: str | None = None) -> builtins.list[_models.Profile]:
        """Return every profile of a project.

        Args:
            project: The project id or name; the client's project when omitted.

        Returns:
            The profiles of the project.

        Example:
            >>> [profile.name for profile in await si.profiles.list()]
            ['dev']
        """
        return _parse_profile_list(await self._client._send(_list_spec(self._client._config, project)))

    async def create(self, **fields: Unpack[_fields.ProfileCreate]) -> _models.Profile:
        """Create a profile.

        Args:
            **fields: The create fields, such as `name`, `env` or `toolsets`.

        Returns:
            The new profile.

        Example:
            >>> (await si.profiles.create(name="worker")).id
            'prof_6f1c0f0e8a'
        """
        return _parse_profile(await self._client._send(_create_spec(self._client._config, fields)))

    async def get(self, ref: str, *, project: str | None = None) -> _models.Profile:
        """Return one profile.

        Args:
            ref: The profile id or name.
            project: The project id or name; the client's project when omitted.

        Returns:
            The profile.

        Example:
            >>> (await si.profiles.get("worker")).name
            'worker'
        """
        return _parse_profile(await self._client._send(_get_spec(self._client._config, ref, project)))

    async def update(
        self,
        ref: str,
        *,
        project: str | None = None,
        **fields: Unpack[_fields.ProfileUpdate],
    ) -> _models.Profile:
        """Update a profile.

        Args:
            ref: The profile id or name.
            project: The project id or name; the client's project when omitted.
            **fields: The fields to change, such as `name` or `env`.

        Returns:
            The updated profile.

        Example:
            >>> (await si.profiles.update("worker", name="build")).name
            'build'
        """
        return _parse_profile(await self._client._send(_update_spec(self._client._config, ref, project, fields)))

    async def delete(self, ref: str, *, project: str | None = None) -> None:
        """Delete a profile.

        Args:
            ref: The profile id or name.
            project: The project id or name; the client's project when omitted.

        Example:
            >>> await si.profiles.delete("worker")
        """
        _core.api_checked(await self._client._send(_delete_spec(self._client._config, ref, project)))


def _profiles_path(ref: str | None = None) -> str:
    return "/profiles" if ref is None else f"/profiles/{_core.quote_path(ref)}"


def _list_spec(config: _core.Config, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "GET", _profiles_path(), query=query)


def _create_spec(config: _core.Config, fields: Mapping[str, object]) -> _core.RequestSpec:
    body = _models.ProfileCreate.model_validate(_core.with_project(dict(fields), config))
    return _core.api_spec(config, "POST", _profiles_path(), body=body)


def _get_spec(config: _core.Config, ref: str, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "GET", _profiles_path(ref), query=query)


def _update_spec(
    config: _core.Config, ref: str, project: str | None, fields: Mapping[str, object]
) -> _core.RequestSpec:
    body = _models.ProfileUpdate.model_validate(dict(fields))
    query = _core.project_query(config, project)
    return _core.api_spec(config, "PUT", _profiles_path(ref), query=query, body=body)


def _delete_spec(config: _core.Config, ref: str, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "DELETE", _profiles_path(ref), query=query)


def _parse_profile_list(response: httpx.Response) -> builtins.list[_models.Profile]:
    return _core.api_model_list(response, _models.Profile)


def _parse_profile(response: httpx.Response) -> _models.Profile:
    return _core.api_model(response, _models.Profile)
