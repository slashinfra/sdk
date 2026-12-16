"""The SVM handle: lifecycle, settings and the capability wiring."""

from __future__ import annotations

import time
from collections.abc import AsyncGenerator, Generator, Mapping, Sequence
from contextlib import (
    AbstractAsyncContextManager,
    asynccontextmanager,
    contextmanager,
    suppress,
)
from types import TracebackType
from typing import TYPE_CHECKING, Literal, Unpack
from urllib.parse import quote, urlsplit

import httpx

from slashinfra import _auth, _core, _models
from slashinfra._agents import AsyncSvmAgents, SvmAgents
from slashinfra._errors import ConflictError, NotFoundError, SlashinfraError

from ._base import _AsyncSvmBase, _SvmBase
from ._desktop import AsyncSvmBrowser, AsyncSvmDesktop, SvmBrowser, SvmDesktop
from ._grants import AsyncSvmGrants, SvmGrants
from ._inbox import AsyncSvmInbox, AsyncSvmMessages, SvmInbox, SvmMessages
from ._ports import AsyncSvmPorts, SvmPorts
from ._schedules import AsyncSvmSchedules, SvmSchedules
from ._services import AsyncSvmServices, SvmServices
from ._sleep import AsyncSvmSleep, SvmSleep
from ._snapshots import AsyncSvmSnapshots, SvmSnapshots
from ._terminals import AsyncSvmTerminals, SvmTerminals

if TYPE_CHECKING:
    from slashinfra import _fields
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class Svm(_SvmBase):
    """A handle for one SVM, with the full model in `data`.

    Example:
        >>> vm = si.svms.get("user-ada")
        >>> vm.exec(["python3", "app.py"], cwd="/home/user").stdout
        'hi\\n'
    """

    def __init__(self, client: Slashinfra, data: _models.Svm) -> None:
        self._client = client
        self._data = data
        super().__init__(_origin(data.url))
        self.ports = SvmPorts(self)
        self.grants = SvmGrants(self)
        self.snapshots = SvmSnapshots(self)
        self.schedules = SvmSchedules(self)
        self.inbox = SvmInbox(self)
        self.messages = SvmMessages(self)
        self.sleep = SvmSleep(self)
        self.services = SvmServices(self)
        self.terminals = SvmTerminals(self)
        self.agents = SvmAgents(self)
        self.desktop = SvmDesktop(self)
        self.browser = SvmBrowser(self)

    @property
    def id(self) -> str:
        """The SVM id.

        Example:
            >>> si.svms.get("user-ada").id
            '6f1c0f0e8a'
        """
        return self._data.id

    @property
    def name(self) -> str | None:
        """The SVM name, or None when it has none.

        Example:
            >>> si.svms.get("user-ada").name
            'user-ada'
        """
        return self._data.name

    @property
    def state(self) -> str:
        """The reported state: `running`, `paused`, `stopped` or `unknown`.

        Example:
            >>> si.svms.get("user-ada").state
            'stopped'
        """
        return str(self._data.state)

    @property
    def data(self) -> _models.Svm:
        """The full generated Svm model.

        Example:
            >>> si.svms.get("user-ada").data.memory_mib
            2048
        """
        return self._data

    def _spec(  # noqa: PLR0913 - one argument per request field
        self,
        method: str,
        path: str,
        *,
        query: Sequence[tuple[str, str]] = (),
        content: bytes | None = None,
        accept: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> _core.RequestSpec:
        return _core.svm_spec(
            self._origin,
            method,
            path,
            query=query,
            content=content,
            accept=accept,
            headers=headers,
        )

    def _send(self, spec: _core.RequestSpec, *, timeout: float | None = None) -> httpx.Response:
        auth = self._client._auth
        prepared = _auth.authorized_spec(
            spec,
            lambda: auth.host_token(self._origin),
            lambda: auth.invalidate_host(self._origin),
        )
        return self._client._transport.send(prepared, timeout=timeout)

    @contextmanager
    def _stream(self, spec: _core.RequestSpec, *, retry: bool = True) -> Generator[httpx.Response, None, None]:
        auth = self._client._auth
        prepared = _auth.authorized_spec(
            spec,
            lambda: auth.host_token(self._origin),
            lambda: auth.invalidate_host(self._origin),
        )
        with self._client._transport.stream(prepared, retry=retry) as response:
            yield response

    def start(self) -> _models.SvmActionResult:
        """Start the SVM.

        Returns:
            The state and generation after the action.

        Example:
            >>> vm.start().state
            'running'
        """
        return _parse_action_result(self._client._send(_lifecycle_spec(self._client._config, self.id, "start")))

    def stop(self) -> _models.SvmActionResult:
        """Stop the SVM and keep its disk.

        Returns:
            The state and generation after the action.

        Example:
            >>> vm.stop().state
            'stopped'
        """
        return _parse_action_result(self._client._send(_lifecycle_spec(self._client._config, self.id, "stop")))

    def pause(self) -> _models.SvmActionResult:
        """Pause the SVM.

        Returns:
            The state and generation after the action.

        Example:
            >>> vm.pause().state
            'paused'
        """
        return _parse_action_result(self._client._send(_lifecycle_spec(self._client._config, self.id, "pause")))

    def delete(self) -> None:
        """Delete the SVM and its disk.

        Example:
            >>> vm.delete()
        """
        _core.api_checked(self._client._send(_delete_spec(self._client._config, self.id)))

    def __enter__(self) -> Svm:
        """Enter a block that deletes the SVM on exit.

        Returns:
            This handle.

        Example:
            >>> with si.svms.create() as vm:
            ...     print(vm.exec(["uname"]).stdout)
            Linux
        """
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Delete the SVM on leaving the block; a missing SVM is already gone.

        Example:
            >>> with si.svms.create(name="build-1"):
            ...     pass
        """
        with suppress(NotFoundError):
            self.delete()

    def fork(
        self,
        *,
        name: str | None = None,
        ttl: float | None = None,
        **fields: Unpack[_fields.SvmCreate],  # ty: ignore[invalid-type-form]
    ) -> Svm:
        """Create a new SVM from a snapshot of this one's disk as of now; running programs and memory do
        not carry over.

        Args:
            name: The name of the new SVM, when it needs one.
            ttl: The life of the new SVM in seconds; rounded up to whole seconds.
            **fields: The other create fields, such as `memory_mib`.

        Returns:
            A handle for the new SVM.

        Example:
            >>> forked = vm.fork(name="build-2")
            >>> forked.name
            'build-2'
        """
        return self._client.svms.create(
            fork_of=self.id,
            name=name,  # ty: ignore[invalid-argument-type]
            ttl=ttl,
            **fields,  # ty: ignore[parameter-already-assigned]
        )

    def refresh(self) -> Svm:
        """Read the SVM again and replace this handle's data.

        Returns:
            This handle.

        Example:
            >>> vm.refresh().state
            'running'
        """
        self._data = _parse_svm(self._client._send(_fetch_spec(self._client._config, self.id)))
        return self

    def update(
        self,
        *,
        project: str | None = None,
        **fields: Unpack[_fields.SvmUpdate],
    ) -> _models.SvmUpdated:
        """Change the settings of the SVM.

        Args:
            project: The project id or name; the client's project when omitted.
            **fields: The settings to change, such as `name`, `labels` or `toolsets`.

        Returns:
            The updated SVM settings.

        Example:
            >>> vm.update(labels={"team": "a"}).labels
            {'team': 'a'}
        """
        spec = _update_spec(self._client._config, self.id, project, fields)
        return _parse_updated(self._client._send(spec))

    def wait(self, state: Literal["running", "paused", "stopped"], *, timeout: float | None = None) -> Svm:
        """Wait until the SVM reports a state.

        Args:
            state: `running`, `paused` or `stopped`.
            timeout: The longest total wait in seconds; wait until the state is reported when omitted.

        Returns:
            This handle with the refreshed data; at the deadline it returns the current state without raising.

        Raises:
            ValueError: The state is not a lifecycle state.

        Example:
            >>> vm.wait("running", timeout=120).state
            'running'
        """
        if state not in {"running", "paused", "stopped"}:
            raise ValueError(  # noqa: TRY003 - public error copy
                "state must be running, paused or stopped"
            )
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining <= 0:
                self.refresh()
                return self
            spec = _wait_spec(self._client._config, self.id, state, self._data.generation, remaining)
            try:
                data = _parse_svm(self._client._send(spec))
            except ConflictError as error:
                if error.code != "generation_moved":
                    raise
                self.refresh()
            except SlashinfraError as error:
                if error.code != "wait_timeout":
                    raise
            else:
                self._data = data
                return self


class AsyncSvm(_AsyncSvmBase):
    """A handle for one SVM, with the full model in `data`, for AsyncSlashinfra.

    Example:
        >>> vm = await si.svms.get("user-ada")
        >>> (await vm.exec("echo hi")).stdout
        'hi\\n'
    """

    def __init__(self, client: AsyncSlashinfra, data: _models.Svm) -> None:
        self._client = client
        self._data = data
        super().__init__(_origin(data.url))
        self.ports = AsyncSvmPorts(self)
        self.grants = AsyncSvmGrants(self)
        self.snapshots = AsyncSvmSnapshots(self)
        self.schedules = AsyncSvmSchedules(self)
        self.inbox = AsyncSvmInbox(self)
        self.messages = AsyncSvmMessages(self)
        self.sleep = AsyncSvmSleep(self)
        self.services = AsyncSvmServices(self)
        self.terminals = AsyncSvmTerminals(self)
        self.agents = AsyncSvmAgents(self)
        self.desktop = AsyncSvmDesktop(self)
        self.browser = AsyncSvmBrowser(self)

    @property
    def id(self) -> str:
        """The SVM id.

        Example:
            >>> (await si.svms.get("user-ada")).id
            '6f1c0f0e8a'
        """
        return self._data.id

    @property
    def name(self) -> str | None:
        """The SVM name, or None when it has none.

        Example:
            >>> (await si.svms.get("user-ada")).name
            'user-ada'
        """
        return self._data.name

    @property
    def state(self) -> str:
        """The reported state: `running`, `paused`, `stopped` or `unknown`.

        Example:
            >>> (await si.svms.get("user-ada")).state
            'stopped'
        """
        return str(self._data.state)

    @property
    def data(self) -> _models.Svm:
        """The full generated Svm model.

        Example:
            >>> (await si.svms.get("user-ada")).data.memory_mib
            2048
        """
        return self._data

    def _spec(  # noqa: PLR0913 - one argument per request field
        self,
        method: str,
        path: str,
        *,
        query: Sequence[tuple[str, str]] = (),
        content: bytes | None = None,
        accept: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> _core.RequestSpec:
        return _core.svm_spec(
            self._origin,
            method,
            path,
            query=query,
            content=content,
            accept=accept,
            headers=headers,
        )

    async def _send(self, spec: _core.RequestSpec, *, timeout: float | None = None) -> httpx.Response:
        auth = self._client._auth
        prepared = await _auth.async_authorized_spec(
            spec,
            lambda: auth.host_token(self._origin),
            lambda: auth.invalidate_host(self._origin),
        )
        return await self._client._transport.send(prepared, timeout=timeout)

    @asynccontextmanager
    async def _authorized_stream(self, spec: _core.RequestSpec, *, retry: bool) -> AsyncGenerator[httpx.Response, None]:
        auth = self._client._auth
        prepared = await _auth.async_authorized_spec(
            spec,
            lambda: auth.host_token(self._origin),
            lambda: auth.invalidate_host(self._origin),
        )
        async with self._client._transport.stream(prepared, retry=retry) as response:
            yield response

    def _stream(self, spec: _core.RequestSpec, *, retry: bool = True) -> AbstractAsyncContextManager[httpx.Response]:
        return self._authorized_stream(spec, retry=retry)

    async def start(self) -> _models.SvmActionResult:
        """Start the SVM.

        Returns:
            The state and generation after the action.

        Example:
            >>> (await vm.start()).state
            'running'
        """
        return _parse_action_result(await self._client._send(_lifecycle_spec(self._client._config, self.id, "start")))

    async def stop(self) -> _models.SvmActionResult:
        """Stop the SVM and keep its disk.

        Returns:
            The state and generation after the action.

        Example:
            >>> (await vm.stop()).state
            'stopped'
        """
        return _parse_action_result(await self._client._send(_lifecycle_spec(self._client._config, self.id, "stop")))

    async def pause(self) -> _models.SvmActionResult:
        """Pause the SVM.

        Returns:
            The state and generation after the action.

        Example:
            >>> (await vm.pause()).state
            'paused'
        """
        return _parse_action_result(await self._client._send(_lifecycle_spec(self._client._config, self.id, "pause")))

    async def delete(self) -> None:
        """Delete the SVM and its disk.

        Example:
            >>> await vm.delete()
        """
        _core.api_checked(await self._client._send(_delete_spec(self._client._config, self.id)))

    async def __aenter__(self) -> AsyncSvm:
        """Enter a block that deletes the SVM on exit.

        Returns:
            This handle.

        Example:
            >>> async with await si.svms.create() as vm:
            ...     print((await vm.exec(["uname"])).stdout)
            Linux
        """
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Delete the SVM on leaving the block; a missing SVM is already gone.

        Example:
            >>> async with await si.svms.create(name="build-1"):
            ...     pass
        """
        with suppress(NotFoundError):
            await self.delete()

    async def fork(
        self,
        *,
        name: str | None = None,
        ttl: float | None = None,
        **fields: Unpack[_fields.SvmCreate],  # ty: ignore[invalid-type-form]
    ) -> AsyncSvm:
        """Create a new SVM from a snapshot of this one's disk as of now; running programs and memory do
        not carry over.

        Args:
            name: The name of the new SVM, when it needs one.
            ttl: The life of the new SVM in seconds; rounded up to whole seconds.
            **fields: The other create fields, such as `memory_mib`.

        Returns:
            A handle for the new SVM.

        Example:
            >>> forked = await vm.fork(name="build-2")
            >>> forked.name
            'build-2'
        """
        return await self._client.svms.create(
            fork_of=self.id,
            name=name,  # ty: ignore[invalid-argument-type]
            ttl=ttl,
            **fields,  # ty: ignore[parameter-already-assigned]
        )

    async def refresh(self) -> AsyncSvm:
        """Read the SVM again and replace this handle's data.

        Returns:
            This handle.

        Example:
            >>> (await vm.refresh()).state
            'running'
        """
        self._data = _parse_svm(await self._client._send(_fetch_spec(self._client._config, self.id)))
        return self

    async def update(
        self,
        *,
        project: str | None = None,
        **fields: Unpack[_fields.SvmUpdate],
    ) -> _models.SvmUpdated:
        """Change the settings of the SVM.

        Args:
            project: The project id or name; the client's project when omitted.
            **fields: The settings to change, such as `name`, `labels` or `toolsets`.

        Returns:
            The updated SVM settings.

        Example:
            >>> (await vm.update(labels={"team": "a"})).labels
            {'team': 'a'}
        """
        spec = _update_spec(self._client._config, self.id, project, fields)
        return _parse_updated(await self._client._send(spec))

    async def wait(self, state: Literal["running", "paused", "stopped"], *, timeout: float | None = None) -> AsyncSvm:
        """Wait until the SVM reports a state.

        Args:
            state: `running`, `paused` or `stopped`.
            timeout: The longest total wait in seconds; wait until the state is reported when omitted.

        Returns:
            This handle with the refreshed data; at the deadline it returns the current state without raising.

        Raises:
            ValueError: The state is not a lifecycle state.

        Example:
            >>> (await vm.wait("running", timeout=120)).state
            'running'
        """
        if state not in {"running", "paused", "stopped"}:
            raise ValueError(  # noqa: TRY003 - public error copy
                "state must be running, paused or stopped"
            )
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining <= 0:
                await self.refresh()
                return self
            spec = _wait_spec(self._client._config, self.id, state, self._data.generation, remaining)
            try:
                data = _parse_svm(await self._client._send(spec))
            except ConflictError as error:
                if error.code != "generation_moved":
                    raise
                await self.refresh()
            except SlashinfraError as error:
                if error.code != "wait_timeout":
                    raise
            else:
                self._data = data
                return self


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme else url


def _lifecycle_spec(config: _core.Config, svm_id: str, action: str) -> _core.RequestSpec:
    query = _core.project_query(config, None)
    return _core.api_spec(config, "POST", f"/svms/{quote(svm_id, safe='')}/{action}", query=query)


def _delete_spec(config: _core.Config, svm_id: str) -> _core.RequestSpec:
    return _core.api_spec(config, "DELETE", f"/svms/{quote(svm_id, safe='')}")


def _update_spec(
    config: _core.Config, svm_id: str, project: str | None, fields: Mapping[str, object]
) -> _core.RequestSpec:
    body = _models.SvmUpdate.model_validate(dict(fields))
    query = _core.project_query(config, project)
    return _core.api_spec(config, "PATCH", f"/svms/{quote(svm_id, safe='')}", query=query, body=body)


def _wait_spec(
    config: _core.Config, svm_id: str, state: str, generation: int, remaining: float | None
) -> _core.RequestSpec:
    query = _core.project_query(config, None)
    query.extend([("state", state), ("generation", str(generation))])
    if remaining is not None:
        query.append(("timeout_s", str(max(1, min(60, _core.whole_seconds(remaining))))))
    return _core.api_spec(config, "GET", f"/svms/{quote(svm_id, safe='')}/wait", query=query)


def _fetch_spec(config: _core.Config, id: str) -> _core.RequestSpec:
    query = _core.project_query(config, None)
    return _core.api_spec(config, "GET", f"/svms/{quote(id, safe='')}", query=query)


def _parse_action_result(response: httpx.Response) -> _models.SvmActionResult:
    return _core.api_model(response, _models.SvmActionResult)


def _parse_updated(response: httpx.Response) -> _models.SvmUpdated:
    return _core.api_model(response, _models.SvmUpdated)


def _parse_svm(response: httpx.Response) -> _models.Svm:
    return _core.api_model(response, _models.Svm)
