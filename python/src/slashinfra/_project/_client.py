"""The client views fixed to one project."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from slashinfra._resources._agent_sessions import AgentSessions, AsyncAgentSessions
from slashinfra._resources._commands import AsyncCommands, Commands
from slashinfra._resources._databases import AsyncDatabases, Databases
from slashinfra._resources._profiles import AsyncProfiles, Profiles
from slashinfra._resources._secrets import AsyncSecrets, Secrets
from slashinfra._resources._snapshots import AsyncSnapshots, Snapshots
from slashinfra._resources._svms import AsyncSvms, Svms
from slashinfra._resources._usage import AsyncUsageResource, UsageResource

from ._access_rules import AsyncProjectAccessRules, ProjectAccessRules
from ._agent_sessions import AsyncProjectAgentSessions, ProjectAgentSessions
from ._bound import _AsyncBound, _Bound
from ._commands import AsyncProjectCommands, ProjectCommands
from ._databases import AsyncProjectDatabases, ProjectDatabases
from ._profiles import AsyncProjectProfiles, ProjectProfiles
from ._secrets import AsyncProjectSecrets, ProjectSecrets
from ._snapshots import AsyncProjectSnapshots, ProjectSnapshots
from ._svms import AsyncProjectSvms, ProjectSvms
from ._usage import AsyncProjectUsage, ProjectUsage

if TYPE_CHECKING:
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class ProjectClient:
    """A client view fixed to one project: every request carries the project,
    and no method takes a `project` option.

    It prevents mistakes in the platform's code, not a leaked key: the key is
    still organization-wide until keys can be created by API.

    Example:
        >>> acme = si.project("acme")
        >>> vm = acme.svms.get_or_create(name="user-ada", fork_of=base)
        >>> acme.secrets.create(name="anthropic", value=value).name
        'anthropic'
    """

    def __init__(self, client: Slashinfra, project: str) -> None:
        bound = cast("Slashinfra", _Bound(client, project))
        self.svms = ProjectSvms(Svms(bound))
        self.profiles = ProjectProfiles(Profiles(bound))
        self.snapshots = ProjectSnapshots(Snapshots(bound))
        self.secrets = ProjectSecrets(Secrets(bound))
        self.databases = ProjectDatabases(Databases(bound))
        self.usage = ProjectUsage(UsageResource(bound))
        self.agent_sessions = ProjectAgentSessions(AgentSessions(bound))
        self.access_rules = ProjectAccessRules(client, project)
        self.commands = ProjectCommands(Commands(bound))


class AsyncProjectClient:
    """An async client view fixed to one project: every request carries the
    project, and no method takes a `project` option.

    It prevents mistakes in the platform's code, not a leaked key: the key is
    still organization-wide until keys can be created by API.

    Example:
        >>> acme = si.project("acme")
        >>> vm = await acme.svms.get_or_create(name="user-ada", fork_of=base)
        >>> (await acme.secrets.create(name="anthropic", value=value)).name
        'anthropic'
    """

    def __init__(self, client: AsyncSlashinfra, project: str) -> None:
        bound = cast("AsyncSlashinfra", _AsyncBound(client, project))
        self.svms = AsyncProjectSvms(AsyncSvms(bound))
        self.profiles = AsyncProjectProfiles(AsyncProfiles(bound))
        self.snapshots = AsyncProjectSnapshots(AsyncSnapshots(bound))
        self.secrets = AsyncProjectSecrets(AsyncSecrets(bound))
        self.databases = AsyncProjectDatabases(AsyncDatabases(bound))
        self.usage = AsyncProjectUsage(AsyncUsageResource(bound))
        self.agent_sessions = AsyncProjectAgentSessions(AsyncAgentSessions(bound))
        self.access_rules = AsyncProjectAccessRules(client, project)
        self.commands = AsyncProjectCommands(AsyncCommands(bound))
