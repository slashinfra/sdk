"""The usage and plan limits of the organization."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class UsageResource:
    """The usage and plan limits of the organization.

    Example:
        >>> usage = si.usage.get()
        >>> usage.plan.max_svms
        5
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def get(
        self,
        *,
        project: str | None = None,
        from_: int | None = None,
        to: int | None = None,
        label: Mapping[str, str] | None = None,
    ) -> _models.Usage:
        """Return the usage of a time range.

        A `label` filter narrows the result to the usage rows whose SVM held
        those labels at the end of their hour, deleted SVMs included; retained
        object storage stays organization-wide.

        Args:
            project: The project id or name; the client's project when omitted.
            from_: The first Unix epoch millisecond to include.
            to: The last Unix epoch millisecond to include.
            label: Label filters, ANDed; each becomes a `label.<key>=<value>` query.

        Returns:
            The usage totals and the plan limits.

        Example:
            >>> si.usage.get(from_=1767225600000, to=1769904000000, label={"tenant": "acme"}).totals.running_ms
            1800000
        """
        spec = _get_spec(self._client._config, project, from_, to, label)
        return _parse_usage(self._client._send(spec))


class AsyncUsageResource:
    """The usage and plan limits of the organization, for AsyncSlashinfra.

    Example:
        >>> usage = await si.usage.get()
        >>> usage.plan.max_svms
        5
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def get(
        self,
        *,
        project: str | None = None,
        from_: int | None = None,
        to: int | None = None,
        label: Mapping[str, str] | None = None,
    ) -> _models.Usage:
        """Return the usage of a time range.

        A `label` filter narrows the result to the usage rows whose SVM held
        those labels at the end of their hour, deleted SVMs included; retained
        object storage stays organization-wide.

        Args:
            project: The project id or name; the client's project when omitted.
            from_: The first Unix epoch millisecond to include.
            to: The last Unix epoch millisecond to include.
            label: Label filters, ANDed; each becomes a `label.<key>=<value>` query.

        Returns:
            The usage totals and the plan limits.

        Example:
            >>> (await si.usage.get(from_=1767225600000, label={"tenant": "acme"})).totals.running_ms
            1800000
        """
        spec = _get_spec(self._client._config, project, from_, to, label)
        return _parse_usage(await self._client._send(spec))


def _get_spec(
    config: _core.Config,
    project: str | None,
    from_: int | None,
    to: int | None,
    label: Mapping[str, str] | None,
) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    if from_ is not None:
        query.append(("from", str(from_)))
    if to is not None:
        query.append(("to", str(to)))
    if label is not None:
        query.extend((f"label.{key}", value) for key, value in label.items())
    return _core.api_spec(config, "GET", "/usage", query=query)


def _parse_usage(response: httpx.Response) -> _models.Usage:
    return _core.api_model(response, _models.Usage)
