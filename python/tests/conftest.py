from __future__ import annotations

import asyncio
import inspect
import os
from collections.abc import AsyncIterable, AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any, TypeVar, cast

import httpx

from slashinfra import AsyncSlashinfra, Slashinfra

os.environ.setdefault("SI_TEST_SVM_IDENTITY_PATH", str(Path(__file__).with_name("missing-si-identity")))

T = TypeVar("T")

Handler = Callable[[httpx.Request], httpx.Response]


class Clock:
    def __init__(self, *values: float) -> None:
        self._values = list(values)
        self._last = 0.0

    def monotonic(self) -> float:
        if self._values:
            self._last = self._values.pop(0)
        return self._last


class ChunkStream(httpx.SyncByteStream, httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks

    def __iter__(self) -> Iterator[bytes]:
        yield from self._chunks

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks:
            yield chunk


def _fake_oauth(request: httpx.Request) -> httpx.Response | None:
    path = request.url.path
    if request.method == "GET" and path == "/.well-known/oauth-protected-resource":
        return httpx.Response(
            200,
            json={
                "resource": f"{request.url.scheme}://{request.url.netloc}",
                "authorization_servers": ["https://auth.test"],
                "bearer_methods_supported": ["header"],
            },
        )
    if request.url.host == "auth.test":
        if request.method == "GET" and path == "/.well-known/oauth-authorization-server":
            return httpx.Response(
                200,
                json={
                    "issuer": "https://auth.test",
                    "token_endpoint": "https://auth.test/oauth2/token",
                    "revocation_endpoint": "https://auth.test/oauth2/revoke",
                },
            )
        if request.method == "POST" and path == "/oauth2/token":
            return httpx.Response(
                200,
                json={
                    "access_token": "si_test",
                    "token_type": "Bearer",
                    "expires_in": 900,
                    "scope": "si:owner",
                },
            )
        if request.method == "POST" and path == "/oauth2/revoke":
            return httpx.Response(200)
    return None


def oauth_handler(handler: Handler) -> Handler:
    def wrapped(request: httpx.Request) -> httpx.Response:
        fake = _fake_oauth(request)
        if fake is not None:
            return fake
        return handler(request)

    return wrapped


class Harness:
    def __init__(  # noqa: PLR0913 - test harness
        self,
        mode: str,
        handler: Handler,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        project: str | None = None,
        max_retries: int | None = None,
    ) -> None:
        self.mode = mode
        self.handler = oauth_handler(handler)
        self.api_key = api_key
        self.base_url = base_url
        self.project = project
        self.max_retries = max_retries

    def run(self, fn: Callable[[Any], T | object]) -> T:
        if self.mode == "sync":
            client = Slashinfra(
                api_key=self.api_key,
                base_url=self.base_url,
                project=self.project,
                max_retries=self.max_retries,
                http_client=httpx.Client(transport=httpx.MockTransport(self.handler)),
            )
            try:
                result = fn(client)
                if inspect.isawaitable(result):
                    raise TypeError("the sync client returned an awaitable")  # noqa: TRY003 - test harness
                if isinstance(result, Iterator):
                    result = list(result)
                return cast(T, result)
            finally:
                client.close()

        async def go() -> object:
            client = AsyncSlashinfra(
                api_key=self.api_key,
                base_url=self.base_url,
                project=self.project,
                max_retries=self.max_retries,
                http_client=httpx.AsyncClient(transport=httpx.MockTransport(self.handler)),
            )
            try:
                result = fn(client)
                if inspect.isawaitable(result):
                    result = await result
                if isinstance(result, AsyncIterable):
                    return [item async for item in result]
                if isinstance(result, Iterator):
                    return list(result)
                return result
            finally:
                await client.close()

        return cast(T, asyncio.run(go()))


def with_svm(mode: str, client: Any, fn: Callable[[Any], object]) -> object:
    if mode == "sync":
        return fn(client.svms.get("user-ada"))

    async def go() -> object:
        vm = await client.svms.get("user-ada")
        result = fn(vm)
        if inspect.isawaitable(result):
            result = await result
        return result

    return go()


def whoami_payload() -> dict[str, object]:
    return {
        "org": "org_2fH7kLmN9pQrSt",
        "org_name": "Acme Inc.",
        "email": "jenny@example.com",
        "role": "owner",
    }


def svm_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "compute_mode": "shared",
        "concurrency": 64,
        "cpu_millis": 1000,
        "created_ms": 1767225600000,
        "disk_mib": 51200,
        "egress": {"allowed_domains": [], "filtering": False},
        "env": {},
        "expires_at": None,
        "generation": 1,
        "github": None,
        "guest_vcpus": 1,
        "host": "6f1c0f0e8a.slashinfra.dev",
        "id": "6f1c0f0e8a",
        "image": "default",
        "inbox": {"allowed_senders": None, "enabled": False},
        "labels": {},
        "memory_mib": 2048,
        "name": "user-ada",
        "project": "proj_6f1c0f0e8a",
        "readiness": None,
        "region": "eu",
        "secret_injections": [],
        "sleep": {"mode": "auto"},
        "source_image": None,
        "state": "stopped",
        "state_changed_ms": 1767225600000,
        "toolsets": [],
        "url": "https://6f1c0f0e8a.slashinfra.dev/bin/bash",
    }
    payload.update(overrides)
    return payload


def svm_created_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "id": "6f1c0f0e8a",
        "name": "user-ada",
        "host": "6f1c0f0e8a.slashinfra.dev",
        "project": "proj_6f1c0f0e8a",
        "labels": {},
        "generation": 1,
        "toolsets": [],
        "url": "https://6f1c0f0e8a.slashinfra.dev/bin/bash",
        "expires_at": None,
        "region": "eu",
    }
    payload.update(overrides)
    return payload


def sse_bytes(events: list[tuple[str, str]]) -> list[bytes]:
    return [f"event: {name}\ndata: {data}\n\n".encode() for name, data in events]


def sse_response(
    events: list[tuple[str, str]],
    *,
    status: int = 200,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    merged = {"content-type": "text/event-stream", **(headers or {})}
    return httpx.Response(status, headers=merged, stream=ChunkStream(sse_bytes(events)))
