"""The sleep policy of one SVM."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Unpack
from urllib.parse import quote

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra import _fields

    from ._handle import AsyncSvm, Svm


class SvmSleep:
    """The sleep policy of one SVM.

    Example:
        >>> vm.sleep.set(mode="off").root.mode
        'off'
    """

    def __init__(self, svm: Svm) -> None:
        self._svm = svm

    def set(self, **fields: Unpack[_fields.SleepSet]) -> _models.Sleep:
        """Set the sleep policy of the SVM.

        Args:
            **fields: The `mode` (`auto`, `timer` or `off`) and, for `timer`, `after_s`.

        Returns:
            The stored sleep policy.

        Example:
            >>> vm.sleep.set(mode="timer", after_s=1800).root.mode
            'timer'
        """
        spec = _set_spec(self._svm._client._config, self._svm.id, fields)
        return _parse_sleep(self._svm._client._send(spec))


class AsyncSvmSleep:
    """The sleep policy of one SVM, for AsyncSvm.

    Example:
        >>> (await vm.sleep.set(mode="off")).root.mode
        'off'
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm

    async def set(self, **fields: Unpack[_fields.SleepSet]) -> _models.Sleep:
        """Set the sleep policy of the SVM.

        Args:
            **fields: The `mode` (`auto`, `timer` or `off`) and, for `timer`, `after_s`.

        Returns:
            The stored sleep policy.

        Example:
            >>> (await vm.sleep.set(mode="timer", after_s=1800)).root.mode
            'timer'
        """
        spec = _set_spec(self._svm._client._config, self._svm.id, fields)
        return _parse_sleep(await self._svm._client._send(spec))


def _set_spec(config: _core.Config, svm_id: str, fields: Mapping[str, object]) -> _core.RequestSpec:
    body = _models.SleepSet.model_validate(dict(fields))
    query = _core.project_query(config, None)
    return _core.api_spec(config, "PUT", f"/svms/{quote(svm_id, safe='')}/sleep", query=query, body=body)


def _parse_sleep(response: httpx.Response) -> _models.Sleep:
    return _core.api_model(response, _models.Sleep)
