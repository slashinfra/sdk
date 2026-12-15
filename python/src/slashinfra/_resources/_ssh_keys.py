"""The organization SSH keys."""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class SshKeys:
    """The organization SSH keys.

    Example:
        >>> key = si.ssh_keys.create("ssh-ed25519 AAAA... ada@laptop")
        >>> key.type
        'ssh-ed25519'
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def list(self) -> builtins.list[_models.SshKey]:
        """Return every SSH key of the organization.

        Returns:
            The keys.

        Example:
            >>> [key.name for key in si.ssh_keys.list()]
            ['laptop']
        """
        return _parse_ssh_key_list(self._client._send(_list_spec(self._client._config)))

    def create(self, public_key: str, *, name: str | None = None) -> _models.SshKey:
        """Add a public SSH key.

        Args:
            public_key: One public key line, as `~/.ssh/id_ed25519.pub` holds it.
            name: The name in the list; the key comment when omitted.

        Returns:
            The new key.

        Example:
            >>> si.ssh_keys.create("ssh-ed25519 AAAA... ada@laptop", name="laptop").fingerprint
            'SHA256:...'
        """
        return _parse_ssh_key(self._client._send(_create_spec(self._client._config, public_key, name)))

    def delete(self, id: str) -> None:
        """Delete an SSH key.

        Args:
            id: The key id.

        Example:
            >>> si.ssh_keys.delete("k5x2m8q1z0")
        """
        _core.api_checked(self._client._send(_delete_spec(self._client._config, id)))


class AsyncSshKeys:
    """The organization SSH keys, for AsyncSlashinfra.

    Example:
        >>> key = await si.ssh_keys.create("ssh-ed25519 AAAA... ada@laptop")
        >>> key.type
        'ssh-ed25519'
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def list(self) -> builtins.list[_models.SshKey]:
        """Return every SSH key of the organization.

        Returns:
            The keys.

        Example:
            >>> [key.name for key in await si.ssh_keys.list()]
            ['laptop']
        """
        return _parse_ssh_key_list(await self._client._send(_list_spec(self._client._config)))

    async def create(self, public_key: str, *, name: str | None = None) -> _models.SshKey:
        """Add a public SSH key.

        Args:
            public_key: One public key line, as `~/.ssh/id_ed25519.pub` holds it.
            name: The name in the list; the key comment when omitted.

        Returns:
            The new key.

        Example:
            >>> key = await si.ssh_keys.create("ssh-ed25519 AAAA... ada@laptop", name="laptop")
            >>> key.type
            'ssh-ed25519'
        """
        return _parse_ssh_key(await self._client._send(_create_spec(self._client._config, public_key, name)))

    async def delete(self, id: str) -> None:
        """Delete an SSH key.

        Args:
            id: The key id.

        Example:
            >>> await si.ssh_keys.delete("k5x2m8q1z0")
        """
        _core.api_checked(await self._client._send(_delete_spec(self._client._config, id)))


def _list_spec(config: _core.Config) -> _core.RequestSpec:
    return _core.api_spec(config, "GET", "/ssh-keys")


def _create_spec(config: _core.Config, public_key: str, name: str | None) -> _core.RequestSpec:
    body = _models.SshKeyCreate(public_key=public_key, name=name)
    return _core.api_spec(config, "POST", "/ssh-keys", body=body)


def _delete_spec(config: _core.Config, id: str) -> _core.RequestSpec:
    return _core.api_spec(config, "DELETE", f"/ssh-keys/{_core.quote_path(id)}")


def _parse_ssh_key_list(response: httpx.Response) -> builtins.list[_models.SshKey]:
    return _core.api_model_list(response, _models.SshKey)


def _parse_ssh_key(response: httpx.Response) -> _models.SshKey:
    return _core.api_model(response, _models.SshKey)
