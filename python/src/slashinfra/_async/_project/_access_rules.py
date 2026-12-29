"""The access rules of the view's project."""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING

from slashinfra import _core, _fields, _models
from slashinfra._async._resources._projects import (
    _access_rule_spec,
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

    async def put(self, name: str, rule: _fields.AccessRuleSet | _models.AccessRule) -> _models.AccessRule:
        """Create or replace one access rule of the view's project.

        Args:
            name: The name of the rule. Another `name` in the rule renames it.
            rule: The rule to store, or a rule of an answer.

        Returns:
            The stored rule.

        Example:
            >>> rule = {"from": {"role": "worker"}, "to": {}, "permissions": ["svms:read"]}
            >>> (await acme.access_rules.put("workers", rule)).name
            'workers'
        """
        spec = _access_rule_spec(self._client._config, "PUT", self._project, name, rule)
        return _core.api_model(await self._client._send(spec), _models.AccessRule)

    async def delete(self, name: str) -> None:
        """Delete one access rule of the view's project.

        Args:
            name: The name of the rule.

        Example:
            >>> await acme.access_rules.delete("workers")
        """
        spec = _access_rule_spec(self._client._config, "DELETE", self._project, name)
        _core.api_checked(await self._client._send(spec))
