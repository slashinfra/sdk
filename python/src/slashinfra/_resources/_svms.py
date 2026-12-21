"""The SVMs of the organization."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Mapping
from typing import TYPE_CHECKING, Unpack, cast

import httpx
from pydantic import ValidationError

from slashinfra import _core, _models
from slashinfra._svm import AsyncSvm, Svm

from ._snapshots import Archive

if TYPE_CHECKING:
    from slashinfra import _fields
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class Svms:
    """The SVMs of the configured project.

    Example:
        >>> vm = si.svms.create(name="user-ada")
        >>> vm.state
        'stopped'
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def create(
        self,
        *,
        ttl: float | None = None,
        profile: str | None = None,
        image: str | None = None,
        archive: Archive | None = None,
        **fields: Unpack[_fields.SvmCreate],
    ) -> Svm:
        """Create an SVM.

        A taken name raises `ConflictError` and the request is never retried;
        use `get_or_create` to return the SVM that already has the name.

        Args:
            ttl: The life of the SVM in seconds; rounded up to whole seconds.
            profile: The workload profile to copy, by id or by name; the API's `profile_id`.
            image: Create from this registry image; creates the snapshot first.
            archive: Create from this archive path or binary file; creates the snapshot first.
            **fields: The create fields, such as `name` or `memory_mib`.

        Returns:
            A handle whose data is the full SVM model.

        Raises:
            ConflictError: An SVM already has the name.
            SnapshotFailedError: The image snapshot failed.
            SlashinfraError: The API rejected the request.

        Example:
            >>> vm = si.svms.create(name="user-ada", profile="worker", ttl=7200)
            >>> db = si.svms.create(name="db", image="postgres:17")
            >>> vm.files.write("/home/user/app.py", "print(1)")
        """
        fields = cast("_fields.SvmCreate", _source_fields(self._client, image, archive, fields))
        spec, project = _create_spec(
            self._client._config, fields, name=None, ttl=ttl, profile=profile, get_or_create=False
        )
        return Svm(self._client, _created_svm(self._client, self._client._send(spec), project))

    def get_or_create(
        self,
        *,
        name: str,
        ttl: float | None = None,
        profile: str | None = None,
        image: str | None = None,
        archive: Archive | None = None,
        **fields: Unpack[_fields.SvmCreate],  # ty: ignore[invalid-type-form]
    ) -> Svm:
        """Create an SVM, or return the SVM that already has the name.

        The request may be retried safely: it creates the named SVM at most once.

        Args:
            name: The unique name of the SVM in its project.
            ttl: The life of the SVM in seconds; rounded up to whole seconds.
            profile: The workload profile to copy, by id or by name; the API's `profile_id`.
            image: Create from this registry image when no SVM has the name.
            archive: Create from this archive when no SVM has the name.
            **fields: The other create fields, such as `memory_mib`.

        Returns:
            A handle whose data is the full SVM model.

        Raises:
            SnapshotFailedError: The image snapshot failed.
            SlashinfraError: The API rejected the request.

        Example:
            >>> vm = si.svms.get_or_create(name="user-ada", profile="worker", ttl=7200)
            >>> vm.files.write("/home/user/app.py", "print(1)")
        """
        fields = cast("_fields.SvmCreate", _source_fields(self._client, image, archive, fields))
        spec, project = _create_spec(
            self._client._config, fields, name=name, ttl=ttl, profile=profile, get_or_create=True
        )
        response = self._client._send(spec, create_by_name=True)
        return Svm(self._client, _created_svm(self._client, response, project))

    def get(self, ref: str, *, project: str | None = None) -> Svm:
        """Return one SVM by id, name or host.

        Args:
            ref: The SVM id, its name in the project, or its host name.
            project: The project id or name; the client's project when omitted.

        Returns:
            A handle whose data is the full SVM model.

        Raises:
            NotFoundError: No SVM has that reference.

        Example:
            >>> vm = si.svms.get("user-ada")
            >>> vm.id
            '6f1c0f0e8a'
        """
        spec = _get_spec(self._client._config, ref, project)
        return Svm(self._client, _parse_svm(self._client._send(spec)))

    def list(
        self,
        *,
        label: Mapping[str, str] | None = None,
        limit: int | None = None,
        project: str | None = None,
    ) -> Iterator[Svm]:
        """Iterate the SVMs of a project, following every page.

        Args:
            label: Label filters, ANDed; each becomes a `label.<key>=<value>` query.
            limit: The page size, 1 to 200.
            project: The project id or name; the client's project when omitted.

        Yields:
            One handle per SVM, newest first.

        Example:
            >>> for vm in si.svms.list(label={"team": "a"}):
            ...     print(vm.name, vm.state)
        """
        cursor: str | None = None
        while True:
            spec = _list_spec(self._client._config, project, label, limit, cursor)
            page = _parse_svm_page(self._client._send(spec))
            for data in page.svms:
                yield Svm(self._client, data)
            cursor = page.next_cursor
            if cursor is None:
                return

    def delete(self, id: str, *, project: str | None = None) -> None:
        """Delete one SVM and its disk.

        Args:
            id: The SVM id.
            project: The project id or name; the client's project when omitted.

        Raises:
            NotFoundError: No SVM has that id.

        Example:
            >>> si.svms.delete("6f1c0f0e8a")
        """
        _core.api_checked(self._client._send(_delete_spec(self._client._config, id, project)))


class AsyncSvms:
    """The SVMs of the configured project, for AsyncSlashinfra.

    Example:
        >>> vm = await si.svms.create(name="user-ada")
        >>> vm.state
        'stopped'
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def create(
        self,
        *,
        ttl: float | None = None,
        profile: str | None = None,
        image: str | None = None,
        archive: Archive | None = None,
        **fields: Unpack[_fields.SvmCreate],
    ) -> AsyncSvm:
        """Create an SVM.

        A taken name raises `ConflictError` and the request is never retried;
        use `get_or_create` to return the SVM that already has the name.

        Args:
            ttl: The life of the SVM in seconds; rounded up to whole seconds.
            profile: The workload profile to copy, by id or by name; the API's `profile_id`.
            image: Create from this registry image; creates the snapshot first.
            archive: Create from this archive path or binary file; creates the snapshot first.
            **fields: The create fields, such as `name` or `memory_mib`.

        Returns:
            A handle whose data is the full SVM model.

        Raises:
            ConflictError: An SVM already has the name.
            SnapshotFailedError: The image snapshot failed.
            SlashinfraError: The API rejected the request.

        Example:
            >>> vm = await si.svms.create(name="user-ada", profile="worker", ttl=7200)
            >>> db = await si.svms.create(name="db", image="postgres:17")
            >>> await vm.exec("echo hi")
        """
        fields = cast("_fields.SvmCreate", await _asource_fields(self._client, image, archive, fields))
        spec, project = _create_spec(
            self._client._config, fields, name=None, ttl=ttl, profile=profile, get_or_create=False
        )
        response = await self._client._send(spec)
        return AsyncSvm(self._client, await _acreated_svm(self._client, response, project))

    async def get_or_create(
        self,
        *,
        name: str,
        ttl: float | None = None,
        profile: str | None = None,
        image: str | None = None,
        archive: Archive | None = None,
        **fields: Unpack[_fields.SvmCreate],  # ty: ignore[invalid-type-form]
    ) -> AsyncSvm:
        """Create an SVM, or return the SVM that already has the name.

        The request may be retried safely: it creates the named SVM at most once.

        Args:
            name: The unique name of the SVM in its project.
            ttl: The life of the SVM in seconds; rounded up to whole seconds.
            profile: The workload profile to copy, by id or by name; the API's `profile_id`.
            image: Create from this registry image when no SVM has the name.
            archive: Create from this archive when no SVM has the name.
            **fields: The other create fields, such as `memory_mib`.

        Returns:
            A handle whose data is the full SVM model.

        Raises:
            SnapshotFailedError: The image snapshot failed.
            SlashinfraError: The API rejected the request.

        Example:
            >>> vm = await si.svms.get_or_create(name="user-ada", profile="worker", ttl=7200)
            >>> await vm.exec("echo hi")
        """
        fields = cast("_fields.SvmCreate", await _asource_fields(self._client, image, archive, fields))
        spec, project = _create_spec(
            self._client._config, fields, name=name, ttl=ttl, profile=profile, get_or_create=True
        )
        response = await self._client._send(spec, create_by_name=True)
        return AsyncSvm(self._client, await _acreated_svm(self._client, response, project))

    async def get(self, ref: str, *, project: str | None = None) -> AsyncSvm:
        """Return one SVM by id, name or host.

        Args:
            ref: The SVM id, its name in the project, or its host name.
            project: The project id or name; the client's project when omitted.

        Returns:
            A handle whose data is the full SVM model.

        Raises:
            NotFoundError: No SVM has that reference.

        Example:
            >>> vm = await si.svms.get("user-ada")
            >>> vm.id
            '6f1c0f0e8a'
        """
        spec = _get_spec(self._client._config, ref, project)
        return AsyncSvm(self._client, _parse_svm(await self._client._send(spec)))

    async def list(
        self,
        *,
        label: Mapping[str, str] | None = None,
        limit: int | None = None,
        project: str | None = None,
    ) -> AsyncIterator[AsyncSvm]:
        """Iterate the SVMs of a project, following every page.

        Args:
            label: Label filters, ANDed; each becomes a `label.<key>=<value>` query.
            limit: The page size, 1 to 200.
            project: The project id or name; the client's project when omitted.

        Yields:
            One handle per SVM, newest first.

        Example:
            >>> async for vm in si.svms.list(label={"team": "a"}):
            ...     print(vm.name, vm.state)
        """
        cursor: str | None = None
        while True:
            spec = _list_spec(self._client._config, project, label, limit, cursor)
            page = _parse_svm_page(await self._client._send(spec))
            for data in page.svms:
                yield AsyncSvm(self._client, data)
            cursor = page.next_cursor
            if cursor is None:
                return

    async def delete(self, id: str, *, project: str | None = None) -> None:
        """Delete one SVM and its disk.

        Args:
            id: The SVM id.
            project: The project id or name; the client's project when omitted.

        Raises:
            NotFoundError: No SVM has that id.

        Example:
            >>> await si.svms.delete("6f1c0f0e8a")
        """
        _core.api_checked(await self._client._send(_delete_spec(self._client._config, id, project)))


def _source_fields(
    client: Slashinfra, image: str | None, archive: Archive | None, fields: Mapping[str, object]
) -> dict[str, object]:
    if image is None and archive is None:
        return dict(fields)
    if image is not None and archive is not None:
        raise TypeError("svms.create takes image or archive, not both")  # noqa: TRY003 - public error copy
    if "snapshot" in fields or "fork_of" in fields:
        raise TypeError("svms.create takes image or archive, not snapshot or fork_of")  # noqa: TRY003 - public error copy
    project = fields.get("project")
    snapshot = client.snapshots.create(
        image=image,
        archive=archive,
        wait=True,
        timeout=1800,
        project=project if isinstance(project, str) else None,
    )
    return {**fields, "snapshot": snapshot.name}


async def _asource_fields(
    client: AsyncSlashinfra, image: str | None, archive: Archive | None, fields: Mapping[str, object]
) -> dict[str, object]:
    if image is None and archive is None:
        return dict(fields)
    if image is not None and archive is not None:
        raise TypeError("svms.create takes image or archive, not both")  # noqa: TRY003 - public error copy
    if "snapshot" in fields or "fork_of" in fields:
        raise TypeError("svms.create takes image or archive, not snapshot or fork_of")  # noqa: TRY003 - public error copy
    project = fields.get("project")
    snapshot = await client.snapshots.create(
        image=image,
        archive=archive,
        wait=True,
        timeout=1800,
        project=project if isinstance(project, str) else None,
    )
    return {**fields, "snapshot": snapshot.name}


def _svm_create_body(  # noqa: PLR0913 - one argument per create field
    fields: Mapping[str, object],
    *,
    name: str | None,
    ttl: float | None,
    profile: str | None,
    get_or_create: bool,
    config: _core.Config,
) -> tuple[dict[str, object], str | None]:
    payload = dict(fields)
    payload.pop("get_or_create", None)
    if name is not None:
        payload["name"] = name
    if profile is not None:
        payload.setdefault("profile_id", profile)
    if ttl is not None:
        payload["ttl_s"] = _whole_seconds(ttl)
    request = _models.SvmCreate.model_validate(_core.with_project(payload, config))
    body = request.model_dump(exclude_unset=True, by_alias=True)
    if get_or_create:
        body["get_or_create"] = True
    project = body.get("project")
    return body, project if isinstance(project, str) else None


def _whole_seconds(seconds: object) -> int:
    if not isinstance(seconds, (int, float)):
        raise TypeError("ttl must be a number of seconds")  # noqa: TRY003 - public error copy
    return _core.whole_seconds(seconds)


def _created_svm(client: Slashinfra, response: httpx.Response, project: str | None) -> _models.Svm:
    created = _core.api_model(response, _models.SvmCreated)
    try:
        return _models.Svm.model_validate_json(response.content)
    except ValidationError:
        return _get_svm(client, created.id, project=project)


async def _acreated_svm(client: AsyncSlashinfra, response: httpx.Response, project: str | None) -> _models.Svm:
    created = _core.api_model(response, _models.SvmCreated)
    try:
        return _models.Svm.model_validate_json(response.content)
    except ValidationError:
        return await _aget_svm(client, created.id, project=project)


def _get_svm(client: Slashinfra, ref: str, *, project: str | None = None) -> _models.Svm:
    return _parse_svm(client._send(_get_spec(client._config, ref, project)))


async def _aget_svm(client: AsyncSlashinfra, ref: str, *, project: str | None = None) -> _models.Svm:
    return _parse_svm(await client._send(_get_spec(client._config, ref, project)))


def _create_spec(  # noqa: PLR0913 - one argument per create field
    config: _core.Config,
    fields: Mapping[str, object],
    *,
    name: str | None,
    ttl: float | None,
    profile: str | None,
    get_or_create: bool,
) -> tuple[_core.RequestSpec, str | None]:
    body, project = _svm_create_body(
        fields, name=name, ttl=ttl, profile=profile, get_or_create=get_or_create, config=config
    )
    return _core.api_spec(config, "POST", "/svms", body=body), project


def _get_spec(config: _core.Config, ref: str, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "GET", f"/svms/{_core.quote_path(ref)}", query=query)


def _list_spec(
    config: _core.Config,
    project: str | None,
    label: Mapping[str, str] | None,
    limit: int | None,
    cursor: str | None,
) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    if label is not None:
        query.extend((f"label.{key}", value) for key, value in label.items())
    if limit is not None:
        query.append(("limit", str(limit)))
    if cursor is not None:
        query.append(("cursor", cursor))
    return _core.api_spec(config, "GET", "/svms", query=query)


def _delete_spec(config: _core.Config, id: str, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "DELETE", f"/svms/{_core.quote_path(id)}", query=query)


def _parse_svm_page(response: httpx.Response) -> _models.SvmPage:
    return _core.api_model(response, _models.SvmPage)


def _parse_svm(response: httpx.Response) -> _models.Svm:
    return _core.api_model(response, _models.Svm)
