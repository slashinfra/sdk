"""API resources: SVMs, projects, profiles, snapshots, secrets, SSH keys and usage."""

from __future__ import annotations

from ._agent_sessions import AgentSessions, AsyncAgentSessions
from ._audit import AsyncAudit, Audit
from ._commands import AsyncCommands, Commands
from ._connections import AsyncConnections, Connections
from ._keys import AsyncKeys, Keys
from ._mcp_connections import AsyncMcpConnections, McpConnections
from ._profiles import AsyncProfiles, Profiles
from ._projects import AsyncProjects, AsyncProjectsAccessRules, Projects, ProjectsAccessRules
from ._secrets import AsyncSecrets, AsyncSecretsPresets, Secrets, SecretsPresets
from ._self import AsyncSelfMessages, AsyncSelfResource, SelfMessages, SelfResource
from ._sessions import AsyncSessions, Sessions
from ._snapshots import AsyncSnapshots, Snapshots
from ._ssh_keys import AsyncSshKeys, SshKeys
from ._svms import AsyncSvms, Svms
from ._toolsets import AsyncToolsets, Toolsets
from ._uploads import AsyncUploads, Uploads
from ._usage import AsyncUsageResource, UsageResource

__all__ = [
    "AgentSessions",
    "AsyncAgentSessions",
    "AsyncAudit",
    "AsyncCommands",
    "AsyncConnections",
    "AsyncKeys",
    "AsyncMcpConnections",
    "AsyncProfiles",
    "AsyncProjects",
    "AsyncProjectsAccessRules",
    "AsyncSecrets",
    "AsyncSecretsPresets",
    "AsyncSelfMessages",
    "AsyncSelfResource",
    "AsyncSessions",
    "AsyncSnapshots",
    "AsyncSshKeys",
    "AsyncSvms",
    "AsyncToolsets",
    "AsyncUploads",
    "AsyncUsageResource",
    "Audit",
    "Commands",
    "Connections",
    "Keys",
    "McpConnections",
    "Profiles",
    "Projects",
    "ProjectsAccessRules",
    "Secrets",
    "SecretsPresets",
    "SelfMessages",
    "SelfResource",
    "Sessions",
    "Snapshots",
    "SshKeys",
    "Svms",
    "Toolsets",
    "Uploads",
    "UsageResource",
]
