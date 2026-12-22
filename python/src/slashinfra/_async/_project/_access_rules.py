"""The access rules of the view's project."""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING

from slashinfra import _models
from slashinfra._async._resources._projects import (
    _access_rules_get_spec,
    _access_rules_set_spec,
    _parse_access_rules,
)

if TYPE_CHECKING:
    from slashinfra._async._client import AsyncSlashinfra


class AsyncProjectAccessRules:
    """The access rules of the view's project, for AsyncProjectClient.

    Example:
        >>> (await acme.access_rules.get()).rules
        []
    """

    def __init__(self, client: AsyncSlashinfra, project: str) -> None:
        self._client = client
        self._project = project

    async def get(self) -> _models.AccessRules:
        """Return the access rules of the view's project.

        Returns:
            The rules of the project.

        Example:
            >>> (await acme.access_rules.get()).rules
            []
        """
        return _parse_access_rules(
            await self._client._send(_access_rules_get_spec(self._client._config, self._project))
        )

    async def set(self, rules: builtins.list[dict[str, object]]) -> _models.AccessRules:
        """Replace the access rules of the view's project whole.

        Args:
            rules: The rules that replace the stored list.

        Returns:
            The stored rules.

        Example:
            >>> (await acme.access_rules.set(
            ...     [{"from": {"role": "orchestrator"}, "to": {"role": "worker"}, "permissions": ["svms:read"]}]
            ... )).rules[0].permissions
            ['svms:read']
        """
        spec = _access_rules_set_spec(self._client._config, self._project, {"rules": rules})
        return _parse_access_rules(await self._client._send(spec))
