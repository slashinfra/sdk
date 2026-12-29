"""The projects of the organization and their access rules."""

from __future__ import annotations

import builtins
from collections.abc import Mapping
from typing import TYPE_CHECKING, Unpack

import httpx

from slashinfra import _core, _fields, _models

if TYPE_CHECKING:
    from slashinfra._async._client import AsyncSlashinfra


class AsyncProjects:
    """The projects of the organization, for AsyncSlashinfra.

    Example:
        >>> project = await si.projects.create("staging")
        >>> project.name
        'staging'
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client
        self.access_rules = AsyncProjectsAccessRules(client)

    async def list(self) -> builtins.list[_models.Project]:
        """Return every project of the organization.

        Returns:
            The projects, newest first.

        Example:
            >>> [project.name for project in await si.projects.list()]
            ['default', 'staging']
        """
        return _parse_project_list(await self._client._send(_list_spec(self._client._config)))

    async def create(self, name: str) -> _models.Project:
        """Create a project.

        Args:
            name: The project name, lowercase letters, digits and hyphens.

        Returns:
            The new project.

        Example:
            >>> (await si.projects.create("staging")).id
            'proj_6f1c0f0e8a'
        """
        return _parse_project(await self._client._send(_create_spec(self._client._config, name)))

    async def get(self, ref: str) -> _models.Project:
        """Return one project by id or name.

        Args:
            ref: The project id or name.

        Returns:
            The project.

        Example:
            >>> (await si.projects.get("staging")).name
            'staging'
        """
        return _parse_project(await self._client._send(_get_spec(self._client._config, ref)))

    async def update(self, ref: str, name: str) -> _models.Project:
        """Rename a project.

        Args:
            ref: The project id or name.
            name: The new name.

        Returns:
            The updated project.

        Example:
            >>> (await si.projects.update("staging", "stage")).name
            'stage'
        """
        return _parse_project(await self._client._send(_update_spec(self._client._config, ref, name)))

    async def delete(self, ref: str) -> None:
        """Delete an empty project.

        Args:
            ref: The project id or name.

        Example:
            >>> await si.projects.delete("staging")
        """
        _core.api_checked(await self._client._send(_delete_spec(self._client._config, ref)))


class AsyncProjectsAccessRules:
    """The access rules of one project, for AsyncSlashinfra.

    Example:
        >>> rules = await si.projects.access_rules.get("staging")
        >>> len(rules.rules)
        0
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def get(self, ref: str) -> _models.AccessRules:
        """Return the access rules of a project.

        Args:
            ref: The project id or name.

        Returns:
            The rules of the project.

        Example:
            >>> (await si.projects.access_rules.get("staging")).rules
            []
        """
        return _parse_access_rules(await self._client._send(_access_rules_get_spec(self._client._config, ref)))

    async def set(self, ref: str, **fields: Unpack[_fields.AccessRulesSet]) -> _models.AccessRules:
        """Replace the access rules of a project whole.

        Args:
            ref: The project id or name.
            **fields: The `rules` that replace the stored list.

        Returns:
            The stored rules.

        Example:
            >>> (await si.projects.access_rules.set(
            ...     "staging",
            ...     rules=[{"from": {"role": "worker"}, "to": {}, "permissions": ["svms:read"]}],
            ... )).rules[0].permissions
            ['svms:read']
        """
        return _parse_access_rules(await self._client._send(_access_rules_set_spec(self._client._config, ref, fields)))

    async def put(self, ref: str, name: str, rule: _fields.AccessRuleSet | _models.AccessRule) -> _models.AccessRule:
        """Create or replace one access rule of a project.

        Args:
            ref: The project id or name.
            name: The name of the rule. Another `name` in the rule renames it.
            rule: The rule to store, or a rule of an answer.

        Returns:
            The stored rule.

        Example:
            >>> rule = {"from": {"role": "worker"}, "to": {}, "permissions": ["svms:read"]}
            >>> (await si.projects.access_rules.put("staging", "workers", rule)).name
            'workers'
        """
        spec = _access_rule_spec(self._client._config, "PUT", ref, name, rule)
        return _core.api_model(await self._client._send(spec), _models.AccessRule)

    async def delete(self, ref: str, name: str) -> None:
        """Delete one access rule of a project.

        Args:
            ref: The project id or name.
            name: The name of the rule.

        Example:
            >>> await si.projects.access_rules.delete("staging", "workers")
        """
        _core.api_checked(await self._client._send(_access_rule_spec(self._client._config, "DELETE", ref, name)))


def _projects_path(ref: str | None = None) -> str:
    return "/projects" if ref is None else f"/projects/{_core.quote_path(ref)}"


def _list_spec(config: _core.Config) -> _core.RequestSpec:
    return _core.api_spec(config, "GET", _projects_path())


def _create_spec(config: _core.Config, name: str) -> _core.RequestSpec:
    return _core.api_spec(config, "POST", _projects_path(), body=_models.ProjectCreate(name=name))


def _get_spec(config: _core.Config, ref: str) -> _core.RequestSpec:
    return _core.api_spec(config, "GET", _projects_path(ref))


def _update_spec(config: _core.Config, ref: str, name: str) -> _core.RequestSpec:
    body = _models.ProjectUpdate(name=name)
    return _core.api_spec(config, "PATCH", _projects_path(ref), body=body)


def _delete_spec(config: _core.Config, ref: str) -> _core.RequestSpec:
    return _core.api_spec(config, "DELETE", _projects_path(ref))


def _access_rules_get_spec(config: _core.Config, ref: str) -> _core.RequestSpec:
    return _core.api_spec(config, "GET", f"{_projects_path(ref)}/access-rules")


def _access_rules_set_spec(config: _core.Config, ref: str, fields: Mapping[str, object]) -> _core.RequestSpec:
    body = _models.AccessRulesSet.model_validate(dict(fields))
    return _core.api_spec(config, "PUT", f"{_projects_path(ref)}/access-rules", body=body)


def _access_rule_spec(config: _core.Config, method: str, ref: str, name: str, rule: object = None) -> _core.RequestSpec:
    body = rule if rule is None or isinstance(rule, _models.AccessRule) else _models.AccessRuleSet.model_validate(rule)
    return _core.api_spec(config, method, f"{_projects_path(ref)}/access-rules/{_core.quote_path(name)}", body=body)


def _parse_project_list(response: httpx.Response) -> builtins.list[_models.Project]:
    return _core.api_model_list(response, _models.Project)


def _parse_project(response: httpx.Response) -> _models.Project:
    return _core.api_model(response, _models.Project)


def _parse_access_rules(response: httpx.Response) -> _models.AccessRules:
    return _core.api_model(response, _models.AccessRules)
