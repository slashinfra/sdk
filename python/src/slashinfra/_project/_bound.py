"""The bound parts of a project-fixed client view."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager, AbstractContextManager
from dataclasses import replace
from typing import TYPE_CHECKING

import httpx

from slashinfra import _core

if TYPE_CHECKING:
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class _Bound:
    """The parts of a client that resources use, with one fixed project."""

    def __init__(self, client: Slashinfra, project: str) -> None:
        self._client = client
        self._config = replace(client._config, project=project, fixed_project=True)

    def _send(
        self,
        spec: _core.RequestSpec,
        *,
        create_by_name: bool = False,
        timeout: float | None = None,
    ) -> httpx.Response:
        return self._client._send(spec, create_by_name=create_by_name, timeout=timeout)

    def _stream(self, spec: _core.RequestSpec, *, retry: bool = True) -> AbstractContextManager[httpx.Response]:
        return self._client._stream(spec, retry=retry)


class _AsyncBound:
    """The parts of an async client that resources use, with one fixed project."""

    def __init__(self, client: AsyncSlashinfra, project: str) -> None:
        self._client = client
        self._config = replace(client._config, project=project, fixed_project=True)

    async def _send(
        self,
        spec: _core.RequestSpec,
        *,
        create_by_name: bool = False,
        timeout: float | None = None,
    ) -> httpx.Response:
        return await self._client._send(spec, create_by_name=create_by_name, timeout=timeout)

    def _stream(self, spec: _core.RequestSpec, *, retry: bool = True) -> AbstractAsyncContextManager[httpx.Response]:
        return self._client._stream(spec, retry=retry)
