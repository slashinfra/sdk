"""The SVM handle and its capability APIs."""

from __future__ import annotations

from ._desktop import AsyncSvmBrowser, AsyncSvmDesktop, SvmBrowser, SvmDesktop
from ._files import AsyncSvmFiles, SvmFiles
from ._grants import AsyncSvmGrants, SvmGrants
from ._handle import AsyncSvm, Svm
from ._inbox import (
    AsyncSvmInbox,
    AsyncSvmInboxTelegram,
    AsyncSvmInboxTelegramUsers,
    AsyncSvmInboxWebhook,
    AsyncSvmMessages,
    SvmInbox,
    SvmInboxTelegram,
    SvmInboxTelegramUsers,
    SvmInboxWebhook,
    SvmMessages,
)
from ._jobs import AsyncJob, AsyncSvmJobs, Job, SvmJobs
from ._ports import AsyncSvmPorts, SvmPorts
from ._schedules import AsyncSvmScheduleRuns, AsyncSvmSchedules, SvmScheduleRuns, SvmSchedules
from ._services import AsyncSvmServices, SvmServices
from ._sleep import AsyncSvmSleep, SvmSleep
from ._snapshots import AsyncSvmSnapshots, SvmSnapshots
from ._terminals import (
    AsyncSvmTerminals,
    AsyncTerminal,
    SvmTerminals,
    Terminal,
    TerminalStream,
)
from ._types import (
    BrowserEndpoint,
    CursorPosition,
    DirEntry,
    ExecEvent,
    ExecExit,
    ExecOutput,
    ExecResult,
    File,
    Grant,
    JobRunResult,
    PortAccess,
    PortShare,
    Preview,
    Service,
    ServiceState,
    TerminalInfo,
    WatchEvent,
)

__all__ = [
    "AsyncJob",
    "AsyncSvm",
    "AsyncSvmBrowser",
    "AsyncSvmDesktop",
    "AsyncSvmFiles",
    "AsyncSvmGrants",
    "AsyncSvmInbox",
    "AsyncSvmInboxTelegram",
    "AsyncSvmInboxTelegramUsers",
    "AsyncSvmInboxWebhook",
    "AsyncSvmJobs",
    "AsyncSvmMessages",
    "AsyncSvmPorts",
    "AsyncSvmScheduleRuns",
    "AsyncSvmSchedules",
    "AsyncSvmServices",
    "AsyncSvmSleep",
    "AsyncSvmSnapshots",
    "AsyncSvmTerminals",
    "AsyncTerminal",
    "BrowserEndpoint",
    "CursorPosition",
    "DirEntry",
    "ExecEvent",
    "ExecExit",
    "ExecOutput",
    "ExecResult",
    "File",
    "Grant",
    "Job",
    "JobRunResult",
    "PortAccess",
    "PortShare",
    "Preview",
    "Service",
    "ServiceState",
    "Svm",
    "SvmBrowser",
    "SvmDesktop",
    "SvmFiles",
    "SvmGrants",
    "SvmInbox",
    "SvmInboxTelegram",
    "SvmInboxTelegramUsers",
    "SvmInboxWebhook",
    "SvmJobs",
    "SvmMessages",
    "SvmPorts",
    "SvmScheduleRuns",
    "SvmSchedules",
    "SvmServices",
    "SvmSleep",
    "SvmSnapshots",
    "SvmTerminals",
    "Terminal",
    "TerminalInfo",
    "TerminalStream",
    "WatchEvent",
]
