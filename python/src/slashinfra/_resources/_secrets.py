"""The organization secrets of a project and the injection presets."""

from __future__ import annotations

import builtins
from collections.abc import Mapping
from typing import TYPE_CHECKING, Unpack

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra import _fields
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class Secrets:
    """The organization secrets of a project.

    Example:
        >>> secret = si.secrets.create(name="openai", value="sk-...")
        >>> secret.name
        'openai'
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client
        self.presets = SecretsPresets(client)

    def list(self, *, project: str | None = None) -> builtins.list[_models.Secret]:
        """Return every secret of a project, without its value.

        Args:
            project: The project id or name; the client's project when omitted.

        Returns:
            The secrets.

        Example:
            >>> [secret.name for secret in si.secrets.list()]
            ['openai']
        """
        return _parse_secret_list(self._client._send(_list_spec(self._client._config, project)))

    def create(self, **fields: Unpack[_fields.SecretCreate]) -> _models.Secret:
        """Create a secret.

        Args:
            **fields: The create fields, such as `name` and `value`.

        Returns:
            The new secret, without its value.

        Example:
            >>> si.secrets.create(name="openai", value="sk-...").version
            1
        """
        return _parse_secret(self._client._send(_create_spec(self._client._config, fields)))

    def update(self, ref: str, description: str | None, *, project: str | None = None) -> _models.Secret:
        """Change the description of a secret.

        Args:
            ref: The secret id or name.
            description: The new description, or None to remove it.
            project: The project id or name; the client's project when omitted.

        Returns:
            The updated secret.

        Example:
            >>> si.secrets.update("openai", "production key").description
            'production key'
        """
        spec = _update_spec(self._client._config, ref, description, project)
        return _parse_secret(self._client._send(spec))

    def replace(self, ref: str, value: str, *, project: str | None = None) -> _models.Secret:
        """Replace the value of a secret.

        Args:
            ref: The secret id or name.
            value: The new value; it is never returned.
            project: The project id or name; the client's project when omitted.

        Returns:
            The updated secret.

        Example:
            >>> si.secrets.replace("openai", "sk-new").version
            2
        """
        spec = _replace_spec(self._client._config, ref, value, project)
        return _parse_secret(self._client._send(spec))

    def delete(self, ref: str, *, project: str | None = None) -> None:
        """Delete a secret.

        Args:
            ref: The secret id or name.
            project: The project id or name; the client's project when omitted.

        Example:
            >>> si.secrets.delete("openai")
        """
        _core.api_checked(self._client._send(_delete_spec(self._client._config, ref, project)))


class AsyncSecrets:
    """The organization secrets of a project, for AsyncSlashinfra.

    Example:
        >>> secret = await si.secrets.create(name="openai", value="sk-...")
        >>> secret.name
        'openai'
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client
        self.presets = AsyncSecretsPresets(client)

    async def list(self, *, project: str | None = None) -> builtins.list[_models.Secret]:
        """Return every secret of a project, without its value.

        Args:
            project: The project id or name; the client's project when omitted.

        Returns:
            The secrets.

        Example:
            >>> [secret.name for secret in await si.secrets.list()]
            ['openai']
        """
        return _parse_secret_list(await self._client._send(_list_spec(self._client._config, project)))

    async def create(self, **fields: Unpack[_fields.SecretCreate]) -> _models.Secret:
        """Create a secret.

        Args:
            **fields: The create fields, such as `name` and `value`.

        Returns:
            The new secret, without its value.

        Example:
            >>> (await si.secrets.create(name="openai", value="sk-...")).version
            1
        """
        return _parse_secret(await self._client._send(_create_spec(self._client._config, fields)))

    async def update(self, ref: str, description: str | None, *, project: str | None = None) -> _models.Secret:
        """Change the description of a secret.

        Args:
            ref: The secret id or name.
            description: The new description, or None to remove it.
            project: The project id or name; the client's project when omitted.

        Returns:
            The updated secret.

        Example:
            >>> (await si.secrets.update("openai", "production key")).description
            'production key'
        """
        spec = _update_spec(self._client._config, ref, description, project)
        return _parse_secret(await self._client._send(spec))

    async def replace(self, ref: str, value: str, *, project: str | None = None) -> _models.Secret:
        """Replace the value of a secret.

        Args:
            ref: The secret id or name.
            value: The new value; it is never returned.
            project: The project id or name; the client's project when omitted.

        Returns:
            The updated secret.

        Example:
            >>> (await si.secrets.replace("openai", "sk-new")).version
            2
        """
        spec = _replace_spec(self._client._config, ref, value, project)
        return _parse_secret(await self._client._send(spec))

    async def delete(self, ref: str, *, project: str | None = None) -> None:
        """Delete a secret.

        Args:
            ref: The secret id or name.
            project: The project id or name; the client's project when omitted.

        Example:
            >>> await si.secrets.delete("openai")
        """
        _core.api_checked(await self._client._send(_delete_spec(self._client._config, ref, project)))


class SecretsPresets:
    """The shared catalog of secret injection presets.

    Example:
        >>> [preset.service for preset in si.secrets.presets.list()]
        ['GitHub']
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def list(self) -> builtins.list[_models.SecretPreset]:
        """Return the secret injection presets, in display order.

        Returns:
            The presets; submitting explicit rules to a create needs no preset.

        Example:
            >>> si.secrets.presets.list()[0].service
            'GitHub'
        """
        return _parse_preset_list(self._client._send(_presets_list_spec(self._client._config)))


class AsyncSecretsPresets:
    """The shared secret injection presets, for AsyncSlashinfra.

    Example:
        >>> [preset.service for preset in await si.secrets.presets.list()]
        ['GitHub']
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def list(self) -> builtins.list[_models.SecretPreset]:
        """Return the secret injection presets, in display order.

        Returns:
            The presets; submitting explicit rules to a create needs no preset.

        Example:
            >>> (await si.secrets.presets.list())[0].service
            'GitHub'
        """
        return _parse_preset_list(await self._client._send(_presets_list_spec(self._client._config)))


def _secrets_path(ref: str | None = None) -> str:
    return "/secrets" if ref is None else f"/secrets/{_core.quote_path(ref)}"


def _list_spec(config: _core.Config, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "GET", _secrets_path(), query=query)


def _create_spec(config: _core.Config, fields: Mapping[str, object]) -> _core.RequestSpec:
    body = _models.SecretCreate.model_validate(_core.with_project(dict(fields), config))
    return _core.api_spec(config, "POST", _secrets_path(), body=body)


def _update_spec(config: _core.Config, ref: str, description: str | None, project: str | None) -> _core.RequestSpec:
    body = _models.SecretUpdate(description=description)
    query = _core.project_query(config, project)
    return _core.api_spec(config, "PATCH", _secrets_path(ref), query=query, body=body)


def _replace_spec(config: _core.Config, ref: str, value: str, project: str | None) -> _core.RequestSpec:
    body = _models.SecretReplace(value=value)
    query = _core.project_query(config, project)
    return _core.api_spec(config, "PUT", _secrets_path(ref), query=query, body=body)


def _delete_spec(config: _core.Config, ref: str, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "DELETE", _secrets_path(ref), query=query)


def _presets_list_spec(config: _core.Config) -> _core.RequestSpec:
    return _core.api_spec(config, "GET", "/secret-injection-presets")


def _parse_secret_list(response: httpx.Response) -> builtins.list[_models.Secret]:
    return _core.api_model_list(response, _models.Secret)


def _parse_secret(response: httpx.Response) -> _models.Secret:
    return _core.api_model(response, _models.Secret)


def _parse_preset_list(response: httpx.Response) -> builtins.list[_models.SecretPreset]:
    return _core.api_model_list(response, _models.SecretPreset)
