"""The client views fixed to one project."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from slashinfra._async._resources import (
    AsyncAgentSessions,
    AsyncCommands,
    AsyncConnections,
    AsyncProfiles,
    AsyncSecrets,
    AsyncSnapshots,
    AsyncSvms,
    AsyncUploads,
    AsyncUsageResource,
)

from ._access_rules import AsyncProjectAccessRules
from ._agent_sessions import AsyncProjectAgentSessions
from ._bound import _AsyncBound
from ._commands import AsyncProjectCommands
from ._connections import AsyncProjectConnections
from ._profiles import AsyncProjectProfiles
from ._secrets import AsyncProjectSecrets
from ._snapshots import AsyncProjectSnapshots
from ._svms import AsyncProjectSvms
from ._uploads import AsyncProjectUploads
from ._usage import AsyncProjectUsage

if TYPE_CHECKING:
    from slashinfra._async._client import AsyncSlashinfra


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

    svms: AsyncProjectSvms
    profiles: AsyncProjectProfiles
    connections: AsyncProjectConnections
    snapshots: AsyncProjectSnapshots
    uploads: AsyncProjectUploads
    secrets: AsyncProjectSecrets
    usage: AsyncProjectUsage
    agent_sessions: AsyncProjectAgentSessions
    access_rules: AsyncProjectAccessRules
    commands: AsyncProjectCommands

    def __init__(self, client: AsyncSlashinfra, project: str) -> None:
        bound = cast("AsyncSlashinfra", _AsyncBound(client, project))
        self.svms = cast("AsyncProjectSvms", AsyncSvms(bound))
        self.profiles = cast("AsyncProjectProfiles", AsyncProfiles(bound))
        self.connections = cast("AsyncProjectConnections", AsyncConnections(bound))
        self.snapshots = cast("AsyncProjectSnapshots", AsyncSnapshots(bound))
        self.uploads = cast("AsyncProjectUploads", AsyncUploads(bound))
        self.secrets = cast("AsyncProjectSecrets", AsyncSecrets(bound))
        self.usage = cast("AsyncProjectUsage", AsyncUsageResource(bound))
        self.agent_sessions = cast("AsyncProjectAgentSessions", AsyncAgentSessions(bound))
        self.access_rules = AsyncProjectAccessRules(client, project)
        self.commands = cast("AsyncProjectCommands", AsyncCommands(bound))
