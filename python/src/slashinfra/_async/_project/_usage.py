"""The usage of one project, without a `project` option."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Protocol

from slashinfra import _models

if TYPE_CHECKING:
    pass


class AsyncProjectUsage(Protocol):
    """The usage of one project, for AsyncProjectClient.

    Example:
        >>> (await acme.usage.get()).plan.max_svms
        5
    """

    async def get(
        self, *, from_: int | None = None, to: int | None = None, label: Mapping[str, str] | None = None
    ) -> _models.Usage:
        """Return the usage of the view's project in a time range.

        A `label` filter narrows the result to the usage rows whose SVM held
        those labels at the end of their hour, deleted SVMs included; retained
        object storage stays organization-wide.

        Args:
            from_: The first Unix epoch millisecond to include.
            to: The last Unix epoch millisecond to include.
            label: Label filters, ANDed; each becomes a `label.<key>=<value>` query.

        Returns:
            The usage totals and the plan limits.

        Example:
            >>> (await acme.usage.get(label={"tenant": "acme"})).totals.running_ms
            1800000
        """
        ...
