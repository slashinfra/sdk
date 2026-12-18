"""The mailbox operations shared by the calling SVM and the SVM handles."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from urllib.parse import quote

import httpx

from . import _core, _models

_Query = list[tuple[str, str]]


class Mailbox:
    def __init__(
        self,
        config: _core.Config,
        send: Callable[[_core.RequestSpec], httpx.Response],
        ref: str,
        *,
        project: bool,
    ) -> None:
        self._config = config
        self._send = send
        self._ref = ref
        self._project = project

    def _query(self) -> _Query:
        return _core.project_query(self._config, None) if self._project else []

    def _path(self, id: str | None = None) -> str:
        path = f"/svms/{quote(self._ref, safe='')}/messages"
        return path if id is None else f"{path}/{_core.quote_path(id)}"

    def list(self, *, all: bool | None = None, limit: int | None = None) -> _models.MessageList:
        query = self._query()
        if all is not None:
            query.append(("all", "true" if all else "false"))
        if limit is not None:
            query.append(("limit", str(limit)))
        spec = _core.api_spec(self._config, "GET", self._path(), query=query)
        return _core.api_model(self._send(spec), _models.MessageList)

    def get(self, id: str) -> _models.Message:
        spec = _core.api_spec(self._config, "GET", self._path(id), query=self._query())
        return _core.api_model(self._send(spec), _models.Message)

    def ack(self, id: str) -> None:
        spec = _core.api_spec(self._config, "POST", f"{self._path(id)}/ack", query=self._query())
        _core.api_checked(self._send(spec))

    def attachment(self, id: str, index: int) -> bytes:
        spec = _core.api_spec(self._config, "GET", f"{self._path(id)}/attachments/{index}", query=self._query())
        return _core.api_checked(self._send(spec)).content

    def raw(self, id: str) -> bytes:
        spec = _core.api_spec(self._config, "GET", f"{self._path(id)}/raw", query=self._query())
        return _core.api_checked(self._send(spec)).content

    def reply(self, id: str, fields: Mapping[str, object]) -> None:
        body = _models.MessageReply.model_validate(dict(fields))
        spec = _core.api_spec(self._config, "POST", f"{self._path(id)}/reply", query=self._query(), body=body)
        _core.api_checked(self._send(spec))


class AsyncMailbox:
    def __init__(
        self,
        config: _core.Config,
        send: Callable[[_core.RequestSpec], Awaitable[httpx.Response]],
        ref: str,
        *,
        project: bool,
    ) -> None:
        self._config = config
        self._send = send
        self._ref = ref
        self._project = project

    def _query(self) -> _Query:
        return _core.project_query(self._config, None) if self._project else []

    def _path(self, id: str | None = None) -> str:
        path = f"/svms/{quote(self._ref, safe='')}/messages"
        return path if id is None else f"{path}/{_core.quote_path(id)}"

    async def list(self, *, all: bool | None = None, limit: int | None = None) -> _models.MessageList:
        query = self._query()
        if all is not None:
            query.append(("all", "true" if all else "false"))
        if limit is not None:
            query.append(("limit", str(limit)))
        spec = _core.api_spec(self._config, "GET", self._path(), query=query)
        return _core.api_model(await self._send(spec), _models.MessageList)

    async def get(self, id: str) -> _models.Message:
        spec = _core.api_spec(self._config, "GET", self._path(id), query=self._query())
        return _core.api_model(await self._send(spec), _models.Message)

    async def ack(self, id: str) -> None:
        spec = _core.api_spec(self._config, "POST", f"{self._path(id)}/ack", query=self._query())
        _core.api_checked(await self._send(spec))

    async def attachment(self, id: str, index: int) -> bytes:
        spec = _core.api_spec(self._config, "GET", f"{self._path(id)}/attachments/{index}", query=self._query())
        return _core.api_checked(await self._send(spec)).content

    async def raw(self, id: str) -> bytes:
        spec = _core.api_spec(self._config, "GET", f"{self._path(id)}/raw", query=self._query())
        return _core.api_checked(await self._send(spec)).content

    async def reply(self, id: str, fields: Mapping[str, object]) -> None:
        body = _models.MessageReply.model_validate(dict(fields))
        spec = _core.api_spec(self._config, "POST", f"{self._path(id)}/reply", query=self._query(), body=body)
        _core.api_checked(await self._send(spec))
