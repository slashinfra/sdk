"""The connections of the organization, such as GitHub."""

from __future__ import annotations

import builtins
from collections.abc import Mapping
from typing import TYPE_CHECKING, Unpack

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra import _fields
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class Connections:
    """The connections of the organization, such as GitHub.

    Example:
        >>> connection = si.connections.create(provider="github")
        >>> connection.authorize_url.startswith("https://")
        True
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def list(self) -> builtins.list[_models.Connection]:
        """Return every connection of the organization, newest first.

        Returns:
            The connections, without any token.

        Example:
            >>> [connection.provider for connection in si.connections.list()]
            ['github']
        """
        return _parse_connection_list(self._client._send(_list_spec(self._client._config)))

    def create(
        self,
        **fields: Unpack[_fields.ConnectionCreate],  # ty: ignore[invalid-type-form]
    ) -> _models.ConnectionAuthorization | _models.Connection:
        """Start connecting an account of a provider, or add a registry connection.

        Args:
            **fields: The create fields, such as `provider`, or a registry's `host` and credentials.

        Returns:
            The connection id and authorization URL for an OAuth provider, or the created registry connection.

        Example:
            >>> si.connections.create(provider="github").authorize_url
            'https://github.com/login/oauth/authorize?...'
        """
        return _parse_connection_create(self._client._send(_create_spec(self._client._config, fields)), fields)

    def get(self, id: str) -> _models.ConnectionDetail:
        """Return one connection with the rules that attach it to an SVM.

        Args:
            id: The connection id.

        Returns:
            The connection detail.

        Example:
            >>> si.connections.get("conn_6f1c0f0e8a").provider
            'github'
        """
        return _parse_connection_detail(self._client._send(_get_spec(self._client._config, id)))

    def delete(self, id: str) -> None:
        """Delete one connection.

        Args:
            id: The connection id.

        Example:
            >>> si.connections.delete("conn_6f1c0f0e8a")
        """
        _core.api_checked(self._client._send(_delete_spec(self._client._config, id)))


class AsyncConnections:
    """The connections of the organization, for AsyncSlashinfra.

    Example:
        >>> connection = await si.connections.create(provider="github")
        >>> connection.authorize_url.startswith("https://")
        True
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def list(self) -> builtins.list[_models.Connection]:
        """Return every connection of the organization, newest first.

        Returns:
            The connections, without any token.

        Example:
            >>> [connection.provider for connection in await si.connections.list()]
            ['github']
        """
        return _parse_connection_list(await self._client._send(_list_spec(self._client._config)))

    async def create(
        self,
        **fields: Unpack[_fields.ConnectionCreate],  # ty: ignore[invalid-type-form]
    ) -> _models.ConnectionAuthorization | _models.Connection:
        """Start connecting an account of a provider, or add a registry connection.

        Args:
            **fields: The create fields, such as `provider`, or a registry's `host` and credentials.

        Returns:
            The connection id and authorization URL for an OAuth provider, or the created registry connection.

        Example:
            >>> (await si.connections.create(provider="github")).authorize_url
            'https://github.com/login/oauth/authorize?...'
        """
        return _parse_connection_create(await self._client._send(_create_spec(self._client._config, fields)), fields)

    async def get(self, id: str) -> _models.ConnectionDetail:
        """Return one connection with the rules that attach it to an SVM.

        Args:
            id: The connection id.

        Returns:
            The connection detail.

        Example:
            >>> (await si.connections.get("conn_6f1c0f0e8a")).provider
            'github'
        """
        return _parse_connection_detail(await self._client._send(_get_spec(self._client._config, id)))

    async def delete(self, id: str) -> None:
        """Delete one connection.

        Args:
            id: The connection id.

        Example:
            >>> await si.connections.delete("conn_6f1c0f0e8a")
        """
        _core.api_checked(await self._client._send(_delete_spec(self._client._config, id)))


def _list_spec(config: _core.Config) -> _core.RequestSpec:
    return _core.api_spec(config, "GET", "/connections")


def _create_spec(config: _core.Config, fields: Mapping[str, object]) -> _core.RequestSpec:
    body = _models.ConnectionCreate.model_validate(dict(fields))
    return _core.api_spec(config, "POST", "/connections", body=body)


def _get_spec(config: _core.Config, id: str) -> _core.RequestSpec:
    return _core.api_spec(config, "GET", f"/connections/{_core.quote_path(id)}")


def _delete_spec(config: _core.Config, id: str) -> _core.RequestSpec:
    return _core.api_spec(config, "DELETE", f"/connections/{_core.quote_path(id)}")


def _parse_connection_list(response: httpx.Response) -> builtins.list[_models.Connection]:
    return _core.api_model_list(response, _models.Connection)


def _parse_connection_create(
    response: httpx.Response, fields: Mapping[str, object]
) -> _models.ConnectionAuthorization | _models.Connection:
    if fields.get("provider") == "registry":
        return _core.api_model(response, _models.Connection)
    return _core.api_model(response, _models.ConnectionAuthorization)


def _parse_connection_detail(response: httpx.Response) -> _models.ConnectionDetail:
    return _core.api_model(response, _models.ConnectionDetail)
