export { ProjectClient, Slashinfra, type SlashinfraOptions } from "./api/index.js";
export type { RequestMethod, RequestOptions, RequestPath, RequestResult } from "./api/index.js";
export type {
  AccessRule,
  AccessRuleSet,
  AccessRules,
  AccessRulesSet,
  Project,
  ProjectCreate,
  ProjectUpdate,
} from "./api/projects.js";
export type { Profile, ProfileCreate, ProfileUpdate } from "./api/profiles.js";
export type {
  ArchiveInput,
  SnapshotCreateFromSourceOptions,
  SnapshotUpdate,
} from "./api/snapshots.js";
export type { UploadCreate, UploadCreated } from "./api/uploads.js";
export type {
  Secret,
  SecretCreate,
  SecretPreset,
  SecretPresetRule,
  SecretReplace,
  SecretUpdate,
} from "./api/secrets.js";
export type { SshKey, SshKeyCreate } from "./api/ssh-keys.js";
export type { Usage } from "./api/usage.js";
export type { AgentSession, AgentSessionList } from "./api/agent-sessions.js";
export type { AuditActor, AuditActors, AuditEntry, AuditPage } from "./api/audit.js";
export type {
  CommandExecOptions,
  CommandExecResult,
  CommandExecResults,
  CommandFailure,
  CommandReadFileOptions,
  CommandReadFileResult,
  CommandStartJobResult,
  CommandStartJobsOptions,
  CommandStartJobsResults,
  CommandStopJobResult,
  CommandStopJobsOptions,
  CommandStopJobsResults,
  CommandWaitJobResult,
  CommandWaitJobsOptions,
  CommandWaitJobsResults,
  CommandWriteFileResult,
  CommandWriteFilesOptions,
  CommandWriteFilesResults,
} from "./api/commands.js";
export type {
  Connection,
  ConnectionApiKeySendAs,
  ConnectionAttachAnswer,
  ConnectionAttachment,
  ConnectionAttachmentBody,
  ConnectionAttachmentFailure,
  ConnectionAttachmentTarget,
  ConnectionAuthorization,
  ConnectionCreate,
  ConnectionCreateAnswer,
  ConnectionDetail,
  ConnectionDetachAnswer,
  ConnectionFinish,
  ConnectionFinishAnswer,
  ConnectionFinishBody,
  ConnectionFinishPreview,
  ConnectionProvider,
  ConnectionReconnected,
  ConnectionTailscaleAuthorization,
  ConnectionUpdate,
  ConnectionRepositoryList,
  ConnectionUses,
} from "./api/connections.js";
export type { KeyWhoami, PersonWhoami, SvmWhoami, Whoami } from "./api/keys.js";
export type {
  McpConnection,
  McpConnectionSave,
  McpConnectionSaveOptions,
} from "./api/mcp-connections.js";
export type { Session } from "./api/sessions.js";
export { PERMISSIONS, type Permission } from "./permissions.js";
export type {
  Message,
  MessageAttachment,
  MessageList,
  MessageReply,
  MessageSummary,
  SvmDetail,
} from "./api/self.js";
export type { Toolset, ToolsetList } from "./api/toolsets.js";
export {
  AuthenticationError,
  ConflictError,
  ConnectionFailedError,
  NotFoundError,
  PermissionDeniedError,
  PreconditionFailedError,
  RateLimitError,
  SlashinfraError,
  SnapshotFailedError,
  TimeoutError,
  type SlashinfraErrorOptions,
} from "./errors.js";
export { WebhookSignatureError, verifyWebhook } from "./webhooks.js";
export { Svm } from "./svm/index.js";
export type {
  ActivityEvent,
  ActivityHost,
  ActivityItem,
  ActivityPage,
  SvmCreate,
  SvmCreateOptions,
  SvmData,
  SvmGetOrCreateOptions,
  SvmListOptions,
  SvmAppliedProfile,
  SvmUpdate,
} from "./svm/index.js";
export { Job } from "./svm/jobs.js";
export type {
  AgentEvent,
  AgentName,
  AgentRunOptions,
  AgentRunResult,
  AgentSessionInfo,
  AgentState,
} from "./svm/agents.js";
export type {
  BrowserConnectOptions,
  CursorPosition,
  DesktopClickOptions,
  DesktopScrollOptions,
  DesktopStartOptions,
} from "./svm/desktop.js";
export type { Grant, GrantCreate, GrantOptions } from "./svm/grants.js";
export type {
  Inbox,
  InboxIssued,
  InboxSet,
  MessageSend,
  MessageSent,
  TelegramConnect,
  TelegramConnected,
  TelegramPairCode,
  TelegramStatus,
  TelegramUsersSet,
} from "./svm/inbox.js";
export type {
  Port,
  PortAccess,
  PortLink,
  PortOpenOptions,
  PortPresignOptions,
  PortShare,
  PortShareOptions,
  Preview,
} from "./svm/ports.js";
export type {
  Schedule,
  ScheduleCreate,
  ScheduleRun,
  ScheduleRunStarted,
  ScheduleUpdate,
} from "./svm/schedules.js";
export type { Service, ServiceAddOptions, ServiceState } from "./svm/services.js";
export type { Sleep, SleepSet } from "./svm/sleep.js";
export type {
  Snapshot,
  SnapshotCreate,
  SnapshotCreated,
  SnapshotCreateOptions,
} from "./svm/snapshots.js";
export type {
  TerminalCreateOptions,
  TerminalInfo,
  TerminalState,
  TerminalStream,
  TerminalWaitOptions,
} from "./svm/terminals.js";
export type {
  Exec,
  ExecEvent,
  ExecOptions,
  ExecResult,
  ExecStdin,
  FileEntry,
  FileHandle,
  FileWriteOptions,
  JobInfo,
  JobRunOptions,
  JobRunResult,
  JobStartOptions,
  JobState,
  JobWaitOptions,
  JobWaitResult,
  WatchEvent,
} from "./svm/types.js";
