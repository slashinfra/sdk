"""The SVM handle and its capability APIs."""

from __future__ import annotations

from slashinfra._svm_stream import TerminalStream
from slashinfra._svm_types import (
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

from ._connections import AsyncSvmConnections
from ._desktop import AsyncSvmBrowser, AsyncSvmDesktop
from ._files import AsyncSvmFiles
from ._grants import AsyncSvmGrants
from ._handle import AsyncSvm
from ._inbox import (
    AsyncSvmInbox,
    AsyncSvmInboxTelegram,
    AsyncSvmInboxTelegramUsers,
    AsyncSvmInboxWebhook,
    AsyncSvmMessages,
)
from ._jobs import AsyncJob, AsyncSvmJobs
from ._ports import AsyncSvmPorts
from ._schedules import AsyncSvmScheduleRuns, AsyncSvmSchedules
from ._services import AsyncSvmServices
from ._sleep import AsyncSvmSleep
from ._snapshots import AsyncSvmSnapshots
from ._terminals import AsyncSvmTerminals, AsyncTerminal

__all__ = [
    "AsyncJob",
    "AsyncSvm",
    "AsyncSvmBrowser",
    "AsyncSvmConnections",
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
    "JobRunResult",
    "PortAccess",
    "PortShare",
    "Preview",
    "Service",
    "ServiceState",
    "TerminalInfo",
    "TerminalStream",
    "WatchEvent",
]
