"""The preview ports of one SVM."""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING, cast
from urllib.parse import quote

import httpx

from slashinfra import _core, _models
from slashinfra._errors import SlashinfraError

from ._types import PortAccess, PortShare, Preview

if TYPE_CHECKING:
    from ._handle import AsyncSvm, Svm


class SvmPorts:
    """The preview ports of one SVM.

    Example:
        >>> preview = vm.ports.open(3000, access="public")
        >>> preview.url.startswith("https://3000-")
        True
    """

    def __init__(self, svm: Svm) -> None:
        self._svm = svm

    def open(self, port: int, *, access: PortAccess = "authenticated") -> Preview:
        """Open a port and return its preview URL.

        Args:
            port: The TCP port in the SVM.
            access: `authenticated` or `public`.

        Returns:
            The open port.

        Example:
            >>> vm.ports.open(3000, access="public").url
            'https://3000-6f1c0f0e8a.slashinfra.dev/'
        """
        spec = _open_spec(self._svm._client._config, self._svm.id, port, access)
        return _parse_preview(self._svm._client._send(spec))

    def close(self, port: int) -> None:
        """Close a port.

        Args:
            port: The TCP port in the SVM.

        Example:
            >>> vm.ports.close(3000)
        """
        spec = _close_spec(self._svm._client._config, self._svm.id, port)
        _core.api_checked(self._svm._client._send(spec))

    def list(self) -> builtins.list[Preview]:
        """Return every open port.

        Returns:
            The open ports.

        Example:
            >>> [preview.port for preview in vm.ports.list()]
            [3000]
        """
        spec = _list_spec(self._svm._client._config, self._svm.id)
        return _parse_port_list(self._svm._client._send(spec))

    def presign(self, port: int, *, ttl: float | None = None) -> _models.PortLink:
        """Create a presigned URL for an open port.

        Args:
            port: The TCP port in the SVM.
            ttl: The life of the link in seconds; rounded up to whole seconds.

        Returns:
            The URL and its expiry.

        Example:
            >>> vm.ports.presign(3000, ttl=3600).url.startswith("https://3000-")
            True
        """
        spec = _presign_spec(self._svm._client._config, self._svm.id, port, ttl)
        return _parse_port_link(self._svm._client._send(spec))

    def share(self, port: int, *, access: PortAccess = "authenticated", ttl: float | None = None) -> PortShare:
        """Open a port and mint its presigned link in one call.

        Args:
            port: The TCP port in the SVM.
            access: `authenticated` or `public`; a public port answers its plain address.
            ttl: The life of the link in seconds; rounded up to whole seconds.

        Returns:
            The shared address and its expiry (None for a public port).

        Example:
            >>> vm.ports.share(3000, ttl=3600).url.startswith("https://3000-")
            True
        """
        preview = self.open(port, access=access)
        if access == "public":
            return PortShare(preview.url, None)
        link = self.presign(port, ttl=ttl)
        return PortShare(link.url, link.expires_at)

    def rotate(self, port: int) -> Preview:
        """Rotate the presigned link of an open port, ending every old link.

        Args:
            port: The TCP port in the SVM.

        Returns:
            The open port with its fresh link.

        Example:
            >>> vm.ports.rotate(3000).url.startswith("https://3000-")
            True
        """
        spec = _rotate_spec(self._svm._client._config, self._svm.id, port)
        return _parse_preview(self._svm._client._send(spec))


class AsyncSvmPorts:
    """The preview ports of one SVM, for AsyncSvm.

    Example:
        >>> preview = await vm.ports.open(3000, access="public")
        >>> preview.url.startswith("https://3000-")
        True
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm

    async def open(self, port: int, *, access: PortAccess = "authenticated") -> Preview:
        """Open a port and return its preview URL.

        Args:
            port: The TCP port in the SVM.
            access: `authenticated` or `public`.

        Returns:
            The open port.

        Example:
            >>> preview = await vm.ports.open(3000, access="public")
            >>> preview.port
            3000
        """
        spec = _open_spec(self._svm._client._config, self._svm.id, port, access)
        return _parse_preview(await self._svm._client._send(spec))

    async def close(self, port: int) -> None:
        """Close a port.

        Args:
            port: The TCP port in the SVM.

        Example:
            >>> await vm.ports.close(3000)
        """
        spec = _close_spec(self._svm._client._config, self._svm.id, port)
        _core.api_checked(await self._svm._client._send(spec))

    async def list(self) -> builtins.list[Preview]:
        """Return every open port.

        Returns:
            The open ports.

        Example:
            >>> [preview.port for preview in await vm.ports.list()]
            [3000]
        """
        spec = _list_spec(self._svm._client._config, self._svm.id)
        return _parse_port_list(await self._svm._client._send(spec))

    async def presign(self, port: int, *, ttl: float | None = None) -> _models.PortLink:
        """Create a presigned URL for an open port.

        Args:
            port: The TCP port in the SVM.
            ttl: The life of the link in seconds; rounded up to whole seconds.

        Returns:
            The URL and its expiry.

        Example:
            >>> link = await vm.ports.presign(3000, ttl=3600)
            >>> link.url.startswith("https://3000-")
            True
        """
        spec = _presign_spec(self._svm._client._config, self._svm.id, port, ttl)
        return _parse_port_link(await self._svm._client._send(spec))

    async def share(self, port: int, *, access: PortAccess = "authenticated", ttl: float | None = None) -> PortShare:
        """Open a port and mint its presigned link in one call.

        Args:
            port: The TCP port in the SVM.
            access: `authenticated` or `public`; a public port answers its plain address.
            ttl: The life of the link in seconds; rounded up to whole seconds.

        Returns:
            The shared address and its expiry (None for a public port).

        Example:
            >>> (await vm.ports.share(3000, ttl=3600)).url.startswith("https://3000-")
            True
        """
        preview = await self.open(port, access=access)
        if access == "public":
            return PortShare(preview.url, None)
        link = await self.presign(port, ttl=ttl)
        return PortShare(link.url, link.expires_at)

    async def rotate(self, port: int) -> Preview:
        """Rotate the presigned link of an open port, ending every old link.

        Args:
            port: The TCP port in the SVM.

        Returns:
            The open port with its fresh link.

        Example:
            >>> (await vm.ports.rotate(3000)).url.startswith("https://3000-")
            True
        """
        spec = _rotate_spec(self._svm._client._config, self._svm.id, port)
        return _parse_preview(await self._svm._client._send(spec))


def _preview(port: _models.Port) -> Preview:
    return Preview(port.port, cast(PortAccess, str(port.access)), port.url)


def _port_path(svm_id: str, port: int | None = None) -> str:
    path = f"/svms/{quote(svm_id, safe='')}/ports"
    return path if port is None else f"{path}/{port}"


def _open_spec(config: _core.Config, svm_id: str, port: int, access: PortAccess) -> _core.RequestSpec:
    if access not in {"authenticated", "public"}:
        raise ValueError("access must be authenticated or public")  # noqa: TRY003 - public error copy
    query = _core.project_query(config, None)
    body = _models.PortOpen(access=access)
    return _core.api_spec(config, "PUT", _port_path(svm_id, port), query=query, body=body)


def _close_spec(config: _core.Config, svm_id: str, port: int) -> _core.RequestSpec:
    query = _core.project_query(config, None)
    return _core.api_spec(config, "DELETE", _port_path(svm_id, port), query=query)


def _list_spec(config: _core.Config, svm_id: str) -> _core.RequestSpec:
    query = _core.project_query(config, None)
    return _core.api_spec(config, "GET", _port_path(svm_id), query=query)


def _presign_spec(config: _core.Config, svm_id: str, port: int, ttl: float | None) -> _core.RequestSpec:
    body = _models.PortPresign() if ttl is None else _models.PortPresign(ttl_s=_core.whole_seconds(ttl))
    query = _core.project_query(config, None)
    return _core.api_spec(config, "POST", f"{_port_path(svm_id, port)}/url", query=query, body=body)


def _rotate_spec(config: _core.Config, svm_id: str, port: int) -> _core.RequestSpec:
    query = _core.project_query(config, None)
    return _core.api_spec(config, "POST", f"{_port_path(svm_id, port)}/rotate", query=query)


def _parse_preview(response: httpx.Response) -> Preview:
    return _preview(_core.api_model(response, _models.Port))


def _parse_port_list(response: httpx.Response) -> builtins.list[Preview]:
    body = _core.response_json(response)
    if not isinstance(body, list):
        raise SlashinfraError(0, "invalid_response", "The port list was not a list.")
    return [_preview(_core.validate_model(_models.Port, item)) for item in body]


def _parse_port_link(response: httpx.Response) -> _models.PortLink:
    return _core.api_model(response, _models.PortLink)
