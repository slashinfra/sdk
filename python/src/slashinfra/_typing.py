"""The callable types of the sync and async implementations."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, TypeAlias

if TYPE_CHECKING:
    import httpx

    from ._core import RequestSpec

TokenFor: TypeAlias = Callable[[], str]
AsyncTokenFor: TypeAlias = Callable[[], Awaitable[str]]
Send: TypeAlias = Callable[["RequestSpec"], "httpx.Response"]
AsyncSend: TypeAlias = Callable[["RequestSpec"], Awaitable["httpx.Response"]]
