"""The Postgres databases of a project and their branches and backups."""

from __future__ import annotations

import builtins
from collections.abc import Mapping
from typing import TYPE_CHECKING, Unpack

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra import _fields
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class Databases:
    """The Postgres databases of a project and their branches and backups.

    Example:
        >>> database = si.databases.create(name="app")
        >>> database.branches
        ['main']
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client
        self.backups = DatabasesBackups(client)
        self.branches = DatabasesBranches(client)

    def list(self, *, project: str | None = None) -> builtins.list[_models.Database]:
        """Return every database of a project, newest first.

        Args:
            project: The project id or name; the client's project when omitted.

        Returns:
            The databases.

        Example:
            >>> [database.name for database in si.databases.list()]
            ['app']
        """
        return _parse_database_list(self._client._send(_list_spec(self._client._config, project)))

    def create(self, **fields: Unpack[_fields.DatabaseCreate]) -> _models.DatabaseCreated:
        """Create a database with its `main` branch.

        Args:
            **fields: The create fields, such as `name` and `size`.

        Returns:
            The created database, with the password of its connection.

        Example:
            >>> si.databases.create(name="app").name
            'app'
        """
        return _parse_database_created(self._client._send(_create_spec(self._client._config, fields)))

    def get(self, name: str, *, project: str | None = None) -> _models.Database:
        """Return one database by name.

        Args:
            name: The database name.
            project: The project id or name; the client's project when omitted.

        Returns:
            The database, without its connection password.

        Example:
            >>> si.databases.get("app").branches
            ['main']
        """
        return _parse_database(self._client._send(_get_spec(self._client._config, name, project)))

    def delete(self, name: str, *, project: str | None = None) -> None:
        """Delete one database and every branch of it.

        Args:
            name: The database name.
            project: The project id or name; the client's project when omitted.

        Example:
            >>> si.databases.delete("app")
        """
        _core.api_checked(self._client._send(_delete_spec(self._client._config, name, project)))


class DatabasesBackups:
    """The scheduled backups of one database.

    Example:
        >>> schedule = si.databases.backups.create("app", cron="0 3 * * *", keep=7)
        >>> schedule.cron
        '0 3 * * *'
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def list(self, name: str, *, project: str | None = None) -> builtins.list[_models.Schedule]:
        """Return the backup schedules of a database.

        Args:
            name: The database name.
            project: The project id or name; the client's project when omitted.

        Returns:
            The schedules, each capturing a `backup` snapshot.

        Example:
            >>> [schedule.name for schedule in si.databases.backups.list("app")]
            ['app-backup']
        """
        return _parse_schedule_list(self._client._send(_backups_list_spec(self._client._config, name, project)))

    def create(
        self,
        name: str,
        *,
        project: str | None = None,
        **fields: Unpack[_fields.DatabaseBackupCreate],
    ) -> _models.Schedule:
        """Schedule regular backup snapshots of a database.

        Args:
            name: The database name.
            project: The project id or name; the client's project when omitted.
            **fields: The backup fields, such as `cron` and `keep`.

        Returns:
            The backup schedule.

        Example:
            >>> si.databases.backups.create("app", cron="0 3 * * *", keep=7).name
            'app-backup'
        """
        spec = _backups_create_spec(self._client._config, name, project, fields)
        return _parse_schedule(self._client._send(spec))


class DatabasesBranches:
    """The branches of one database; each branch is a machine of its own.

    Example:
        >>> branch = si.databases.branches.create("app", name="dev")
        >>> branch.name
        'dev'
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def create(
        self,
        database: str,
        *,
        project: str | None = None,
        **fields: Unpack[_fields.DatabaseBranchCreate],
    ) -> _models.DatabaseBranch:
        """Create a branch of a database.

        Args:
            database: The database name.
            project: The project id or name; the client's project when omitted.
            **fields: The branch fields, such as its `name`, `from` or `snapshot`.

        Returns:
            The new branch, with its connection.

        Example:
            >>> si.databases.branches.create("app", name="dev").name
            'dev'
        """
        spec = _branches_create_spec(self._client._config, database, project, fields)
        return _parse_branch(self._client._send(spec))

    def delete(self, name: str, branch: str, *, project: str | None = None) -> None:
        """Delete one branch of a database.

        Args:
            name: The database name.
            branch: The branch name.
            project: The project id or name; the client's project when omitted.

        Example:
            >>> si.databases.branches.delete("app", "dev")
        """
        spec = _branches_delete_spec(self._client._config, name, branch, project)
        _core.api_checked(self._client._send(spec))

    def rotate_password(self, name: str, branch: str, *, project: str | None = None) -> _models.DatabasePassword:
        """Rotate the password of one branch.

        Args:
            name: The database name.
            branch: The branch name.
            project: The project id or name; the client's project when omitted.

        Returns:
            The branch connection with its new password.

        Example:
            >>> si.databases.branches.rotate_password("app", "main").connection.user
            'postgres'
        """
        spec = _branches_rotate_password_spec(self._client._config, name, branch, project)
        return _parse_password(self._client._send(spec))


class AsyncDatabases:
    """The Postgres databases of a project, for AsyncSlashinfra.

    Example:
        >>> database = await si.databases.create(name="app")
        >>> database.branches
        ['main']
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client
        self.backups = AsyncDatabasesBackups(client)
        self.branches = AsyncDatabasesBranches(client)

    async def list(self, *, project: str | None = None) -> builtins.list[_models.Database]:
        """Return every database of a project, newest first.

        Args:
            project: The project id or name; the client's project when omitted.

        Returns:
            The databases.

        Example:
            >>> [database.name for database in await si.databases.list()]
            ['app']
        """
        return _parse_database_list(await self._client._send(_list_spec(self._client._config, project)))

    async def create(self, **fields: Unpack[_fields.DatabaseCreate]) -> _models.DatabaseCreated:
        """Create a database with its `main` branch.

        Args:
            **fields: The create fields, such as `name` and `size`.

        Returns:
            The created database, with the password of its connection.

        Example:
            >>> (await si.databases.create(name="app")).name
            'app'
        """
        return _parse_database_created(await self._client._send(_create_spec(self._client._config, fields)))

    async def get(self, name: str, *, project: str | None = None) -> _models.Database:
        """Return one database by name.

        Args:
            name: The database name.
            project: The project id or name; the client's project when omitted.

        Returns:
            The database, without its connection password.

        Example:
            >>> (await si.databases.get("app")).branches
            ['main']
        """
        return _parse_database(await self._client._send(_get_spec(self._client._config, name, project)))

    async def delete(self, name: str, *, project: str | None = None) -> None:
        """Delete one database and every branch of it.

        Args:
            name: The database name.
            project: The project id or name; the client's project when omitted.

        Example:
            >>> await si.databases.delete("app")
        """
        _core.api_checked(await self._client._send(_delete_spec(self._client._config, name, project)))


class AsyncDatabasesBackups:
    """The scheduled backups of one database, for AsyncSlashinfra.

    Example:
        >>> schedule = await si.databases.backups.create("app", cron="0 3 * * *", keep=7)
        >>> schedule.cron
        '0 3 * * *'
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def list(self, name: str, *, project: str | None = None) -> builtins.list[_models.Schedule]:
        """Return the backup schedules of a database.

        Args:
            name: The database name.
            project: The project id or name; the client's project when omitted.

        Returns:
            The schedules, each capturing a `backup` snapshot.

        Example:
            >>> [schedule.name for schedule in await si.databases.backups.list("app")]
            ['app-backup']
        """
        return _parse_schedule_list(await self._client._send(_backups_list_spec(self._client._config, name, project)))

    async def create(
        self,
        name: str,
        *,
        project: str | None = None,
        **fields: Unpack[_fields.DatabaseBackupCreate],
    ) -> _models.Schedule:
        """Schedule regular backup snapshots of a database.

        Args:
            name: The database name.
            project: The project id or name; the client's project when omitted.
            **fields: The backup fields, such as `cron` and `keep`.

        Returns:
            The backup schedule.

        Example:
            >>> (await si.databases.backups.create("app", cron="0 3 * * *", keep=7)).name
            'app-backup'
        """
        spec = _backups_create_spec(self._client._config, name, project, fields)
        return _parse_schedule(await self._client._send(spec))


class AsyncDatabasesBranches:
    """The branches of one database, for AsyncSlashinfra.

    Example:
        >>> branch = await si.databases.branches.create("app", name="dev")
        >>> branch.name
        'dev'
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def create(
        self,
        database: str,
        *,
        project: str | None = None,
        **fields: Unpack[_fields.DatabaseBranchCreate],
    ) -> _models.DatabaseBranch:
        """Create a branch of a database.

        Args:
            database: The database name.
            project: The project id or name; the client's project when omitted.
            **fields: The branch fields, such as its `name`, `from` or `snapshot`.

        Returns:
            The new branch, with its connection.

        Example:
            >>> (await si.databases.branches.create("app", name="dev")).name
            'dev'
        """
        spec = _branches_create_spec(self._client._config, database, project, fields)
        return _parse_branch(await self._client._send(spec))

    async def delete(self, name: str, branch: str, *, project: str | None = None) -> None:
        """Delete one branch of a database.

        Args:
            name: The database name.
            branch: The branch name.
            project: The project id or name; the client's project when omitted.

        Example:
            >>> await si.databases.branches.delete("app", "dev")
        """
        spec = _branches_delete_spec(self._client._config, name, branch, project)
        _core.api_checked(await self._client._send(spec))

    async def rotate_password(self, name: str, branch: str, *, project: str | None = None) -> _models.DatabasePassword:
        """Rotate the password of one branch.

        Args:
            name: The database name.
            branch: The branch name.
            project: The project id or name; the client's project when omitted.

        Returns:
            The branch connection with its new password.

        Example:
            >>> (await si.databases.branches.rotate_password("app", "main")).connection.user
            'postgres'
        """
        spec = _branches_rotate_password_spec(self._client._config, name, branch, project)
        return _parse_password(await self._client._send(spec))


def _database_path(name: str | None = None) -> str:
    return "/databases" if name is None else f"/databases/{_core.quote_path(name)}"


def _branch_path(name: str, branch: str) -> str:
    return f"{_database_path(name)}/branches/{_core.quote_path(branch)}"


def _list_spec(config: _core.Config, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "GET", _database_path(), query=query)


def _create_spec(config: _core.Config, fields: Mapping[str, object]) -> _core.RequestSpec:
    body = _models.DatabaseCreate.model_validate(_core.with_project(dict(fields), config))
    return _core.api_spec(config, "POST", _database_path(), body=body)


def _get_spec(config: _core.Config, name: str, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "GET", _database_path(name), query=query)


def _delete_spec(config: _core.Config, name: str, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "DELETE", _database_path(name), query=query)


def _backups_list_spec(config: _core.Config, name: str, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "GET", f"{_database_path(name)}/backups", query=query)


def _backups_create_spec(
    config: _core.Config, name: str, project: str | None, fields: Mapping[str, object]
) -> _core.RequestSpec:
    body = _models.DatabaseBackupCreate.model_validate(dict(fields))
    query = _core.project_query(config, project)
    return _core.api_spec(config, "POST", f"{_database_path(name)}/backups", query=query, body=body)


def _branches_create_spec(
    config: _core.Config, database: str, project: str | None, fields: Mapping[str, object]
) -> _core.RequestSpec:
    body = _models.DatabaseBranchCreate.model_validate(dict(fields))
    query = _core.project_query(config, project)
    return _core.api_spec(config, "POST", f"{_database_path(database)}/branches", query=query, body=body)


def _branches_delete_spec(config: _core.Config, name: str, branch: str, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "DELETE", _branch_path(name, branch), query=query)


def _branches_rotate_password_spec(
    config: _core.Config, name: str, branch: str, project: str | None
) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "POST", f"{_branch_path(name, branch)}/password", query=query)


def _parse_database_list(response: httpx.Response) -> builtins.list[_models.Database]:
    return _core.api_model_list(response, _models.Database)


def _parse_database_created(response: httpx.Response) -> _models.DatabaseCreated:
    return _core.api_model(response, _models.DatabaseCreated)


def _parse_database(response: httpx.Response) -> _models.Database:
    return _core.api_model(response, _models.Database)


def _parse_schedule_list(response: httpx.Response) -> builtins.list[_models.Schedule]:
    return _core.api_model_list(response, _models.Schedule)


def _parse_schedule(response: httpx.Response) -> _models.Schedule:
    return _core.api_model(response, _models.Schedule)


def _parse_branch(response: httpx.Response) -> _models.DatabaseBranch:
    return _core.api_model(response, _models.DatabaseBranch)


def _parse_password(response: httpx.Response) -> _models.DatabasePassword:
    return _core.api_model(response, _models.DatabasePassword)
