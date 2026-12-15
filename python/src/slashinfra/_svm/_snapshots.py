"""The snapshot actions of one SVM."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Unpack
from urllib.parse import quote

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra import _fields

    from ._handle import AsyncSvm, Svm


class SvmSnapshots:
    """The snapshot actions of one SVM.

    Example:
        >>> snapshot = vm.snapshots.create(name="before-upgrade")
        >>> snapshot.state
        'creating'
    """

    def __init__(self, svm: Svm) -> None:
        self._svm = svm

    def create(
        self,
        *,
        ttl: float | None = None,
        **fields: Unpack[_fields.SnapshotCreate],
    ) -> _models.Snapshot:
        """Capture the disk of the SVM.

        Args:
            ttl: The life of the snapshot in seconds; rounded up to whole seconds.
            **fields: The optional snapshot `name`; the server picks one when omitted.

        Returns:
            The creating snapshot.

        Example:
            >>> vm.snapshots.create(name="before-upgrade").name
            'before-upgrade'
        """
        spec = _create_spec(self._svm._client._config, self._svm.id, ttl, fields)
        return _parse_snapshot(self._svm._client._send(spec))


class AsyncSvmSnapshots:
    """The snapshot actions of one SVM, for AsyncSvm.

    Example:
        >>> snapshot = await vm.snapshots.create(name="before-upgrade")
        >>> snapshot.state
        'creating'
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm

    async def create(
        self,
        *,
        ttl: float | None = None,
        **fields: Unpack[_fields.SnapshotCreate],
    ) -> _models.Snapshot:
        """Capture the disk of the SVM.

        Args:
            ttl: The life of the snapshot in seconds; rounded up to whole seconds.
            **fields: The optional snapshot `name`; the server picks one when omitted.

        Returns:
            The creating snapshot.

        Example:
            >>> snapshot = await vm.snapshots.create(name="before-upgrade")
            >>> snapshot.name
            'before-upgrade'
        """
        spec = _create_spec(self._svm._client._config, self._svm.id, ttl, fields)
        return _parse_snapshot(await self._svm._client._send(spec))


def _create_spec(
    config: _core.Config, svm_id: str, ttl: float | None, fields: Mapping[str, object]
) -> _core.RequestSpec:
    payload = dict(fields)
    if ttl is not None:
        payload["ttl_s"] = _core.whole_seconds(ttl)
    body = _models.SnapshotCreate.model_validate(payload)
    query = _core.project_query(config, None)
    return _core.api_spec(config, "POST", f"/svms/{quote(svm_id, safe='')}/snapshots", query=query, body=body)


def _parse_snapshot(response: httpx.Response) -> _models.Snapshot:
    return _core.api_model(response, _models.Snapshot)
