"""SVM handles that a grant authorizes, for asyncio."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager

import httpx

from slashinfra import _core
from slashinfra._async._client import _AsyncTransport
from slashinfra._async._svm._base import _AsyncSvmBase
from slashinfra._core import RequestSpec
from slashinfra._grant_types import _parse_grant


class AsyncSvm(_AsyncSvmBase):
    r"""An SVM handle that one grant authorizes, without an API key, for asyncio.

    Build it from the `url` of a Grant. Every request carries the grant in the
    `X-Si-Authorization` header, and the URL stays clean of `si_access`.

    Example:
        >>> vm = AsyncSvm.from_grant("https://6f1c0f0e8a.slashinfra.dev/?si_access=eyJ...")
        >>> vm.url
        'https://6f1c0f0e8a.slashinfra.dev'
        >>> (await vm.exec("echo hi")).stdout
        'hi\\n'
    """

    def __init__(self, transport: _AsyncGrantTransport) -> None:
        """Bind the handle to an injected asynchronous grant transport.

        Args:
            transport: The transport that signs each request with the grant token.
        """
        self._transport = transport
        super().__init__(transport.origin)

    @classmethod
    def from_grant(
        cls,
        url: str,
        http_client: httpx.AsyncClient | None = None,
        *,
        refresh: Callable[[], str] | None = None,
    ) -> AsyncSvm:
        r"""Build an SVM handle from the `url` of a Grant.

        A grant lives at most 15 minutes.

        Args:
            url: The grant URL, `https://<id>.<domain>/?si_access=<jwt>`.
            http_client: An httpx.AsyncClient with a custom transport, for example in tests;
                an injected client is not closed by the handle.
            refresh: A callback that returns a fresh grant URL when the handle needs one.

        Returns:
            A handle that sends the grant token in `X-Si-Authorization`, never in the URL.

        Raises:
            ValueError: The URL is not a grant URL, has no `si_access` token, or holds an `si_` API key.

        Example:
            >>> async with AsyncSvm.from_grant(grant.url) as vm:
            ...     print((await vm.exec("echo hi")).stdout)
        """
        origin, token = _parse_grant(url)
        http = http_client if http_client is not None else httpx.AsyncClient()
        return cls(_AsyncGrantTransport(origin, token, http, owns_http=http_client is None, refresh=refresh))

    async def __aenter__(self) -> AsyncSvm:
        """Return this handle for an `async with` block.

        Returns:
            This handle.

        Example:
            >>> async with AsyncSvm.from_grant(grant.url) as vm:
            ...     await vm.exec("echo hi")
        """
        return self

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        """Close the HTTP client when this handle created it.

        Example:
            >>> async with AsyncSvm.from_grant(grant.url):
            ...     pass
        """
        await self.close()

    async def close(self) -> None:
        """Close the HTTP client when this handle created it.

        Example:
            >>> vm = AsyncSvm.from_grant(grant.url)
            >>> await vm.close()
        """
        if self._transport.owns_http:
            await self._transport.http.aclose()

    def _spec(  # noqa: PLR0913 - one argument per request field
        self,
        method: str,
        path: str,
        *,
        query: Sequence[tuple[str, str]] = (),
        content: bytes | None = None,
        accept: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> RequestSpec:
        return self._transport.spec(
            method,
            path,
            query=query,
            content=content,
            accept=accept,
            headers=headers,
        )

    async def _send(self, spec: RequestSpec, *, timeout: float | None = None) -> httpx.Response:
        return await self._transport.send(spec, timeout=timeout)

    def _stream(self, spec: RequestSpec, *, retry: bool = True) -> AbstractAsyncContextManager[httpx.Response]:
        return self._transport.stream(spec, retry=retry)


class _AsyncGrantTransport:
    def __init__(
        self,
        origin: str,
        token: str,
        http: httpx.AsyncClient,
        *,
        owns_http: bool,
        refresh: Callable[[], str] | None = None,
    ) -> None:
        self.origin = origin
        self.http = http
        self.owns_http = owns_http
        self.refresh = refresh
        self._token = token
        self._transport = _AsyncTransport(http, timeout=60.0, max_retries=2)

    def spec(  # noqa: PLR0913 - one argument per request field
        self,
        method: str,
        path: str,
        *,
        query: Sequence[tuple[str, str]] = (),
        content: bytes | None = None,
        accept: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> RequestSpec:
        return _core.grant_spec(
            self._token,
            self.origin,
            method,
            path,
            query=query,
            content=content,
            accept=accept,
            headers=headers,
        )

    async def send(self, spec: RequestSpec, *, timeout: float | None = None) -> httpx.Response:
        return await self._transport.send(spec, timeout=timeout)

    def stream(self, spec: RequestSpec, *, retry: bool = True) -> AbstractAsyncContextManager[httpx.Response]:
        return self._transport.stream(spec, retry=retry)
