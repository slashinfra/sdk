"""The sync and async SlashInfra clients."""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import AsyncGenerator, Generator, Mapping
from contextlib import (
    AbstractAsyncContextManager,
    AbstractContextManager,
    asynccontextmanager,
    contextmanager,
)
from pathlib import Path
from typing import Any

import httpx

from . import _auth, _core, _models
from ._core import Config, RequestSpec
from ._project import AsyncProjectClient, ProjectClient
from ._resources import (
    AgentSessions,
    AsyncAgentSessions,
    AsyncAudit,
    AsyncCommands,
    AsyncConnections,
    AsyncKeys,
    AsyncMcpConnections,
    AsyncProfiles,
    AsyncProjects,
    AsyncSecrets,
    AsyncSelfResource,
    AsyncSessions,
    AsyncSnapshots,
    AsyncSshKeys,
    AsyncSvms,
    AsyncToolsets,
    AsyncUploads,
    AsyncUsageResource,
    Audit,
    Commands,
    Connections,
    Keys,
    McpConnections,
    Profiles,
    Projects,
    Secrets,
    SelfResource,
    Sessions,
    Snapshots,
    SshKeys,
    Svms,
    Toolsets,
    Uploads,
    UsageResource,
)


class Slashinfra:
    """Synchronous client for the SlashInfra API.

    Args:
        api_key: The API key, `si_key_<client id>.<secret>`; the SI_API_KEY environment variable when omitted.
            An old `si_` key raises `AuthenticationError` with code `old_api_key` at the first request; inside an SVM
            with neither, the guest workload identity is used.
        project: The project id or name; SI_PROJECT when omitted.
        base_url: The API URL; SI_BASE_URL or https://api.slashinfra.com.
        http_client: An httpx.Client with a custom transport, for example in tests.
        timeout: The timeout of one API request in seconds.
        max_retries: How many times a retryable request is sent again.

    Example:
        >>> with Slashinfra() as si:
        ...     vm = si.svms.create(name="user-ada")
        ...     print(vm.exec("echo hi").stdout)
        hi
    """

    def __init__(  # noqa: PLR0913 - public API
        self,
        *,
        api_key: str | None = None,
        project: str | None = None,
        base_url: str | None = None,
        http_client: httpx.Client | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        self._config = _resolve_config(api_key, project, base_url, timeout, max_retries)
        self._http = http_client if http_client is not None else httpx.Client()
        self._owns_http = http_client is None
        self._transport = _Transport(self._http, timeout=self._config.timeout, max_retries=self._config.max_retries)
        self._auth = _auth.Auth(
            self._http,
            api_key=self._config.api_key,
            base_url=self._config.base_url,
            timeout=self._config.timeout,
        )
        self.svms = Svms(self)
        self.projects = Projects(self)
        self.profiles = Profiles(self)
        self.snapshots = Snapshots(self)
        self.uploads = Uploads(self)
        self.secrets = Secrets(self)
        self.ssh_keys = SshKeys(self)
        self.usage = UsageResource(self)
        self.agent_sessions = AgentSessions(self)
        self.audit = Audit(self)
        self.commands = Commands(self)
        self.connections = Connections(self)
        self.keys = Keys(self)
        self.mcp_connections = McpConnections(self)
        self.sessions = Sessions(self)
        self.toolsets = Toolsets(self)
        self.self = SelfResource(self)

    def __enter__(self) -> Slashinfra:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the HTTP client when this client created it.

        Example:
            >>> si = Slashinfra()
            >>> si.close()
        """
        if self._owns_http:
            self._http.close()

    def whoami(self) -> _models.Whoami:
        """Return the organization and key of this client's API key.

        Returns:
            The generated Whoami model.

        Raises:
            SlashinfraError: The API rejected the request.

        Example:
            >>> si.whoami().root.org_name
            'Acme Inc.'
        """
        return _parse_whoami(self._send(_whoami_spec(self._config)))

    def project(self, name: str) -> ProjectClient:
        """Return a view of this client fixed to one project.

        Every resource of the view belongs to that project and its methods have
        no `project` option, so a missed argument cannot reach another tenant.
        The view prevents mistakes in the platform's code, not a leaked key:
        the key is still organization-wide until keys can be created by API.

        Args:
            name: The project id or name.

        Returns:
            A view with the project-scoped resources of the client.

        Example:
            >>> acme = si.project("acme")
            >>> acme.svms.get_or_create(name="user-ada").state
            'stopped'
        """
        return ProjectClient(self, name)

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, object] | None = None,
        query: Mapping[str, object] | None = None,
        body: object | None = None,
    ) -> Any:  # noqa: ANN401 - public API
        """Call any API operation and return its parsed JSON.

        Args:
            method: The HTTP method.
            path: The path, with `{name}` placeholders for `params`.
            params: The values of the path placeholders.
            query: The query parameters; a list value repeats the name.
            body: The JSON body.

        Returns:
            The parsed JSON answer, or None for an empty answer.

        Example:
            >>> si.request("GET", "/svms/{ref}/ports", params={"ref": "user-ada"}).__class__
            <class 'list'>
        """
        formatted = _core.format_path(path, params)
        pairs = _core.query_pairs(query) if query is not None else []
        spec = _core.api_spec(self._config, method.upper(), formatted, query=pairs, body=body)
        response = self._send(spec)
        if response.is_error:
            raise _core.api_error(response.status_code, response.content, response.headers)
        if not response.content:
            return None
        return _core.response_json(response)

    def _send(
        self,
        spec: RequestSpec,
        *,
        create_by_name: bool = False,
        timeout: float | None = None,
    ) -> httpx.Response:
        prepared = _auth.authorized_spec(spec, self._auth.api_token, self._auth.invalidate_api)
        return self._transport.send(prepared, create_by_name=create_by_name, timeout=timeout)

    @contextmanager
    def _authorized_stream(self, spec: RequestSpec, *, retry: bool) -> Generator[httpx.Response, None, None]:
        prepared = _auth.authorized_spec(spec, self._auth.api_token, self._auth.invalidate_api)
        with self._transport.stream(prepared, retry=retry) as response:
            yield response

    def _stream(self, spec: RequestSpec, *, retry: bool = True) -> AbstractContextManager[httpx.Response]:
        return self._authorized_stream(spec, retry=retry)


class AsyncSlashinfra:
    """Asynchronous client for the SlashInfra API.

    Args:
        api_key: The API key, `si_key_<client id>.<secret>`; the SI_API_KEY environment variable when omitted.
            An old `si_` key raises `AuthenticationError` with code `old_api_key` at the first request; inside an SVM
            with neither, the guest workload identity is used.
        project: The project id or name; SI_PROJECT when omitted.
        base_url: The API URL; SI_BASE_URL or https://api.slashinfra.com.
        http_client: An httpx.AsyncClient with a custom transport, for example in tests.
        timeout: The timeout of one API request in seconds.
        max_retries: How many times a retryable request is sent again.

    Example:
        >>> async with AsyncSlashinfra() as si:
        ...     vm = await si.svms.create(name="user-ada")
        ...     print((await vm.exec("echo hi")).stdout)
        hi
    """

    def __init__(  # noqa: PLR0913 - public API
        self,
        *,
        api_key: str | None = None,
        project: str | None = None,
        base_url: str | None = None,
        http_client: httpx.AsyncClient | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        self._config = _resolve_config(api_key, project, base_url, timeout, max_retries)
        self._http = http_client if http_client is not None else httpx.AsyncClient()
        self._owns_http = http_client is None
        self._transport = _AsyncTransport(
            self._http,
            timeout=self._config.timeout,
            max_retries=self._config.max_retries,
        )
        self._auth = _auth.AsyncAuth(
            self._http,
            api_key=self._config.api_key,
            base_url=self._config.base_url,
            timeout=self._config.timeout,
        )
        self.svms = AsyncSvms(self)
        self.projects = AsyncProjects(self)
        self.profiles = AsyncProfiles(self)
        self.snapshots = AsyncSnapshots(self)
        self.uploads = AsyncUploads(self)
        self.secrets = AsyncSecrets(self)
        self.ssh_keys = AsyncSshKeys(self)
        self.usage = AsyncUsageResource(self)
        self.agent_sessions = AsyncAgentSessions(self)
        self.audit = AsyncAudit(self)
        self.commands = AsyncCommands(self)
        self.connections = AsyncConnections(self)
        self.keys = AsyncKeys(self)
        self.mcp_connections = AsyncMcpConnections(self)
        self.sessions = AsyncSessions(self)
        self.toolsets = AsyncToolsets(self)
        self.self = AsyncSelfResource(self)

    async def __aenter__(self) -> AsyncSlashinfra:
        return self

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        await self.close()

    async def close(self) -> None:
        """Close the HTTP client when this client created it.

        Example:
            >>> si = AsyncSlashinfra()
            >>> await si.close()
        """
        if self._owns_http:
            await self._http.aclose()

    async def whoami(self) -> _models.Whoami:
        """Return the organization and key of this client's API key.

        Returns:
            The generated Whoami model.

        Raises:
            SlashinfraError: The API rejected the request.

        Example:
            >>> (await si.whoami()).root.org_name
            'Acme Inc.'
        """
        return _parse_whoami(await self._send(_whoami_spec(self._config)))

    def project(self, name: str) -> AsyncProjectClient:
        """Return a view of this client fixed to one project.

        Every resource of the view belongs to that project and its methods have
        no `project` option, so a missed argument cannot reach another tenant.
        The view prevents mistakes in the platform's code, not a leaked key:
        the key is still organization-wide until keys can be created by API.

        Args:
            name: The project id or name.

        Returns:
            A view with the project-scoped resources of the client.

        Example:
            >>> acme = si.project("acme")
            >>> (await acme.svms.get_or_create(name="user-ada")).state
            'stopped'
        """
        return AsyncProjectClient(self, name)

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, object] | None = None,
        query: Mapping[str, object] | None = None,
        body: object | None = None,
    ) -> Any:  # noqa: ANN401 - public API
        """Call any API operation and return its parsed JSON.

        Args:
            method: The HTTP method.
            path: The path, with `{name}` placeholders for `params`.
            params: The values of the path placeholders.
            query: The query parameters; a list value repeats the name.
            body: The JSON body.

        Returns:
            The parsed JSON answer, or None for an empty answer.

        Example:
            >>> ports = await si.request("GET", "/svms/{ref}/ports", params={"ref": "user-ada"})
            >>> isinstance(ports, list)
            True
        """
        formatted = _core.format_path(path, params)
        pairs = _core.query_pairs(query) if query is not None else []
        spec = _core.api_spec(self._config, method.upper(), formatted, query=pairs, body=body)
        response = await self._send(spec)
        if response.is_error:
            raise _core.api_error(response.status_code, response.content, response.headers)
        if not response.content:
            return None
        return _core.response_json(response)

    async def _send(
        self,
        spec: RequestSpec,
        *,
        create_by_name: bool = False,
        timeout: float | None = None,
    ) -> httpx.Response:
        prepared = await _auth.async_authorized_spec(spec, self._auth.api_token, self._auth.invalidate_api)
        return await self._transport.send(prepared, create_by_name=create_by_name, timeout=timeout)

    @asynccontextmanager
    async def _authorized_stream(self, spec: RequestSpec, *, retry: bool) -> AsyncGenerator[httpx.Response, None]:
        prepared = await _auth.async_authorized_spec(spec, self._auth.api_token, self._auth.invalidate_api)
        async with self._transport.stream(prepared, retry=retry) as response:
            yield response

    def _stream(self, spec: RequestSpec, *, retry: bool = True) -> AbstractAsyncContextManager[httpx.Response]:
        return self._authorized_stream(spec, retry=retry)


class _Transport:
    def __init__(self, http: httpx.Client, *, timeout: float, max_retries: int) -> None:
        self._http = http
        self._timeout = timeout
        self._max_retries = max_retries

    def send(
        self,
        spec: RequestSpec,
        *,
        create_by_name: bool = False,
        timeout: float | None = None,
    ) -> httpx.Response:
        attempt = 0
        auth_retried = False
        limit = self._timeout if timeout is None else timeout
        while True:
            try:
                response = self._http.request(
                    spec.method,
                    spec.url,
                    headers=spec.headers,
                    content=spec.content,
                    timeout=limit,
                    follow_redirects=False,
                )
            except httpx.TransportError as error:
                if _core.can_retry(spec.method, create_by_name=create_by_name) and attempt < self._max_retries:
                    time.sleep(_core.retry_delay({}, attempt, _core.jitter()))
                    attempt += 1
                    continue
                raise _core.connection_error(error) from error
            if not auth_retried and spec.refresh_auth is not None and _core.is_invalid_token_response(response):
                auth_retried = True
                response.close()
                spec = spec.refresh_auth()
                continue
            if _core.can_retry_status(
                response.status_code,
                spec.method,
                create_by_name=create_by_name,
            ) and attempt < _core.status_retry_limit(self._max_retries):
                delay = _core.retry_delay(response.headers, attempt, _core.jitter())
                response.close()
                time.sleep(delay)
                attempt += 1
                continue
            if _core.is_redirect_status(response.status_code):
                raise _core.redirect_error(
                    response.status_code,
                    response.headers.get("location"),
                    str(response.request.url),
                )
            return response

    @contextmanager
    def stream(self, spec: RequestSpec, *, retry: bool = True) -> Generator[httpx.Response, None, None]:
        attempt = 0
        auth_retried = False
        while True:
            manager = self._http.stream(
                spec.method,
                spec.url,
                headers=spec.headers,
                content=spec.content,
                timeout=None,
                follow_redirects=False,
            )
            try:
                response = manager.__enter__()
            except httpx.TransportError as error:
                if retry and _core.can_retry(spec.method) and attempt < self._max_retries:
                    time.sleep(_core.retry_delay({}, attempt, _core.jitter()))
                    attempt += 1
                    continue
                raise _core.connection_error(error) from error
            if not auth_retried and spec.refresh_auth is not None and _core.is_invalid_token_response(response):
                auth_retried = True
                response.read()
                manager.__exit__(None, None, None)
                spec = spec.refresh_auth()
                continue
            if _core.can_retry_status(
                response.status_code,
                spec.method,
                retry=retry,
            ) and attempt < _core.status_retry_limit(self._max_retries):
                delay = _core.retry_delay(response.headers, attempt, _core.jitter())
                response.read()
                manager.__exit__(None, None, None)
                time.sleep(delay)
                attempt += 1
                continue
            try:
                if _core.is_redirect_status(response.status_code):
                    response.read()
                    raise _core.redirect_error(
                        response.status_code,
                        response.headers.get("location"),
                        str(response.request.url),
                    )
                if response.is_error:
                    response.read()
                    raise _core.svm_error(response.status_code, response.headers, response.content)
                yield response
            finally:
                manager.__exit__(None, None, None)
            return


class _AsyncTransport:
    def __init__(self, http: httpx.AsyncClient, *, timeout: float, max_retries: int) -> None:
        self._http = http
        self._timeout = timeout
        self._max_retries = max_retries

    async def send(
        self,
        spec: RequestSpec,
        *,
        create_by_name: bool = False,
        timeout: float | None = None,
    ) -> httpx.Response:
        attempt = 0
        auth_retried = False
        limit = self._timeout if timeout is None else timeout
        while True:
            try:
                response = await self._http.request(
                    spec.method,
                    spec.url,
                    headers=spec.headers,
                    content=spec.content,
                    timeout=limit,
                    follow_redirects=False,
                )
            except httpx.TransportError as error:
                if _core.can_retry(spec.method, create_by_name=create_by_name) and attempt < self._max_retries:
                    await asyncio.sleep(_core.retry_delay({}, attempt, _core.jitter()))
                    attempt += 1
                    continue
                raise _core.connection_error(error) from error
            if not auth_retried and spec.refresh_auth is not None and _core.is_invalid_token_response(response):
                auth_retried = True
                await response.aclose()
                spec = await spec.refresh_auth()
                continue
            if _core.can_retry_status(
                response.status_code,
                spec.method,
                create_by_name=create_by_name,
            ) and attempt < _core.status_retry_limit(self._max_retries):
                delay = _core.retry_delay(response.headers, attempt, _core.jitter())
                await response.aclose()
                await asyncio.sleep(delay)
                attempt += 1
                continue
            if _core.is_redirect_status(response.status_code):
                raise _core.redirect_error(
                    response.status_code,
                    response.headers.get("location"),
                    str(response.request.url),
                )
            return response

    @asynccontextmanager
    async def stream(self, spec: RequestSpec, *, retry: bool = True) -> AsyncGenerator[httpx.Response, None]:
        attempt = 0
        auth_retried = False
        while True:
            manager = self._http.stream(
                spec.method,
                spec.url,
                headers=spec.headers,
                content=spec.content,
                timeout=None,
                follow_redirects=False,
            )
            try:
                response = await manager.__aenter__()
            except httpx.TransportError as error:
                if retry and _core.can_retry(spec.method) and attempt < self._max_retries:
                    await asyncio.sleep(_core.retry_delay({}, attempt, _core.jitter()))
                    attempt += 1
                    continue
                raise _core.connection_error(error) from error
            if not auth_retried and spec.refresh_auth is not None and _core.is_invalid_token_response(response):
                auth_retried = True
                await response.aread()
                await manager.__aexit__(None, None, None)
                spec = await spec.refresh_auth()
                continue
            if _core.can_retry_status(
                response.status_code,
                spec.method,
                retry=retry,
            ) and attempt < _core.status_retry_limit(self._max_retries):
                delay = _core.retry_delay(response.headers, attempt, _core.jitter())
                await response.aread()
                await manager.__aexit__(None, None, None)
                await asyncio.sleep(delay)
                attempt += 1
                continue
            try:
                if _core.is_redirect_status(response.status_code):
                    await response.aread()
                    raise _core.redirect_error(
                        response.status_code,
                        response.headers.get("location"),
                        str(response.request.url),
                    )
                if response.is_error:
                    await response.aread()
                    raise _core.svm_error(response.status_code, response.headers, response.content)
                yield response
            finally:
                await manager.__aexit__(None, None, None)
            return


def _resolve_config(
    api_key: str | None,
    project: str | None,
    base_url: str | None,
    timeout: float | None,
    max_retries: int | None,
) -> Config:
    key = api_key if api_key is not None else os.environ.get("SI_API_KEY")
    chosen_project = project if project is not None else os.environ.get("SI_PROJECT")
    chosen_url = (
        base_url
        if base_url is not None
        else os.environ.get("SI_BASE_URL") or os.environ.get("SI_API_URL") or _config_api_url()
    )
    seconds = 60.0 if timeout is None else float(timeout)
    retries = 2 if max_retries is None else int(max_retries)
    if seconds <= 0:
        raise ValueError("timeout must be greater than zero")  # noqa: TRY003 - public error copy
    if retries < 0:
        raise ValueError("max_retries must not be negative")  # noqa: TRY003 - public error copy
    return Config(key or None, chosen_project, (chosen_url or _core.DEFAULT_BASE_URL).rstrip("/"), seconds, retries)


def _config_api_url() -> str | None:
    directory = os.environ.get("SI_CONFIG_DIR")
    if directory:
        path = Path(directory) / "config.json"
    else:
        home = os.environ.get("HOME")
        if not home:
            return None
        path = Path(home) / ".config" / "si" / "config.json"
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if isinstance(data, dict):
        api_url = data.get("api_url")
        if isinstance(api_url, str) and api_url:
            return api_url
    return None


def _whoami_spec(config: Config) -> RequestSpec:
    return _core.api_spec(config, "GET", "/whoami")


def _parse_whoami(response: httpx.Response) -> _models.Whoami:
    return _core.api_model(response, _models.Whoami)
