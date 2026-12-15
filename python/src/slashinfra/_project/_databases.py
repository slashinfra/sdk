"""The Postgres databases of one project, without a `project` option."""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING, Unpack

from slashinfra import _models

if TYPE_CHECKING:
    from slashinfra import _fields
    from slashinfra._resources._databases import (
        AsyncDatabases,
        AsyncDatabasesBackups,
        AsyncDatabasesBranches,
        Databases,
        DatabasesBackups,
        DatabasesBranches,
    )

    from ._types import DatabaseCreateFields


class ProjectDatabasesBackups:
    """The scheduled backups of one database of the view's project."""

    def __init__(self, inner: DatabasesBackups) -> None:
        self._inner = inner

    def list(self, name: str) -> builtins.list[_models.Schedule]:
        """Return the backup schedules of a database.

        Args:
            name: The database name.

        Returns:
            The schedules, each capturing a `backup` snapshot.

        Example:
            >>> [schedule.name for schedule in acme.databases.backups.list("app")]
            ['app-backup']
        """
        return self._inner.list(name)

    def create(self, name: str, **fields: Unpack[_fields.DatabaseBackupCreate]) -> _models.Schedule:
        """Schedule regular backup snapshots of a database.

        Args:
            name: The database name.
            **fields: The backup fields, such as `cron` and `keep`.

        Returns:
            The backup schedule.

        Example:
            >>> acme.databases.backups.create("app", cron="0 3 * * *", keep=7).name
            'app-backup'
        """
        return self._inner.create(name, **fields)


class AsyncProjectDatabasesBackups:
    """The scheduled backups of one database, for AsyncProjectClient.

    Example:
        >>> schedule = await acme.databases.backups.create("app", cron="0 3 * * *", keep=7)
        >>> schedule.cron
        '0 3 * * *'
    """

    def __init__(self, inner: AsyncDatabasesBackups) -> None:
        self._inner = inner

    async def list(self, name: str) -> builtins.list[_models.Schedule]:
        """Return the backup schedules of a database.

        Args:
            name: The database name.

        Returns:
            The schedules, each capturing a `backup` snapshot.

        Example:
            >>> [schedule.name for schedule in await acme.databases.backups.list("app")]
            ['app-backup']
        """
        return await self._inner.list(name)

    async def create(self, name: str, **fields: Unpack[_fields.DatabaseBackupCreate]) -> _models.Schedule:
        """Schedule regular backup snapshots of a database.

        Args:
            name: The database name.
            **fields: The backup fields, such as `cron` and `keep`.

        Returns:
            The backup schedule.

        Example:
            >>> (await acme.databases.backups.create("app", cron="0 3 * * *", keep=7)).name
            'app-backup'
        """
        return await self._inner.create(name, **fields)


class ProjectDatabasesBranches:
    """The branches of one database of the view's project."""

    def __init__(self, inner: DatabasesBranches) -> None:
        self._inner = inner

    def create(
        self,
        database: str,
        **fields: Unpack[_fields.DatabaseBranchCreate],
    ) -> _models.DatabaseBranch:
        """Create a branch of a database.

        Args:
            database: The database name.
            **fields: The branch fields, such as its `name`, `from` or `snapshot`.

        Returns:
            The new branch, with its connection.

        Example:
            >>> acme.databases.branches.create("app", name="dev").name
            'dev'
        """
        return self._inner.create(database, **fields)

    def delete(self, name: str, branch: str) -> None:
        """Delete one branch of a database.

        Args:
            name: The database name.
            branch: The branch name.

        Example:
            >>> acme.databases.branches.delete("app", "dev")
        """
        self._inner.delete(name, branch)

    def rotate_password(self, name: str, branch: str) -> _models.DatabasePassword:
        """Rotate the password of one branch.

        Args:
            name: The database name.
            branch: The branch name.

        Returns:
            The branch connection with its new password.

        Example:
            >>> acme.databases.branches.rotate_password("app", "main").connection.user
            'postgres'
        """
        return self._inner.rotate_password(name, branch)


class AsyncProjectDatabasesBranches:
    """The branches of one database, for AsyncProjectClient.

    Example:
        >>> branch = await acme.databases.branches.create("app", name="dev")
        >>> branch.name
        'dev'
    """

    def __init__(self, inner: AsyncDatabasesBranches) -> None:
        self._inner = inner

    async def create(
        self,
        database: str,
        **fields: Unpack[_fields.DatabaseBranchCreate],
    ) -> _models.DatabaseBranch:
        """Create a branch of a database.

        Args:
            database: The database name.
            **fields: The branch fields, such as its `name`, `from` or `snapshot`.

        Returns:
            The new branch, with its connection.

        Example:
            >>> (await acme.databases.branches.create("app", name="dev")).name
            'dev'
        """
        return await self._inner.create(database, **fields)

    async def delete(self, name: str, branch: str) -> None:
        """Delete one branch of a database.

        Args:
            name: The database name.
            branch: The branch name.

        Example:
            >>> await acme.databases.branches.delete("app", "dev")
        """
        await self._inner.delete(name, branch)

    async def rotate_password(self, name: str, branch: str) -> _models.DatabasePassword:
        """Rotate the password of one branch.

        Args:
            name: The database name.
            branch: The branch name.

        Returns:
            The branch connection with its new password.

        Example:
            >>> (await acme.databases.branches.rotate_password("app", "main")).connection.user
            'postgres'
        """
        return await self._inner.rotate_password(name, branch)


class ProjectDatabases:
    """The Postgres databases of one project, without a `project` option."""

    def __init__(self, inner: Databases) -> None:
        self._inner = inner
        self.backups = ProjectDatabasesBackups(inner.backups)
        self.branches = ProjectDatabasesBranches(inner.branches)

    def list(self) -> builtins.list[_models.Database]:
        """Return every database of the view's project, newest first.

        Returns:
            The databases.

        Example:
            >>> [database.name for database in acme.databases.list()]
            ['app']
        """
        return self._inner.list()

    def create(self, **fields: Unpack[DatabaseCreateFields]) -> _models.DatabaseCreated:
        """Create a database with its `main` branch in the view's project.

        Args:
            **fields: The create fields, such as `name` and `size`.

        Returns:
            The created database, with the password of its connection.

        Example:
            >>> acme.databases.create(name="app").name
            'app'
        """
        return self._inner.create(**fields)

    def get(self, name: str) -> _models.Database:
        """Return one database of the view's project by name.

        Args:
            name: The database name.

        Returns:
            The database, without its connection password.

        Example:
            >>> acme.databases.get("app").branches
            ['main']
        """
        return self._inner.get(name)

    def delete(self, name: str) -> None:
        """Delete one database and every branch of it.

        Args:
            name: The database name.

        Example:
            >>> acme.databases.delete("app")
        """
        self._inner.delete(name)


class AsyncProjectDatabases:
    """The Postgres databases of one project, for AsyncProjectClient."""

    def __init__(self, inner: AsyncDatabases) -> None:
        self._inner = inner
        self.backups = AsyncProjectDatabasesBackups(inner.backups)
        self.branches = AsyncProjectDatabasesBranches(inner.branches)

    async def list(self) -> builtins.list[_models.Database]:
        """Return every database of the view's project, newest first.

        Returns:
            The databases.

        Example:
            >>> [database.name for database in await acme.databases.list()]
            ['app']
        """
        return await self._inner.list()

    async def create(self, **fields: Unpack[DatabaseCreateFields]) -> _models.DatabaseCreated:
        """Create a database with its `main` branch in the view's project.

        Args:
            **fields: The create fields, such as `name` and `size`.

        Returns:
            The created database, with the password of its connection.

        Example:
            >>> (await acme.databases.create(name="app")).name
            'app'
        """
        return await self._inner.create(**fields)

    async def get(self, name: str) -> _models.Database:
        """Return one database of the view's project by name.

        Args:
            name: The database name.

        Returns:
            The database, without its connection password.

        Example:
            >>> (await acme.databases.get("app")).branches
            ['main']
        """
        return await self._inner.get(name)

    async def delete(self, name: str) -> None:
        """Delete one database and every branch of it.

        Args:
            name: The database name.

        Example:
            >>> await acme.databases.delete("app")
        """
        await self._inner.delete(name)
