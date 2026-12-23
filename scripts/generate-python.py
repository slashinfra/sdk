"""Generate the Python sync client and copy the shared SDK descriptors."""

from __future__ import annotations

import shutil
from pathlib import Path

import unasync

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "python" / "src" / "slashinfra"
GENERATED = PACKAGE / "_generated"
ASYNC = PACKAGE / "_async"
SYNC = PACKAGE / "_sync"

REPLACEMENTS = {
    "AbstractAsyncContextManager": "AbstractContextManager",
    "AsyncClient": "Client",
    "AsyncLock": "Lock",
    "AsyncSend": "Send",
    "AsyncSleep": "sleep",
    "AsyncTokenFor": "TokenFor",
    "aclose": "close",
    "aread": "read",
    "async_authorized_spec": "authorized_spec",
    "_acollect_exec": "_collect_exec",
    "_acreate_upload": "_create_upload",
    "_acreated_svm": "_created_svm",
    "_aexec_events": "_exec_events",
    "_aget_svm": "_get_svm",
    "_aput_upload": "_put_upload",
    "_asource_fields": "_source_fields",
    "_await_created": "_wait_created",
    "_awatch_events": "_watch_events",
    "AsyncAgentRun": "AgentRun",
    "AsyncSvmAgents": "SvmAgents",
    "_AsyncAgentSource": "_AgentSource",
    "AsyncAuth": "Auth",
    "AsyncSlashinfra": "Slashinfra",
    "_AsyncTransport": "_Transport",
    "AsyncSvm": "Svm",
    "_AsyncGrantTransport": "_GrantTransport",
    "AsyncMailbox": "Mailbox",
    "AsyncProjectAccessRules": "ProjectAccessRules",
    "AsyncProjectAgentSessions": "ProjectAgentSessions",
    "_AsyncBound": "_Bound",
    "AsyncProjectClient": "ProjectClient",
    "AsyncProjectCommands": "ProjectCommands",
    "AsyncProjectConnections": "ProjectConnections",
    "AsyncProjectProfiles": "ProjectProfiles",
    "AsyncProjectSecrets": "ProjectSecrets",
    "AsyncProjectSnapshots": "ProjectSnapshots",
    "AsyncProjectSvms": "ProjectSvms",
    "AsyncProjectUploads": "ProjectUploads",
    "AsyncProjectUsage": "ProjectUsage",
    "AsyncAgentSessions": "AgentSessions",
    "AsyncAudit": "Audit",
    "AsyncCommands": "Commands",
    "AsyncConnections": "Connections",
    "AsyncKeys": "Keys",
    "AsyncMcpConnections": "McpConnections",
    "AsyncProfiles": "Profiles",
    "AsyncProjects": "Projects",
    "AsyncProjectsAccessRules": "ProjectsAccessRules",
    "AsyncSecrets": "Secrets",
    "AsyncSecretsPresets": "SecretsPresets",
    "AsyncSelfMessages": "SelfMessages",
    "AsyncSelfResource": "SelfResource",
    "AsyncSessions": "Sessions",
    "AsyncSnapshots": "Snapshots",
    "AsyncSshKeys": "SshKeys",
    "AsyncSvms": "Svms",
    "AsyncToolsets": "Toolsets",
    "AsyncUploads": "Uploads",
    "AsyncUsageResource": "UsageResource",
    "_AsyncSvmBase": "_SvmBase",
    "AsyncSvmDesktop": "SvmDesktop",
    "AsyncSvmBrowser": "SvmBrowser",
    "AsyncSvmFiles": "SvmFiles",
    "AsyncSvmGrants": "SvmGrants",
    "AsyncSvmInboxTelegramUsers": "SvmInboxTelegramUsers",
    "AsyncSvmInboxTelegram": "SvmInboxTelegram",
    "AsyncSvmInboxWebhook": "SvmInboxWebhook",
    "AsyncSvmInbox": "SvmInbox",
    "AsyncSvmMessages": "SvmMessages",
    "AsyncSvmJobs": "SvmJobs",
    "AsyncJob": "Job",
    "AsyncSvmPorts": "SvmPorts",
    "AsyncSvmScheduleRuns": "SvmScheduleRuns",
    "AsyncSvmSchedules": "SvmSchedules",
    "AsyncSvmServices": "SvmServices",
    "AsyncSvmConnections": "SvmConnections",
    "AsyncSvmSleep": "SvmSleep",
    "AsyncSvmSnapshots": "SvmSnapshots",
    "AsyncTerminal": "Terminal",
    "AsyncSvmTerminals": "SvmTerminals",
    "_async": "_sync",
    "aiter_bytes": "iter_bytes",
    "AsyncAwaitIfNeeded": "await_if_needed",
    "anext": "next",
    "AsyncUploadStream": "UploadStream",
}


def main() -> None:
    GENERATED.mkdir(parents=True, exist_ok=True)
    for name in ("sdk.json", "guest-programs.json"):
        shutil.copyfile(ROOT / "spec" / name, GENERATED / name)
    if SYNC.exists():
        shutil.rmtree(SYNC)
    files = sorted(str(path) for path in ASYNC.rglob("*.py"))
    unasync.unasync_files(
        files,
        [
            unasync.Rule("/_async/", "/_sync/", additional_replacements=REPLACEMENTS),
            # The terminal stream is async only, so the sync terminals keep `attach` private.
            unasync.Rule(
                "/_async/_svm/_terminals.py",
                "/_sync/_svm/_terminals.py",
                additional_replacements=REPLACEMENTS | {"attach": "_attach"},
            ),
        ],
    )


if __name__ == "__main__":
    main()
