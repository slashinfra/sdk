"""OAuth credentials, discovery, token exchange and revocation of the SlashInfra SDK."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import subprocess
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx

from ._core import RequestSpec
from ._errors import AuthenticationError, SlashinfraError, make_error, network_error
from ._guest import SVM_IDENTITY_PATH

TOKEN_EXCHANGE_GRANT_TYPE = "urn:ietf:params:oauth:grant-type:token-exchange"  # noqa: S105 - a grant type name
JWT_BEARER_GRANT_TYPE = "urn:ietf:params:oauth:grant-type:jwt-bearer"
ACCESS_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:access_token"  # noqa: S105 - a token type name
EXPIRY_MARGIN_S = 60.0
_JWT_SEGMENTS = 3
_PORT_MAX_WIDTH = 5


@dataclass(frozen=True)
class Token:
    access_token: str
    expires_at: float
    expires_at_ms: int


@dataclass(frozen=True)
class _Discovery:
    issuer: str
    token_endpoint: str
    revocation_endpoint: str | None


@dataclass(frozen=True)
class _Credential:
    kind: str
    client_id: str = ""
    secret: str = ""
    identity_path: str = ""


def with_bearer(spec: RequestSpec, token: str) -> RequestSpec:
    headers = dict(spec.headers)
    headers["Authorization"] = f"Bearer {token}"
    return RequestSpec(spec.method, spec.url, headers, spec.content, refresh_auth=spec.refresh_auth)


def _missing_key_error() -> SlashinfraError:
    return SlashinfraError(0, "api_key_missing", "No API key was found.")


def _old_key_error() -> AuthenticationError:
    return AuthenticationError(
        0,
        "old_api_key",
        "SI_API_KEY holds an old key; create a new key in the console.",
    )


def _grant_needs_key_error() -> AuthenticationError:
    return AuthenticationError(
        0,
        "grant_needs_api_key",
        "A grant needs an API key: an SVM's own identity cannot narrow a token. Set SI_API_KEY.",
    )


def _invalid_response(summary: str) -> SlashinfraError:
    return SlashinfraError(0, "invalid_response", summary)


def _parse_key(key: str) -> _Credential:
    if "." not in key:
        raise _old_key_error()
    raw = key[3:] if key.startswith("si_") else key
    client_id, dot, secret = raw.partition(".")
    if not dot or not client_id or not secret:
        raise _old_key_error()
    return _Credential("key", client_id=client_id, secret=secret)


def _resolve_source(api_key: str | None) -> _Credential:
    if api_key:
        return _parse_key(api_key)
    override = os.environ.get("SI_TEST_SVM_IDENTITY_PATH")
    path = override if override else SVM_IDENTITY_PATH
    if Path(path).exists():
        return _Credential("workload", identity_path=path)
    raise _missing_key_error()


def _now() -> float:
    wall = getattr(time, "time", None)
    return wall() if callable(wall) else time.monotonic()


def _basic(source: _Credential) -> str:
    encoded = base64.b64encode(f"{source.client_id}:{source.secret}".encode()).decode("ascii")
    return f"Basic {encoded}"


def _oauth_error(response: httpx.Response) -> SlashinfraError:
    data: dict[str, Any] | None = None
    try:
        parsed = json.loads(response.content)
        if isinstance(parsed, dict):
            data = parsed
    except (json.JSONDecodeError, UnicodeDecodeError):
        data = None
    error = data.get("error") if data is not None else None
    description = data.get("error_description") if data is not None else None
    code = error if isinstance(error, str) and error else "http_error"
    if isinstance(description, str) and description:
        summary = description
    elif isinstance(error, str) and error:
        summary = error
    else:
        summary = response.text.strip() or f"HTTP {response.status_code}"
    return make_error(response.status_code, code, summary[:200])


def _jwt_expiry_ms(token: str) -> int | None:
    parts = token.split(".")
    if len(parts) != _JWT_SEGMENTS:
        return None
    payload = parts[1]
    padded = payload + "=" * (-len(payload) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(padded))
    except (ValueError, json.JSONDecodeError):
        return None
    exp = data.get("exp") if isinstance(data, dict) else None
    if isinstance(exp, (int, float)) and not isinstance(exp, bool):
        return round(exp * 1000)
    return None


def _parse_token(response: httpx.Response) -> Token:
    try:
        body = response.json()
    except (json.JSONDecodeError, ValueError) as error:
        raise _invalid_response("The authorization server returned a token that is not JSON.") from error  # noqa: TRY003 - public error copy
    if not isinstance(body, dict):
        raise _invalid_response("The authorization server returned a token that is not JSON.")  # noqa: TRY003 - public error copy
    access_token = body.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise _invalid_response("The authorization server returned no access token.")  # noqa: TRY003 - public error copy
    now = _now()
    expires_in = body.get("expires_in")
    if isinstance(expires_in, (int, float)) and not isinstance(expires_in, bool) and expires_in > 0:
        expires_at = now + float(expires_in)
        expires_at_ms = round(now * 1000) + round(float(expires_in) * 1000)
        return Token(access_token, expires_at, expires_at_ms)
    expiry_ms = _jwt_expiry_ms(access_token)
    if expiry_ms is not None:
        return Token(access_token, expiry_ms / 1000.0, expiry_ms)
    raise _invalid_response("The authorization server returned no token expiry.")  # noqa: TRY003 - public error copy


def _parse_discovery(resource_document: object, metadata: object) -> _Discovery:
    servers = resource_document.get("authorization_servers") if isinstance(resource_document, dict) else None
    issuer = (
        servers[0].rstrip("/")
        if isinstance(servers, list) and servers and isinstance(servers[0], str) and servers[0]
        else None
    )
    if issuer is None:
        raise _invalid_response("The protected-resource metadata names no authorization server.")  # noqa: TRY003 - public error copy
    metadata_issuer = metadata.get("issuer") if isinstance(metadata, dict) else None
    if isinstance(metadata_issuer, str) and metadata_issuer:
        issuer = metadata_issuer.rstrip("/")
    token_endpoint = metadata.get("token_endpoint") if isinstance(metadata, dict) else None
    if not isinstance(token_endpoint, str) or not token_endpoint:
        raise _invalid_response("The authorization server metadata names no token endpoint.")  # noqa: TRY003 - public error copy
    revocation = metadata.get("revocation_endpoint") if isinstance(metadata, dict) else None
    return _Discovery(
        issuer=issuer,
        token_endpoint=token_endpoint,
        revocation_endpoint=revocation if isinstance(revocation, str) and revocation else None,
    )


def _run_identity_program(path: str, audience: str) -> str:
    try:
        completed = subprocess.run(  # noqa: S603 - the program is the SDK's guest identity program
            [path, "--audience", audience],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as error:
        raise SlashinfraError(
            0,
            "identity_unavailable",
            f"The SVM identity program {path} failed: {error}.",
        ) from error
    token = completed.stdout.strip()
    if completed.returncode != 0 or not token:
        detail = completed.stderr.strip()
        raise SlashinfraError(
            0,
            "identity_unavailable",
            f"The SVM identity program {path} failed{': ' + detail if detail else ''}.",
        )
    return token


def _api_origin(base_url: str) -> str:
    parts = urlsplit(base_url)
    return f"{parts.scheme}://{parts.netloc}"


def machines_resource(origin: str) -> str | None:
    host = urlsplit(origin).hostname
    if host is None or "." not in host:
        return None
    label, domain = host.split(".", 1)
    port, _, _ = label.partition("-")
    if "-" in label and port.isdigit() and 0 < len(port) <= _PORT_MAX_WIDTH:
        return None
    return f"https://{domain}"


def authorized_spec(
    spec: RequestSpec,
    token_for: Callable[[], str],
    invalidate: Callable[[], None],
) -> RequestSpec:
    def build() -> RequestSpec:
        return with_bearer(spec, token_for())

    first = build()

    def refresh() -> RequestSpec:
        invalidate()
        return build()

    return RequestSpec(first.method, first.url, first.headers, first.content, refresh_auth=refresh)


async def async_authorized_spec(
    spec: RequestSpec,
    token_for: Callable[[], Awaitable[str]],
    invalidate: Callable[[], None],
) -> RequestSpec:
    async def build() -> RequestSpec:
        return with_bearer(spec, await token_for())

    first = await build()

    async def refresh() -> RequestSpec:
        invalidate()
        return await build()

    return RequestSpec(first.method, first.url, first.headers, first.content, refresh_auth=refresh)


class Auth:
    """The synchronous OAuth credential manager of one client."""

    def __init__(
        self,
        http: httpx.Client,
        *,
        api_key: str | None,
        base_url: str,
        timeout: float,
    ) -> None:
        self._http = http
        self._api_key = api_key
        self._timeout = timeout
        self._api_origin = _api_origin(base_url)
        self._source: _Credential | None = None
        self._discovery: _Discovery | None = None
        self._tokens: dict[str, Token] = {}
        self._locks: dict[str, threading.Lock] = {}

    def _resolve(self) -> _Credential:
        if self._source is None:
            self._source = _resolve_source(self._api_key)
        return self._source

    def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
    ) -> httpx.Response:
        try:
            return self._http.request(
                method,
                url,
                headers=headers,
                content=content,
                timeout=self._timeout,
                follow_redirects=False,
            )
        except httpx.TransportError as error:
            raise network_error(str(error) or type(error).__name__) from error

    def _get_json(self, url: str) -> object:
        response = self._request("GET", url, headers={"Accept": "application/json"})
        if response.is_error:
            raise _oauth_error(response)
        try:
            return response.json()
        except (json.JSONDecodeError, ValueError) as error:
            raise _invalid_response("The discovery document is not JSON.") from error  # noqa: TRY003 - public error copy

    def _discover(self) -> _Discovery:
        if self._discovery is not None:
            return self._discovery
        resource_document = self._get_json(f"{self._api_origin}/.well-known/oauth-protected-resource")
        servers = resource_document.get("authorization_servers") if isinstance(resource_document, dict) else None
        issuer = (
            servers[0].rstrip("/")
            if isinstance(servers, list) and servers and isinstance(servers[0], str) and servers[0]
            else None
        )
        if issuer is None:
            raise _invalid_response("The protected-resource metadata names no authorization server.")  # noqa: TRY003 - public error copy
        metadata = self._get_json(f"{issuer}/.well-known/oauth-authorization-server")
        self._discovery = _parse_discovery(resource_document, metadata)
        return self._discovery

    def _token_request(
        self,
        endpoint: str,
        pairs: list[tuple[str, str]],
        authorization: str | None = None,
    ) -> Token:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        if authorization is not None:
            headers["Authorization"] = authorization
        response = self._request(
            "POST",
            endpoint,
            headers=headers,
            content=urlencode(pairs).encode(),
        )
        if response.is_error:
            raise _oauth_error(response)
        return _parse_token(response)

    def _client_credentials(self, source: _Credential, discovery: _Discovery, resource: str) -> Token:
        pairs = [
            ("grant_type", "client_credentials"),
            ("resource", resource),
        ]
        return self._token_request(discovery.token_endpoint, pairs, _basic(source))

    def _exchange(
        self,
        source: _Credential,
        subject_token: str,
        resource: str,
        authorization_details: list[dict[str, object]] | None,
        discovery: _Discovery,
    ) -> Token:
        pairs = [
            ("grant_type", TOKEN_EXCHANGE_GRANT_TYPE),
            ("subject_token", subject_token),
            ("subject_token_type", ACCESS_TOKEN_TYPE),
            ("resource", resource),
        ]
        if authorization_details is not None:
            pairs.append(("authorization_details", json.dumps(authorization_details, separators=(",", ":"))))
        return self._token_request(discovery.token_endpoint, pairs, _basic(source))

    def _jwt_bearer(self, source: _Credential, resource: str, discovery: _Discovery) -> Token:
        audience = f"{discovery.issuer.rstrip('/')}/oauth2/token"
        assertion = _run_identity_program(source.identity_path, audience)
        pairs = [
            ("grant_type", JWT_BEARER_GRANT_TYPE),
            ("client_id", "svm"),
            ("assertion", assertion),
            ("resource", resource),
        ]
        return self._token_request(discovery.token_endpoint, pairs)

    def _valid(self, token: Token, now: float) -> bool:
        return token.expires_at - now > EXPIRY_MARGIN_S

    def _token_for(self, resource: str, kind: str) -> str:
        source = self._resolve()
        cached = self._tokens.get(resource)
        if cached is not None and self._valid(cached, _now()):
            return cached.access_token
        lock = self._locks.setdefault(resource, threading.Lock())
        with lock:
            cached = self._tokens.get(resource)
            if cached is not None and self._valid(cached, _now()):
                return cached.access_token
            discovery = self._discover()
            if source.kind == "key":
                if kind == "control":
                    token = self._client_credentials(source, discovery, self._api_origin)
                elif kind == "machines":
                    token = self._client_credentials(source, discovery, resource)
                else:
                    api = self._token_for(self._api_origin, "control")
                    token = self._exchange(source, api, resource, None, discovery)
            else:
                token = self._jwt_bearer(source, resource, discovery)
            self._tokens[resource] = token
            return token.access_token

    def api_token(self) -> str:
        return self._token_for(self._api_origin, "control")

    def host_token(self, origin: str) -> str:
        machines = machines_resource(origin)
        if machines is not None:
            return self._token_for(machines, "machines")
        return self._token_for(origin, "host")

    def invalidate_api(self) -> None:
        self._tokens.pop(self._api_origin, None)

    def invalidate_host(self, origin: str) -> None:
        machines = machines_resource(origin)
        self._tokens.pop(machines if machines is not None else origin, None)

    def exchange(
        self,
        resource: str,
        authorization_details: list[dict[str, object]] | None = None,
    ) -> Token:
        source = self._resolve()
        if source.kind != "key" and authorization_details is not None:
            # The JWT bearer grant cannot narrow a token: a grant asked for here must never come back as full control.
            raise _grant_needs_key_error()
        discovery = self._discover()
        if source.kind == "key":
            api = self._token_for(self._api_origin, "control")
            return self._exchange(source, api, resource, authorization_details, discovery)
        return self._jwt_bearer(source, resource, discovery)

    def revoke(self, token: str) -> None:
        source = self._resolve()
        discovery = self._discover()
        if discovery.revocation_endpoint is None:
            raise _invalid_response("The authorization server publishes no revocation endpoint.")  # noqa: TRY003 - public error copy
        pairs = [("token", token), ("token_type_hint", "access_token")]
        authorization: str | None = None
        if source.kind == "key":
            authorization = _basic(source)
        else:
            pairs.append(("client_id", "svm"))
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        if authorization is not None:
            headers["Authorization"] = authorization
        response = self._request(
            "POST",
            discovery.revocation_endpoint,
            headers=headers,
            content=urlencode(pairs).encode(),
        )
        if response.is_error:
            raise _oauth_error(response)


class AsyncAuth:
    """The asynchronous OAuth credential manager of one client."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        api_key: str | None,
        base_url: str,
        timeout: float,
    ) -> None:
        self._http = http
        self._api_key = api_key
        self._timeout = timeout
        self._api_origin = _api_origin(base_url)
        self._source: _Credential | None = None
        self._discovery: _Discovery | None = None
        self._discovery_lock = asyncio.Lock()
        self._tokens: dict[str, Token] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def _resolve(self) -> _Credential:
        if self._source is None:
            self._source = _resolve_source(self._api_key)
        return self._source

    async def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
    ) -> httpx.Response:
        try:
            return await self._http.request(
                method,
                url,
                headers=headers,
                content=content,
                timeout=self._timeout,
                follow_redirects=False,
            )
        except httpx.TransportError as error:
            raise network_error(str(error) or type(error).__name__) from error

    async def _get_json(self, url: str) -> object:
        response = await self._request("GET", url, headers={"Accept": "application/json"})
        if response.is_error:
            raise _oauth_error(response)
        try:
            return response.json()
        except (json.JSONDecodeError, ValueError) as error:
            raise _invalid_response("The discovery document is not JSON.") from error  # noqa: TRY003 - public error copy

    async def _discover(self) -> _Discovery:
        if self._discovery is not None:
            return self._discovery
        async with self._discovery_lock:
            if self._discovery is not None:
                return self._discovery
            resource_document = await self._get_json(f"{self._api_origin}/.well-known/oauth-protected-resource")
            servers = resource_document.get("authorization_servers") if isinstance(resource_document, dict) else None
            issuer = (
                servers[0].rstrip("/")
                if isinstance(servers, list) and servers and isinstance(servers[0], str) and servers[0]
                else None
            )
            if issuer is None:
                raise _invalid_response("The protected-resource metadata names no authorization server.")  # noqa: TRY003 - public error copy
            metadata = await self._get_json(f"{issuer}/.well-known/oauth-authorization-server")
            self._discovery = _parse_discovery(resource_document, metadata)
            return self._discovery

    async def _token_request(
        self,
        endpoint: str,
        pairs: list[tuple[str, str]],
        authorization: str | None = None,
    ) -> Token:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        if authorization is not None:
            headers["Authorization"] = authorization
        response = await self._request(
            "POST",
            endpoint,
            headers=headers,
            content=urlencode(pairs).encode(),
        )
        if response.is_error:
            raise _oauth_error(response)
        return _parse_token(response)

    async def _client_credentials(self, source: _Credential, discovery: _Discovery, resource: str) -> Token:
        pairs = [
            ("grant_type", "client_credentials"),
            ("resource", resource),
        ]
        return await self._token_request(discovery.token_endpoint, pairs, _basic(source))

    async def _exchange(
        self,
        source: _Credential,
        subject_token: str,
        resource: str,
        authorization_details: list[dict[str, object]] | None,
        discovery: _Discovery,
    ) -> Token:
        pairs = [
            ("grant_type", TOKEN_EXCHANGE_GRANT_TYPE),
            ("subject_token", subject_token),
            ("subject_token_type", ACCESS_TOKEN_TYPE),
            ("resource", resource),
        ]
        if authorization_details is not None:
            pairs.append(("authorization_details", json.dumps(authorization_details, separators=(",", ":"))))
        return await self._token_request(discovery.token_endpoint, pairs, _basic(source))

    async def _jwt_bearer(self, source: _Credential, resource: str, discovery: _Discovery) -> Token:
        audience = f"{discovery.issuer.rstrip('/')}/oauth2/token"
        assertion = _run_identity_program(source.identity_path, audience)
        pairs = [
            ("grant_type", JWT_BEARER_GRANT_TYPE),
            ("client_id", "svm"),
            ("assertion", assertion),
            ("resource", resource),
        ]
        return await self._token_request(discovery.token_endpoint, pairs)

    def _valid(self, token: Token, now: float) -> bool:
        return token.expires_at - now > EXPIRY_MARGIN_S

    async def _token_for(self, resource: str, kind: str) -> str:
        source = self._resolve()
        cached = self._tokens.get(resource)
        if cached is not None and self._valid(cached, _now()):
            return cached.access_token
        lock = self._locks.setdefault(resource, asyncio.Lock())
        async with lock:
            cached = self._tokens.get(resource)
            if cached is not None and self._valid(cached, _now()):
                return cached.access_token
            discovery = await self._discover()
            if source.kind == "key":
                if kind == "control":
                    token = await self._client_credentials(source, discovery, self._api_origin)
                elif kind == "machines":
                    token = await self._client_credentials(source, discovery, resource)
                else:
                    api = await self._token_for(self._api_origin, "control")
                    token = await self._exchange(source, api, resource, None, discovery)
            else:
                token = await self._jwt_bearer(source, resource, discovery)
            self._tokens[resource] = token
            return token.access_token

    async def api_token(self) -> str:
        return await self._token_for(self._api_origin, "control")

    async def host_token(self, origin: str) -> str:
        machines = machines_resource(origin)
        if machines is not None:
            return await self._token_for(machines, "machines")
        return await self._token_for(origin, "host")

    def invalidate_api(self) -> None:
        self._tokens.pop(self._api_origin, None)

    def invalidate_host(self, origin: str) -> None:
        machines = machines_resource(origin)
        self._tokens.pop(machines if machines is not None else origin, None)

    async def exchange(
        self,
        resource: str,
        authorization_details: list[dict[str, object]] | None = None,
    ) -> Token:
        source = self._resolve()
        if source.kind != "key" and authorization_details is not None:
            # The JWT bearer grant cannot narrow a token: a grant asked for here must never come back as full control.
            raise _grant_needs_key_error()
        discovery = await self._discover()
        if source.kind == "key":
            api = await self._token_for(self._api_origin, "control")
            return await self._exchange(source, api, resource, authorization_details, discovery)
        return await self._jwt_bearer(source, resource, discovery)

    async def revoke(self, token: str) -> None:
        source = self._resolve()
        discovery = await self._discover()
        if discovery.revocation_endpoint is None:
            raise _invalid_response("The authorization server publishes no revocation endpoint.")  # noqa: TRY003 - public error copy
        pairs = [("token", token), ("token_type_hint", "access_token")]
        authorization: str | None = None
        if source.kind == "key":
            authorization = _basic(source)
        else:
            pairs.append(("client_id", "svm"))
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        if authorization is not None:
            headers["Authorization"] = authorization
        response = await self._request(
            "POST",
            discovery.revocation_endpoint,
            headers=headers,
            content=urlencode(pairs).encode(),
        )
        if response.is_error:
            raise _oauth_error(response)
