"""The schedules of one SVM and their past fires."""

from __future__ import annotations

import builtins
from collections.abc import Mapping
from typing import TYPE_CHECKING, Unpack
from urllib.parse import quote

import httpx

from slashinfra import _core, _models
from slashinfra._errors import SlashinfraError

if TYPE_CHECKING:
    from slashinfra import _fields

    from ._handle import AsyncSvm, Svm


class SvmScheduleRuns:
    """The past fires of one schedule of an SVM.

    Example:
        >>> [run.status for run in vm.schedules.runs.list("01JCK3AAAAAAAAAAAAAAAAAAAA")]
        ['started']
    """

    def __init__(self, svm: Svm) -> None:
        self._svm = svm

    def list(self, schedule_id: str) -> builtins.list[_models.ScheduleRun]:
        """Return the last 50 runs of a schedule, newest first.

        Args:
            schedule_id: The schedule id.

        Returns:
            One row per fire.

        Example:
            >>> vm.schedules.runs.list("01JCK3AAAAAAAAAAAAAAAAAAAA")[0].status
            'started'
        """
        spec = _runs_list_spec(self._svm._client._config, self._svm.id, schedule_id)
        return _parse_run_list(self._svm._client._send(spec))


class SvmSchedules:
    """The schedules of one SVM.

    Example:
        >>> schedule = vm.schedules.create(
        ...     name="nightly", cron="0 3 * * *", action={"type": "command", "command": "make backup"}
        ... )
        >>> schedule.next_at > 0
        True
    """

    def __init__(self, svm: Svm) -> None:
        self._svm = svm
        self.runs = SvmScheduleRuns(svm)

    def list(self) -> builtins.list[_models.Schedule]:
        """Return the schedules of the SVM, by name.

        Returns:
            The schedules.

        Example:
            >>> [schedule.name for schedule in vm.schedules.list()]
            ['nightly']
        """
        spec = _list_spec(self._svm._client._config, self._svm.id)
        return _parse_schedule_list(self._svm._client._send(spec))

    def create(self, **fields: Unpack[_fields.ScheduleCreate]) -> _models.Schedule:
        """Create a schedule of the SVM.

        Args:
            **fields: The schedule fields, such as `name`, `cron` and `action`.

        Returns:
            The created schedule.

        Example:
            >>> vm.schedules.create(name="nightly", cron="0 3 * * *",
            ...     action={"type": "command", "command": "make backup"}).name
            'nightly'
        """
        spec = _create_spec(self._svm._client._config, self._svm.id, fields)
        return _parse_schedule(self._svm._client._send(spec))

    def get(self, id: str) -> _models.Schedule:
        """Return one schedule of the SVM by id or name.

        Args:
            id: The schedule id or name.

        Returns:
            The schedule.

        Example:
            >>> vm.schedules.get("nightly").cron
            '0 3 * * *'
        """
        spec = _get_spec(self._svm._client._config, self._svm.id, id)
        return _parse_schedule(self._svm._client._send(spec))

    def update(self, id: str, **fields: Unpack[_fields.ScheduleUpdate]) -> _models.Schedule:
        """Change a schedule of the SVM.

        Args:
            id: The schedule id or name.
            **fields: The fields to change, such as `cron` or `enabled`.

        Returns:
            The updated schedule.

        Example:
            >>> vm.schedules.update("nightly", enabled=False).enabled
            False
        """
        spec = _update_spec(self._svm._client._config, self._svm.id, id, fields)
        return _parse_schedule(self._svm._client._send(spec))

    def delete(self, id: str) -> None:
        """Delete a schedule of the SVM.

        Args:
            id: The schedule id or name.

        Example:
            >>> vm.schedules.delete("nightly")
        """
        spec = _delete_spec(self._svm._client._config, self._svm.id, id)
        _core.api_checked(self._svm._client._send(spec))

    def run(self, id: str) -> _models.ScheduleRunStarted:
        """Fire a schedule of the SVM now.

        Args:
            id: The schedule id or name.

        Returns:
            The queued run and its due time.

        Example:
            >>> vm.schedules.run("nightly").run
            '01JCK3AAAAAAAAAAAAAAAAAAAA:1795957766661'
        """
        spec = _run_spec(self._svm._client._config, self._svm.id, id)
        return _parse_run_started(self._svm._client._send(spec))


class AsyncSvmScheduleRuns:
    """The past fires of one schedule of an SVM, for AsyncSvm.

    Example:
        >>> [run.status for run in await vm.schedules.runs.list("01JCK3AAAAAAAAAAAAAAAAAAAA")]
        ['started']
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm

    async def list(self, schedule_id: str) -> builtins.list[_models.ScheduleRun]:
        """Return the last 50 runs of a schedule, newest first.

        Args:
            schedule_id: The schedule id.

        Returns:
            One row per fire.

        Example:
            >>> (await vm.schedules.runs.list("01JCK3AAAAAAAAAAAAAAAAAAAA"))[0].status
            'started'
        """
        spec = _runs_list_spec(self._svm._client._config, self._svm.id, schedule_id)
        return _parse_run_list(await self._svm._client._send(spec))


class AsyncSvmSchedules:
    """The schedules of one SVM, for AsyncSvm.

    Example:
        >>> schedule = await vm.schedules.create(
        ...     name="nightly", cron="0 3 * * *", action={"type": "command", "command": "make backup"}
        ... )
        >>> schedule.next_at > 0
        True
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm
        self.runs = AsyncSvmScheduleRuns(svm)

    async def list(self) -> builtins.list[_models.Schedule]:
        """Return the schedules of the SVM, by name.

        Returns:
            The schedules.

        Example:
            >>> [schedule.name for schedule in await vm.schedules.list()]
            ['nightly']
        """
        spec = _list_spec(self._svm._client._config, self._svm.id)
        return _parse_schedule_list(await self._svm._client._send(spec))

    async def create(self, **fields: Unpack[_fields.ScheduleCreate]) -> _models.Schedule:
        """Create a schedule of the SVM.

        Args:
            **fields: The schedule fields, such as `name`, `cron` and `action`.

        Returns:
            The created schedule.

        Example:
            >>> (await vm.schedules.create(name="nightly", cron="0 3 * * *",
            ...     action={"type": "command", "command": "make backup"})).name
            'nightly'
        """
        spec = _create_spec(self._svm._client._config, self._svm.id, fields)
        return _parse_schedule(await self._svm._client._send(spec))

    async def get(self, id: str) -> _models.Schedule:
        """Return one schedule of the SVM by id or name.

        Args:
            id: The schedule id or name.

        Returns:
            The schedule.

        Example:
            >>> (await vm.schedules.get("nightly")).cron
            '0 3 * * *'
        """
        spec = _get_spec(self._svm._client._config, self._svm.id, id)
        return _parse_schedule(await self._svm._client._send(spec))

    async def update(self, id: str, **fields: Unpack[_fields.ScheduleUpdate]) -> _models.Schedule:
        """Change a schedule of the SVM.

        Args:
            id: The schedule id or name.
            **fields: The fields to change, such as `cron` or `enabled`.

        Returns:
            The updated schedule.

        Example:
            >>> (await vm.schedules.update("nightly", enabled=False)).enabled
            False
        """
        spec = _update_spec(self._svm._client._config, self._svm.id, id, fields)
        return _parse_schedule(await self._svm._client._send(spec))

    async def delete(self, id: str) -> None:
        """Delete a schedule of the SVM.

        Args:
            id: The schedule id or name.

        Example:
            >>> await vm.schedules.delete("nightly")
        """
        spec = _delete_spec(self._svm._client._config, self._svm.id, id)
        _core.api_checked(await self._svm._client._send(spec))

    async def run(self, id: str) -> _models.ScheduleRunStarted:
        """Fire a schedule of the SVM now.

        Args:
            id: The schedule id or name.

        Returns:
            The queued run and its due time.

        Example:
            >>> (await vm.schedules.run("nightly")).run
            '01JCK3AAAAAAAAAAAAAAAAAAAA:1795957766661'
        """
        spec = _run_spec(self._svm._client._config, self._svm.id, id)
        return _parse_run_started(await self._svm._client._send(spec))


def _schedules_path(svm_id: str, schedule_id: str | None = None) -> str:
    path = f"/svms/{quote(svm_id, safe='')}/schedules"
    return path if schedule_id is None else f"{path}/{quote(schedule_id, safe='')}"


def _runs_list_spec(config: _core.Config, svm_id: str, schedule_id: str) -> _core.RequestSpec:
    query = _core.project_query(config, None)
    return _core.api_spec(config, "GET", f"{_schedules_path(svm_id, schedule_id)}/runs", query=query)


def _list_spec(config: _core.Config, svm_id: str) -> _core.RequestSpec:
    query = _core.project_query(config, None)
    return _core.api_spec(config, "GET", _schedules_path(svm_id), query=query)


def _create_spec(config: _core.Config, svm_id: str, fields: Mapping[str, object]) -> _core.RequestSpec:
    body = _models.ScheduleCreate.model_validate(dict(fields))
    query = _core.project_query(config, None)
    return _core.api_spec(config, "POST", _schedules_path(svm_id), query=query, body=body)


def _get_spec(config: _core.Config, svm_id: str, id: str) -> _core.RequestSpec:
    query = _core.project_query(config, None)
    return _core.api_spec(config, "GET", _schedules_path(svm_id, id), query=query)


def _update_spec(config: _core.Config, svm_id: str, id: str, fields: Mapping[str, object]) -> _core.RequestSpec:
    body = _models.ScheduleUpdate.model_validate(dict(fields))
    query = _core.project_query(config, None)
    return _core.api_spec(config, "PATCH", _schedules_path(svm_id, id), query=query, body=body)


def _delete_spec(config: _core.Config, svm_id: str, id: str) -> _core.RequestSpec:
    query = _core.project_query(config, None)
    return _core.api_spec(config, "DELETE", _schedules_path(svm_id, id), query=query)


def _run_spec(config: _core.Config, svm_id: str, id: str) -> _core.RequestSpec:
    query = _core.project_query(config, None)
    return _core.api_spec(config, "POST", f"{_schedules_path(svm_id, id)}/run", query=query)


def _parse_run_list(response: httpx.Response) -> builtins.list[_models.ScheduleRun]:
    body = _core.response_json(response)
    if not isinstance(body, list):
        raise SlashinfraError(0, "invalid_response", "The schedule run list was not a list.")
    return [_core.validate_model(_models.ScheduleRun, item) for item in body]


def _parse_schedule_list(response: httpx.Response) -> builtins.list[_models.Schedule]:
    body = _core.response_json(response)
    if not isinstance(body, list):
        raise SlashinfraError(0, "invalid_response", "The schedule list was not a list.")
    return [_core.validate_model(_models.Schedule, item) for item in body]


def _parse_schedule(response: httpx.Response) -> _models.Schedule:
    return _core.api_model(response, _models.Schedule)


def _parse_run_started(response: httpx.Response) -> _models.ScheduleRunStarted:
    return _core.api_model(response, _models.ScheduleRunStarted)
