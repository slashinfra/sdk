"""The access rules of the view's project."""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING
from urllib.parse import quote

import httpx

from slashinfra import _core, _schema

if TYPE_CHECKING:
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class ProjectAccessRules:
    """The access rules of the view's project.

    Example:
        >>> acme.access_rules.get().rules
        []
    """

    def __init__(self, client: Slashinfra, project: str) -> None:
        self._client = client
        self._project = project

    def get(self) -> _schema.AccessRules:
        """Return the access rules of the view's project.

        Returns:
            The rules of the project.

        Example:
            >>> acme.access_rules.get().rules
            []
        """
        return _parse_access_rules(self._client._send(_get_spec(self._client._config, self._project)))

    def set(self, rules: builtins.list[dict[str, object]]) -> _schema.AccessRules:
        """Replace the access rules of the view's project whole.

        Args:
            rules: The rules that replace the stored list.

        Returns:
            The stored rules.

        Example:
            >>> acme.access_rules.set(
            ...     [{"from": {"role": "orchestrator"}, "to": {"role": "worker"}, "permissions": ["svms:read"]}]
            ... ).rules[0].permissions
            ['svms:read']
        """
        spec = _set_spec(self._client._config, self._project, rules)
        return _parse_access_rules(self._client._send(spec))


class AsyncProjectAccessRules:
    """The access rules of the view's project, for AsyncProjectClient.

    Example:
        >>> (await acme.access_rules.get()).rules
        []
    """

    def __init__(self, client: AsyncSlashinfra, project: str) -> None:
        self._client = client
        self._project = project

    async def get(self) -> _schema.AccessRules:
        """Return the access rules of the view's project.

        Returns:
            The rules of the project.

        Example:
            >>> (await acme.access_rules.get()).rules
            []
        """
        return _parse_access_rules(await self._client._send(_get_spec(self._client._config, self._project)))

    async def set(self, rules: builtins.list[dict[str, object]]) -> _schema.AccessRules:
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
        spec = _set_spec(self._client._config, self._project, rules)
        return _parse_access_rules(await self._client._send(spec))


def _access_rules_path(project: str) -> str:
    return f"/projects/{quote(project)}/access-rules"


def _get_spec(config: _core.Config, project: str) -> _core.RequestSpec:
    return _core.api_spec(config, "GET", _access_rules_path(project))


def _set_spec(config: _core.Config, project: str, rules: builtins.list[dict[str, object]]) -> _core.RequestSpec:
    body = _schema.AccessRulesSet.model_validate({"rules": rules})
    return _core.api_spec(config, "PUT", _access_rules_path(project), body=body)


def _parse_access_rules(response: httpx.Response) -> _schema.AccessRules:
    return _core.api_model(response, _schema.AccessRules)
