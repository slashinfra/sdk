import { components, paths } from "./generated/api.js";
import { Browser as Browser$1 } from "playwright-core";
interface OAuthToken {
  accessToken: string;
  expiresAtMs: number;
}
interface AuthOptions {
  apiKey: string | undefined;
  baseUrl: string;
  fetch: typeof fetch;
}
declare class Auth {
  #private;
  constructor(options: AuthOptions);
  authorization(): Promise<string>;
  apiToken(): Promise<string>;
  hostToken(origin: string): Promise<string>;
  invalidateApi(): void;
  invalidateHost(origin: string): void;
  exchange(resource: string, authorizationDetails: readonly unknown[] | undefined, ttlS?: number, signal?: AbortSignal): Promise<OAuthToken>;
  revoke(token: string, signal?: AbortSignal): Promise<void>;
}
type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
type QueryValue = string | number | boolean | null | undefined | readonly (string | number | boolean)[];
type Query = Record<string, QueryValue>;
interface SendOptions {
  retry: boolean;
  signal: AbortSignal | undefined;
  timeoutMs?: number | undefined;
  reauthorize?: (() => Promise<RequestInit>) | undefined;
  invalidateAuth?: (() => void) | undefined;
}
interface LocalDirectories {
  tar(path: string): Promise<Uint8Array>;
  extract(path: string, data: Uint8Array): Promise<void>;
}
interface SvmTransport {
  origin: string;
  headers: Record<string, string>;
  authorize?: (() => Promise<Record<string, string>>) | undefined;
  invalidate?: (() => void) | undefined;
  fetch: typeof fetch;
  maxRetries: number;
  local?: LocalDirectories | undefined;
}
declare class SvmClient {
  readonly origin: string;
  readonly headers: Record<string, string>;
  readonly maxRetries: number;
  readonly transport: typeof fetch;
  readonly authorize: (() => Promise<Record<string, string>>) | undefined;
  readonly invalidate: (() => void) | undefined;
  readonly local: LocalDirectories | undefined;
  constructor(options: SvmTransport);
  url(path: string, query?: Query): string;
  send(url: string, init: RequestInit, options: SendOptions): Promise<Response>;
}
interface HttpClientOptions {
  apiKey: string | undefined;
  baseUrl: string;
  project: string | undefined;
  fetch: typeof fetch;
  timeoutMs: number;
  maxRetries: number;
}
interface ApiRequestOptions {
  query?: Query;
  body?: unknown;
  headers?: Record<string, string>;
  retry?: boolean;
  signal?: AbortSignal;
}
declare class HttpClient {
  readonly apiKey: string | undefined;
  readonly baseUrl: string;
  readonly project: string | undefined;
  readonly timeoutMs: number;
  readonly maxRetries: number;
  readonly transport: typeof fetch;
  readonly auth: Auth;
  constructor(options: HttpClientOptions);
  call<T>(method: HttpMethod, path: string, options?: ApiRequestOptions): Promise<T>;
  callBytes(method: HttpMethod, path: string, options?: ApiRequestOptions): Promise<Uint8Array>;
  private request;
  svm(origin: string): SvmClient;
  send(url: string, init: RequestInit, options: SendOptions): Promise<Response>;
}
/**
 * The projects of the organization.
 *
 * @example
 * const project = await si.projects.create({ name: "staging" });
 */
declare class Projects {
  #private;
  /** The access rules of each project. */
  readonly accessRules: ProjectAccessRules;
  /**
   * @internal
   */
  constructor(client: HttpClient);
  /**
   * List the projects.
   *
   * @example
   * for (const project of await si.projects.list()) console.log(project.name);
   */
  list(options?: {
    signal?: AbortSignal;
  }): Promise<Project[]>;
  /**
   * Get a project by its id or name.
   *
   * @example
   * const project = await si.projects.get("staging");
   */
  get(ref: string, options?: {
    signal?: AbortSignal;
  }): Promise<Project>;
  /**
   * Create a project.
   *
   * @example
   * const project = await si.projects.create({ name: "staging" });
   */
  create(body: ProjectCreate, options?: {
    signal?: AbortSignal;
  }): Promise<Project>;
  /**
   * Rename a project.
   *
   * @example
   * await si.projects.update("staging", { name: "production" });
   */
  update(ref: string, body: ProjectUpdate, options?: {
    signal?: AbortSignal;
  }): Promise<Project>;
  /**
   * Delete a project.
   *
   * @example
   * await si.projects.delete("staging");
   */
  delete(ref: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
}
/**
 * The access rules of one project.
 *
 * @example
 * const rules = await si.projects.accessRules.get("staging");
 * console.log(rules.rules.length);
 */
declare class ProjectAccessRules {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient);
  /**
   * Get the access rules of a project.
   *
   * @example
   * const rules = await si.projects.accessRules.get("staging");
   * console.log(rules.rules[0]?.permissions);
   */
  get(ref: string, options?: {
    signal?: AbortSignal;
  }): Promise<AccessRules>;
  /**
   * Replace the access rules of a project whole.
   *
   * @example
   * await si.projects.accessRules.set("staging", {
   *   rules: [{ from: { role: "worker" }, to: {}, permissions: ["svms:read"] }],
   * });
   */
  set(ref: string, body: AccessRulesSet, options?: {
    signal?: AbortSignal;
  }): Promise<AccessRules>;
  /**
   * Create or replace one access rule of a project; another `name` in the rule renames it.
   *
   * @example
   * await si.projects.accessRules.put("staging", "ci", { from: { role: "ci" }, permissions: ["usage:read"] });
   */
  put(ref: string, name: string, rule: AccessRuleSet, options?: {
    signal?: AbortSignal;
  }): Promise<AccessRule>;
  /**
   * Delete one access rule of a project.
   *
   * @example
   * await si.projects.accessRules.delete("staging", "workers");
   */
  delete(ref: string, name: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
}
/**
 * The access rules of a {@link ProjectClient}'s project.
 *
 * @example
 * const rules = await acme.accessRules.get();
 * await acme.accessRules.set([{ from: { role: "worker" }, to: {}, permissions: ["svms:read"] }]);
 */
interface BoundAccessRules {
  /** Get the access rules of the view's project. */
  get(options?: {
    signal?: AbortSignal;
  }): Promise<AccessRules>;
  /** Replace the access rules of the view's project whole. */
  set(rules: AccessRulesSet["rules"], options?: {
    signal?: AbortSignal;
  }): Promise<AccessRules>;
  /** Create or replace one access rule of the view's project; another `name` in the rule renames it. */
  put(name: string, rule: AccessRuleSet, options?: {
    signal?: AbortSignal;
  }): Promise<AccessRule>;
  /** Delete one access rule of the view's project. */
  delete(name: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
}
/**
 * A project of the organization.
 *
 * @example
 * const project = await si.projects.create({ name: "staging" });
 */
type Project = components["schemas"]["Project"];
/**
 * The settings of `projects.create`.
 *
 * @example
 * await si.projects.create({ name: "staging" });
 */
type ProjectCreate = components["schemas"]["ProjectCreate"];
/**
 * The settings of `projects.update`.
 *
 * @example
 * await si.projects.update("staging", { name: "production" });
 */
type ProjectUpdate = components["schemas"]["ProjectUpdate"];
/**
 * One access rule of a project: callers that match `from` hold `permissions` on targets that match `to`.
 *
 * @example
 * const rule: AccessRule | undefined = (await si.projects.accessRules.get("staging")).rules[0];
 */
type AccessRule = components["schemas"]["AccessRule"];
/**
 * One access rule to store; `to` is required when a permission acts on SVMs.
 *
 * @example
 * const rule: AccessRuleSet = { from: { role: "worker" }, to: {}, permissions: ["svms:read"] };
 */
type AccessRuleSet = components["schemas"]["AccessRuleSet"];
/**
 * The access rules of a project.
 *
 * @example
 * const rules = await si.projects.accessRules.get("staging");
 * console.log(rules.rules.length);
 */
type AccessRules = components["schemas"]["AccessRules"];
/**
 * The body of `projects.accessRules.set`, replacing the stored rules whole.
 *
 * @example
 * await si.projects.accessRules.set("staging", { rules: [{ from: {}, to: {}, permissions: ["svms:read"] }] });
 */
type AccessRulesSet = components["schemas"]["AccessRulesSet"];
/**
 * The profiles of the client's project.
 *
 * @example
 * const profile = await si.profiles.create({ name: "dev", memory_mib: 4096 });
 */
declare class Profiles {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient, project?: string);
  /**
   * List the profiles.
   *
   * @example
   * for (const profile of await si.profiles.list()) console.log(profile.name);
   */
  list(options?: {
    signal?: AbortSignal;
  }): Promise<Profile[]>;
  /**
   * Get a profile by its id or name.
   *
   * @example
   * const profile = await si.profiles.get("dev");
   */
  get(ref: string, options?: {
    signal?: AbortSignal;
  }): Promise<Profile>;
  /**
   * Create a profile.
   *
   * @example
   * const profile = await si.profiles.create({ name: "dev", memory_mib: 4096 });
   */
  create(body: ProfileCreate, options?: {
    signal?: AbortSignal;
  }): Promise<Profile>;
  /**
   * Change a profile.
   *
   * @example
   * await si.profiles.update("dev", { concurrency: 32 });
   */
  update(ref: string, body: ProfileUpdate, options?: {
    signal?: AbortSignal;
  }): Promise<Profile>;
  /**
   * Delete a profile.
   *
   * @example
   * await si.profiles.delete("dev");
   */
  delete(ref: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
}
/**
 * A reusable SVM profile.
 *
 * @example
 * const profile = await si.profiles.get("dev");
 */
type Profile = components["schemas"]["Profile"];
/**
 * The settings of `profiles.create`.
 *
 * @example
 * await si.profiles.create({ name: "dev", memory_mib: 4096 });
 */
type ProfileCreate = Omit<components["schemas"]["ProfileCreate"], "github">;
/**
 * The settings of `profiles.update`.
 *
 * @example
 * await si.profiles.update("dev", { concurrency: 32 });
 */
type ProfileUpdate = Omit<components["schemas"]["ProfileUpdate"], "github">;
/**
 * The secrets of the client's project.
 *
 * @example
 * const secret = await si.secrets.create({ name: "openai", value: "sk-..." });
 */
declare class Secrets {
  #private;
  /** The shared catalog of secret injection presets. */
  readonly presets: SecretsPresets;
  /**
   * @internal
   */
  constructor(client: HttpClient, project?: string);
  /**
   * List the secrets. Their values are never returned.
   *
   * @example
   * for (const secret of await si.secrets.list()) console.log(secret.name);
   */
  list(options?: {
    signal?: AbortSignal;
  }): Promise<Secret[]>;
  /**
   * Create a secret.
   *
   * @example
   * const secret = await si.secrets.create({ name: "openai", value: "sk-..." });
   */
  create(body: SecretCreate, options?: {
    signal?: AbortSignal;
  }): Promise<Secret>;
  /**
   * Change the description of a secret.
   *
   * @example
   * await si.secrets.update("openai", { description: "production key" });
   */
  update(ref: string, body: SecretUpdate, options?: {
    signal?: AbortSignal;
  }): Promise<Secret>;
  /**
   * Replace the value of a secret.
   *
   * @example
   * await si.secrets.replace("openai", { value: "sk-..." });
   */
  replace(ref: string, body: SecretReplace, options?: {
    signal?: AbortSignal;
  }): Promise<Secret>;
  /**
   * Delete a secret.
   *
   * @example
   * await si.secrets.delete("openai");
   */
  delete(ref: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
}
/**
 * The shared catalog of secret injection presets.
 *
 * @example
 * const presets = await si.secrets.presets.list();
 * console.log(presets[0]?.service);
 */
declare class SecretsPresets {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient);
  /**
   * List the secret injection presets, in display order.
   *
   * @example
   * for (const preset of await si.secrets.presets.list()) console.log(preset.service);
   */
  list(options?: {
    signal?: AbortSignal;
  }): Promise<SecretPreset[]>;
}
/**
 * The secrets of a {@link ProjectClient}'s project; the preset catalog is not
 * part of the view.
 *
 * @example
 * const secret = await acme.secrets.create({ name: "openai", value: "sk-..." });
 */
type BoundSecrets = Omit<Secrets, "presets" | "create"> & {
  /** Create a secret in the view's project. */
  create(body: Omit<SecretCreate, "project">, options?: {
    signal?: AbortSignal;
  }): Promise<Secret>;
};
/**
 * A secret of the organization. Its value is never returned.
 *
 * @example
 * const secret = await si.secrets.create({ name: "openai", value: "sk-..." });
 */
type Secret = components["schemas"]["Secret"];
/**
 * The settings of `secrets.create`.
 *
 * @example
 * await si.secrets.create({ name: "openai", value: "sk-..." });
 */
type SecretCreate = components["schemas"]["SecretCreate"];
/**
 * The settings of `secrets.update`.
 *
 * @example
 * await si.secrets.update("openai", { description: "production key" });
 */
type SecretUpdate = components["schemas"]["SecretUpdate"];
/**
 * The settings of `secrets.replace`.
 *
 * @example
 * await si.secrets.replace("openai", { value: "sk-..." });
 */
type SecretReplace = components["schemas"]["SecretReplace"];
/**
 * One prepared secret injection of the preset catalog.
 *
 * @example
 * const presets = await si.secrets.presets.list();
 * console.log(presets[0]?.service);
 */
type SecretPreset = components["schemas"]["SecretPreset"];
/**
 * One rule of a secret injection preset.
 *
 * @example
 * const presets = await si.secrets.presets.list();
 * console.log(presets[0]?.rules[0]?.domain);
 */
type SecretPresetRule = components["schemas"]["SecretPresetRule"];
/**
 * The SSH keys of the organization.
 *
 * @example
 * const key = await si.sshKeys.create({ public_key: "ssh-ed25519 AAAA..." });
 */
declare class SshKeys {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient);
  /**
   * List the SSH keys.
   *
   * @example
   * for (const key of await si.sshKeys.list()) console.log(key.fingerprint);
   */
  list(options?: {
    signal?: AbortSignal;
  }): Promise<SshKey[]>;
  /**
   * Add an SSH public key.
   *
   * @example
   * const key = await si.sshKeys.create({ public_key: "ssh-ed25519 AAAA..." });
   */
  create(body: SshKeyCreate, options?: {
    signal?: AbortSignal;
  }): Promise<SshKey>;
  /**
   * Delete an SSH key.
   *
   * @example
   * await si.sshKeys.delete("k5x2m8q1z0");
   */
  delete(id: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
}
/**
 * An SSH public key of the organization.
 *
 * @example
 * const keys = await si.sshKeys.list();
 */
type SshKey = components["schemas"]["SshKey"];
/**
 * The settings of `sshKeys.create`.
 *
 * @example
 * await si.sshKeys.create({ public_key: "ssh-ed25519 AAAA..." });
 */
type SshKeyCreate = components["schemas"]["SshKeyCreate"];
/**
 * The agent sessions of the organization.
 *
 * @example
 * const sessions = await si.agentSessions.list();
 * console.log(sessions.sessions[0]?.agent);
 */
declare class AgentSessions {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient, project?: string);
  /**
   * List the agent sessions, newest change first.
   *
   * @example
   * const sessions = await si.agentSessions.list({ project: "staging" });
   * console.log(sessions.sessions.length);
   */
  list(options?: {
    project?: string;
    seen?: string;
    signal?: AbortSignal;
  }): Promise<AgentSessionList>;
  /**
   * Delete one agent session record.
   *
   * @example
   * await si.agentSessions.delete("01JCK3AAAAAAAAAAAAAAAAAAAA");
   */
  delete(id: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
}
/**
 * One agent session record of an SVM.
 *
 * @example
 * const sessions = await si.agentSessions.list();
 * console.log(sessions.sessions[0]?.agent);
 */
type AgentSession = components["schemas"]["AgentSession"];
/**
 * The agent sessions returned by `agentSessions.list`.
 *
 * @example
 * const sessions = await si.agentSessions.list();
 * console.log(sessions.sessions.length);
 */
type AgentSessionList = components["schemas"]["AgentSessionList"];
/**
 * The audit log of the organization.
 *
 * @example
 * const page = await si.audit.list({ action: "svm.create" });
 * console.log(page.entries.length);
 */
declare class Audit {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient);
  /**
   * Return one page of the audit log, newest first.
   *
   * @example
   * const page = await si.audit.list({ limit: 50 });
   * console.log(page.next_cursor);
   */
  list(options?: {
    limit?: number;
    cursor?: string;
    action?: string;
    resource?: string;
    actor?: string;
    from?: number;
    to?: number;
    signal?: AbortSignal;
  }): Promise<AuditPage>;
  /**
   * Return every actor of the organization's audit rows.
   *
   * @example
   * const { actors } = await si.audit.actors();
   * console.log(actors[0]?.name);
   */
  actors(options?: {
    signal?: AbortSignal;
  }): Promise<AuditActors>;
}
/**
 * One actor of the audit log, with its kind and display name.
 *
 * @example
 * const { actors } = await si.audit.actors();
 * console.log(actors[0]?.actor);
 */
type AuditActor = components["schemas"]["AuditActor"];
/**
 * The actors of the audit log of the organization.
 *
 * @example
 * const { actors } = await si.audit.actors();
 * console.log(actors.length);
 */
type AuditActors = components["schemas"]["AuditActors"];
/**
 * One entry of the audit log.
 *
 * @example
 * const page = await si.audit.list();
 * console.log(page.entries[0]?.action);
 */
type AuditEntry = components["schemas"]["AuditEntry"];
/**
 * One page of the audit log and its next cursor.
 *
 * @example
 * const page = await si.audit.list({ limit: 50 });
 * console.log(page.next_cursor);
 */
type AuditPage = components["schemas"]["AuditPage"];
type CommandExecSchema = components["schemas"]["CommandExec"];
type CommandStartJobsSchema = components["schemas"]["CommandStartJobs"];
type CommandWaitJobsSchema = components["schemas"]["CommandWaitJobs"];
type CommandStopJobsSchema = components["schemas"]["CommandStopJobs"];
type CommandReadFileSchema = components["schemas"]["CommandReadFile"];
type CommandWriteFilesSchema = components["schemas"]["CommandWriteFiles"];
/**
 * Commands, jobs and files across SVMs.
 *
 * @example
 * const { results } = await si.commands.exec({ svms: ["build-1"], script: "uname -a" });
 * console.log(results[0]?.stdout);
 */
declare class Commands {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient, project?: string);
  /**
   * Run one shell script in 1 to 100 SVMs, each with its own result.
   *
   * @example
   * const { results } = await si.commands.exec({
   *   svms: ["build-1"],
   *   script: "echo hi",
   *   timeout: 5,
   * });
   * console.log(results[0]?.exit_code);
   */
  exec(options: CommandExecOptions): Promise<CommandExecResults>;
  /**
   * Start one shell script as a background job in 1 to 100 SVMs.
   *
   * @example
   * const { results } = await si.commands.startJobs({
   *   svms: ["build-1"],
   *   script: "make test",
   * });
   * console.log(results[0]?.job);
   */
  startJobs(options: CommandStartJobsOptions): Promise<CommandStartJobsResults>;
  /**
   * Wait for 1 to 100 jobs until every job ended or the timeout passed.
   *
   * @example
   * const { results } = await si.commands.waitJobs({
   *   jobs: [{ svm: "build-1", job: 1 }],
   *   timeout: 0,
   * });
   * console.log(results[0]?.state);
   */
  waitJobs(options: CommandWaitJobsOptions): Promise<CommandWaitJobsResults>;
  /**
   * Stop 1 to 100 jobs and every process they started.
   *
   * @example
   * const { results } = await si.commands.stopJobs({
   *   jobs: [{ svm: "build-1", job: 1 }],
   * });
   * console.log(results[0]?.stopped);
   */
  stopJobs(options: CommandStopJobsOptions): Promise<CommandStopJobsResults>;
  /**
   * Read one file of an SVM from its start, at most 512 KiB.
   *
   * @example
   * const file = await si.commands.readFile({
   *   svm: "build-1",
   *   path: "/home/user/notes.txt",
   * });
   * console.log(file.content);
   */
  readFile(options: CommandReadFileOptions): Promise<CommandReadFileResult>;
  /**
   * Write one file to 1 to 100 SVMs, replacing an existing file.
   *
   * @example
   * const { results } = await si.commands.writeFiles({
   *   svms: ["build-1"],
   *   path: "/home/user/notes.txt",
   *   content: "hello",
   * });
   * console.log(results[0]?.size);
   */
  writeFiles(options: CommandWriteFilesOptions): Promise<CommandWriteFilesResults>;
}
/**
 * Commands, jobs and files across SVMs of a {@link ProjectClient}'s project.
 *
 * @example
 * const { results } = await acme.commands.exec({ svms: ["build-1"], script: "uname -a" });
 * console.log(results[0]?.stdout);
 */
interface ProjectCommands {
  /** Run one shell script in 1 to 100 SVMs, each with its own result. */
  exec(options: Omit<CommandExecOptions, "project">): Promise<CommandExecResults>;
  /** Start one shell script as a background job in 1 to 100 SVMs. */
  startJobs(options: Omit<CommandStartJobsOptions, "project">): Promise<CommandStartJobsResults>;
  /** Wait for 1 to 100 jobs until every job ended or the timeout passed. */
  waitJobs(options: Omit<CommandWaitJobsOptions, "project">): Promise<CommandWaitJobsResults>;
  /** Stop 1 to 100 jobs and every process they started. */
  stopJobs(options: Omit<CommandStopJobsOptions, "project">): Promise<CommandStopJobsResults>;
  /** Read one file of an SVM from its start, at most 512 KiB. */
  readFile(options: Omit<CommandReadFileOptions, "project">): Promise<CommandReadFileResult>;
  /** Write one file to 1 to 100 SVMs, replacing an existing file. */
  writeFiles(options: Omit<CommandWriteFilesOptions, "project">): Promise<CommandWriteFilesResults>;
}
/**
 * The options of `si.commands.exec`.
 *
 * @example
 * await si.commands.exec({ svms: ["build-1"], script: "echo hi", timeout: 5 });
 */
interface CommandExecOptions extends Omit<CommandExecSchema, "timeout_s"> {
  /** The timeout in seconds, 1 to 30, rounded up to whole seconds; 30 by default. */
  timeout?: number;
  /** Cancels the request. */
  signal?: AbortSignal;
}
/**
 * The options of `si.commands.startJobs`.
 *
 * @example
 * await si.commands.startJobs({ svms: ["build-1"], script: "make test" });
 */
interface CommandStartJobsOptions extends CommandStartJobsSchema {
  /** Cancels the request. */
  signal?: AbortSignal;
}
/**
 * The options of `si.commands.waitJobs`.
 *
 * @example
 * await si.commands.waitJobs({ jobs: [{ svm: "build-1", job: 1 }], timeout: 0 });
 */
interface CommandWaitJobsOptions extends Omit<CommandWaitJobsSchema, "timeout_s"> {
  /** The longest wait in seconds, 0 to 25, rounded up to whole seconds; 25 by default. */
  timeout?: number;
  /** Cancels the request. */
  signal?: AbortSignal;
}
/**
 * The options of `si.commands.stopJobs`.
 *
 * @example
 * await si.commands.stopJobs({ jobs: [{ svm: "build-1", job: 1 }] });
 */
interface CommandStopJobsOptions extends CommandStopJobsSchema {
  /** Cancels the request. */
  signal?: AbortSignal;
}
/**
 * The options of `si.commands.readFile`.
 *
 * @example
 * await si.commands.readFile({ svm: "build-1", path: "/home/user/notes.txt" });
 */
interface CommandReadFileOptions extends CommandReadFileSchema {
  /** Cancels the request. */
  signal?: AbortSignal;
}
/**
 * The options of `si.commands.writeFiles`.
 *
 * @example
 * await si.commands.writeFiles({
 *   svms: ["build-1"],
 *   path: "/home/user/notes.txt",
 *   content: "hello",
 * });
 */
interface CommandWriteFilesOptions extends CommandWriteFilesSchema {
  /** Cancels the request. */
  signal?: AbortSignal;
}
/**
 * The result of one SVM of `commands.exec`.
 *
 * @example
 * const { results } = await si.commands.exec({ svms: ["build-1"], script: "echo hi" });
 * console.log(results[0]?.stdout);
 */
type CommandExecResult = components["schemas"]["CommandExecResult"];
/**
 * One SVM of a command request that failed; the other SVMs still ran.
 *
 * @example
 * const { results } = await si.commands.exec({ svms: ["missing"], script: "true" });
 * console.log(results[0]?.error);
 */
type CommandFailure = components["schemas"]["CommandFailure"];
/**
 * The answer of `commands.exec`.
 *
 * @example
 * const { results } = await si.commands.exec({ svms: ["build-1"], script: "echo hi" });
 * console.log(results[0]?.exit_code);
 */
type CommandExecResults = components["schemas"]["CommandExecResults"];
/**
 * One job started in one SVM.
 *
 * @example
 * const { results } = await si.commands.startJobs({ svms: ["build-1"], script: "true" });
 * console.log(results[0]?.job);
 */
type CommandStartJobResult = components["schemas"]["CommandStartJobResult"];
/**
 * The answer of `commands.startJobs`.
 *
 * @example
 * const { results } = await si.commands.startJobs({ svms: ["build-1"], script: "true" });
 * console.log(results[0]?.job);
 */
type CommandStartJobsResults = components["schemas"]["CommandStartJobsResults"];
/**
 * The state and end of the log of one job.
 *
 * @example
 * const { results } = await si.commands.waitJobs({ jobs: [{ svm: "build-1", job: 1 }] });
 * console.log(results[0]?.state);
 */
type CommandWaitJobResult = components["schemas"]["CommandWaitJobResult"];
/**
 * The answer of `commands.waitJobs`.
 *
 * @example
 * const { results } = await si.commands.waitJobs({ jobs: [{ svm: "build-1", job: 1 }] });
 * console.log(results[0]?.log);
 */
type CommandWaitJobsResults = components["schemas"]["CommandWaitJobsResults"];
/**
 * One stopped job.
 *
 * @example
 * const { results } = await si.commands.stopJobs({ jobs: [{ svm: "build-1", job: 1 }] });
 * console.log(results[0]?.stopped);
 */
type CommandStopJobResult = components["schemas"]["CommandStopJobResult"];
/**
 * The answer of `commands.stopJobs`.
 *
 * @example
 * const { results } = await si.commands.stopJobs({ jobs: [{ svm: "build-1", job: 1 }] });
 * console.log(results[0]?.stopped);
 */
type CommandStopJobsResults = components["schemas"]["CommandStopJobsResults"];
/**
 * The start of one file of an SVM.
 *
 * @example
 * const file = await si.commands.readFile({ svm: "build-1", path: "/home/user/notes.txt" });
 * console.log(file.content);
 */
type CommandReadFileResult = components["schemas"]["CommandReadFileResult"];
/**
 * One file written in one SVM.
 *
 * @example
 * const { results } = await si.commands.writeFiles({
 *   svms: ["build-1"],
 *   path: "/home/user/notes.txt",
 *   content: "hello",
 * });
 * console.log(results[0]?.size);
 */
type CommandWriteFileResult = components["schemas"]["CommandWriteFileResult"];
/**
 * The answer of `commands.writeFiles`.
 *
 * @example
 * const { results } = await si.commands.writeFiles({
 *   svms: ["build-1"],
 *   path: "/home/user/notes.txt",
 *   content: "hello",
 * });
 * console.log(results[0]?.size);
 */
type CommandWriteFilesResults = components["schemas"]["CommandWriteFilesResults"];
/**
 * The connections of the organization, such as GitHub.
 *
 * @example
 * const pending = await si.connections.create({ provider: "github" });
 * console.log(pending.authorize_url);
 */
declare class Connections {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient, project?: string);
  /**
   * List the connections of a project, newest first.
   *
   * @example
   * for (const connection of await si.connections.list({ provider: "github" })) {
   *   console.log(connection.name, connection.status);
   * }
   */
  list(options?: {
    project?: string;
    provider?: string;
    signal?: AbortSignal;
  }): Promise<Connection[]>;
  /**
   * List the providers that this deployment offers.
   *
   * @example
   * for (const provider of await si.connections.providers()) console.log(provider.id);
   */
  providers(options?: {
    signal?: AbortSignal;
  }): Promise<ConnectionProvider[]>;
  /**
   * Start connecting an account of a provider.
   *
   * @example
   * const pending = await si.connections.create({ provider: "github" });
   * console.log(pending.authorize_url);
   */
  create(body: ConnectionCreate, options?: {
    signal?: AbortSignal;
  }): Promise<ConnectionCreateAnswer | Connection>;
  /**
   * Get one connection with the rules that attach it to an SVM.
   *
   * @example
   * const detail = await si.connections.get("conn_6f1c0f0e8a");
   * console.log(detail.secret_injections.length);
   */
  get(ref: string, options?: {
    project?: string;
    signal?: AbortSignal;
  }): Promise<ConnectionDetail>;
  /**
   * Rename a connection.
   *
   * @example
   * await si.connections.update("github", { name: "work-github" });
   */
  update(ref: string, body: ConnectionUpdate, options?: {
    project?: string;
    signal?: AbortSignal;
  }): Promise<Connection>;
  /**
   * Attach one connection to up to 100 SVMs, named or selected by labels.
   *
   * Each SVM is changed on its own: check failed.
   *
   * @example
   * const page = await si.connections.attach("sentry", { labels: { role: "agent" } });
   * console.log(page.attached.length, page.failed.length);
   */
  attach(ref: string, body: ConnectionAttachmentBody, options?: {
    project?: string;
    signal?: AbortSignal;
  }): Promise<ConnectionAttachAnswer>;
  /**
   * Detach one connection from up to 100 SVMs, named or selected by labels.
   *
   * Each SVM is changed on its own: check failed.
   *
   * @example
   * const page = await si.connections.detach("sentry", { svms: ["api"] });
   * console.log(page.detached.length, page.failed.length);
   */
  detach(ref: string, body: ConnectionAttachmentBody, options?: {
    project?: string;
    signal?: AbortSignal;
  }): Promise<ConnectionDetachAnswer>;
  /**
   * Finish a redirect flow the callback held for the signed-in person.
   *
   * @example
   * await si.connections.finish("conn_6f1c0f0e8a", { code: "..." });
   */
  finish(id: string, body: ConnectionFinishBody, options?: {
    signal?: AbortSignal;
  }): Promise<ConnectionFinishAnswer>;
  /**
   * Delete a connection.
   *
   * @example
   * await si.connections.delete("conn_6f1c0f0e8a");
   */
  delete(ref: string, options?: {
    project?: string;
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Start the provider flow again for the same connection id.
   *
   * @example
   * const pending = await si.connections.reconnect("github");
   * console.log(pending.authorize_url);
   */
  reconnect(ref: string, options?: {
    project?: string;
    signal?: AbortSignal;
  }): Promise<ConnectionReconnected>;
  /**
   * List every repository that a GitHub connection reaches, the last pushed first.
   *
   * @example
   * const { repositories } = await si.connections.repositories("github");
   * console.log(repositories.join(", "));
   */
  repositories(ref: string, options?: {
    project?: string;
    signal?: AbortSignal;
  }): Promise<ConnectionRepositoryList>;
  /**
   * List one page of the SVMs and profiles that use a connection.
   *
   * @example
   * const page = await si.connections.uses("github");
   * console.log(page.uses.length);
   */
  uses(ref: string, options?: {
    project?: string;
    cursor?: string;
    signal?: AbortSignal;
  }): Promise<ConnectionUses>;
  /**
   * Wait until the redirect flow of a connection finishes.
   *
   * @example
   * const connection = await si.connections.wait("conn_6f1c0f0e8a", 120);
   * console.log(connection.account);
   */
  wait(id: string, timeout: number): Promise<ConnectionDetail>;
}
/**
 * One connection of the organization, without any token.
 *
 * @example
 * const connections = await si.connections.list();
 * console.log(connections[0]?.provider);
 */
type Connection = components["schemas"]["Connection"];
/**
 * The answer of `connections.attach`: the SVMs that changed and the failures.
 *
 * @example
 * const page = await si.connections.attach("sentry", { svms: ["api"] });
 * console.log(page.attached.length);
 */
type ConnectionAttachAnswer = components["schemas"]["ConnectionAttachAnswer"];
/**
 * The answer of `connections.detach`: the SVMs that changed and the failures.
 *
 * @example
 * const page = await si.connections.detach("sentry", { svms: ["api"] });
 * console.log(page.detached.length);
 */
type ConnectionDetachAnswer = components["schemas"]["ConnectionDetachAnswer"];
/**
 * The SVMs to change: by name or id, or by labels and a cursor.
 *
 * @example
 * await si.connections.attach("sentry", { labels: { role: "agent" }, cursor: page.next_cursor });
 */
type ConnectionAttachmentBody = components["schemas"]["ConnectionAttachmentBody"];
/**
 * One SVM that an attach or detach could not change, and why.
 *
 * @example
 * console.log(page.failed[0]?.code);
 */
type ConnectionAttachmentFailure = components["schemas"]["ConnectionAttachmentFailure"];
/**
 * One SVM that an attach or detach changed.
 *
 * @example
 * console.log(page.attached[0]?.name);
 */
type ConnectionAttachmentTarget = components["schemas"]["ConnectionAttachmentTarget"];
/**
 * How an `api_key` connection sends its key: bearer, basic with a username, or one header.
 *
 * @example
 * await si.connections.create({ provider: "api_key", name: "billing", hosts: ["api.example.com"], key, send_as: { header: "x-api-key" } });
 */
type ConnectionApiKeySendAs = components["schemas"]["ConnectionApiKeySendAs"];
/**
 * The answer of `connections.create`: the id and the authorization URL.
 *
 * @example
 * const pending = await si.connections.create({ provider: "github" });
 * console.log(pending.authorize_url);
 */
type ConnectionAuthorization = components["schemas"]["ConnectionAuthorization"];
/**
 * The answer of a create for a Tailscale setup.
 *
 * @example
 * const pending = await si.connections.create({ provider: "tailscale" });
 * console.log(pending.setup.url);
 */
type ConnectionTailscaleAuthorization = components["schemas"]["ConnectionTailscaleAuthorization"];
/**
 * The answer of `connections.create` for a redirect flow or a Tailscale setup.
 *
 * @example
 * const pending = await si.connections.create({ provider: "github" });
 * console.log(pending.authorize_url);
 */
type ConnectionCreateAnswer = components["schemas"]["ConnectionCreateAnswer"];
/**
 * The settings of `connections.create`.
 *
 * @example
 * await si.connections.create({ provider: "github" });
 */
type ConnectionCreate = components["schemas"]["ConnectionCreate"];
/**
 * The settings of `connections.update`.
 *
 * @example
 * await si.connections.update("github", { name: "work-github" });
 */
type ConnectionUpdate = components["schemas"]["ConnectionUpdate"];
/**
 * The answer of `connections.reconnect`: an authorization answer or the connection.
 *
 * @example
 * const pending = await si.connections.reconnect("github");
 * console.log(pending);
 */
type ConnectionReconnected = components["schemas"]["ConnectionReconnected"];
/**
 * The options of `connections.finish`.
 *
 * @example
 * await si.connections.finish("conn_6f1c0f0e8a", { code: "...", name: "work" });
 */
type ConnectionFinish = components["schemas"]["ConnectionFinish"];
/**
 * The body of `connections.finish`: a redirect code or a Tailscale setup check.
 *
 * @example
 * await si.connections.finish("conn_6f1c0f0e8a", { code: "..." });
 */
type ConnectionFinishBody = components["schemas"]["ConnectionFinishBody"];
/**
 * The answer of `connections.finish`: the new connection or its preview.
 *
 * @example
 * const finished = await si.connections.finish("conn_6f1c0f0e8a", { code: "..." });
 * console.log(finished);
 */
type ConnectionFinishAnswer = components["schemas"]["ConnectionFinishAnswer"];
/**
 * One held redirect result before the person finishes it.
 *
 * @example
 * const preview = await si.connections.finish("conn_6f1c0f0e8a", { code: "...", preview: true });
 * console.log(preview);
 */
type ConnectionFinishPreview = components["schemas"]["ConnectionFinishPreview"];
/**
 * One page of the SVMs and profiles that use a connection.
 *
 * @example
 * const page = await si.connections.uses("github");
 * console.log(page.next_cursor);
 */
type ConnectionUses = components["schemas"]["ConnectionUses"];
/**
 * The repositories of a GitHub connection, and the page at GitHub that changes them.
 *
 * @example
 * const { manage_url } = await si.connections.repositories("github");
 * console.log(manage_url);
 */
type ConnectionRepositoryList = components["schemas"]["ConnectionRepositoryList"];
/**
 * One connection with the rules that attach it to an SVM.
 *
 * @example
 * const detail = await si.connections.get("conn_6f1c0f0e8a");
 * console.log(detail.secret_injections.length);
 */
type ConnectionDetail = components["schemas"]["ConnectionDetail"];
/**
 * One provider that the deployment offers.
 *
 * @example
 * const providers = await si.connections.providers();
 * console.log(providers[0]?.id);
 */
type ConnectionProvider = components["schemas"]["ConnectionProvider"];
/**
 * One connection attached to an SVM or a profile: a connection id or name, or
 * `{ connection }`.
 *
 * @example
 * await si.svms.create({ name: "api", connections: ["github", { connection: "linear" }] });
 */
type ConnectionAttachment = components["schemas"]["ConnectionAttachment"];
/**
 * The API key of this client and its identity.
 *
 * @example
 * const whoami = await si.keys.whoami();
 * if ("org" in whoami) console.log(whoami.org);
 */
declare class Keys {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient);
  /**
   * Return the organization and key of this client's API key.
   *
   * @example
   * const whoami = await si.keys.whoami();
   * if ("org" in whoami) console.log(whoami.org);
   */
  whoami(options?: {
    signal?: AbortSignal;
  }): Promise<Whoami>;
}
type WhoamiSchema = components["schemas"]["Whoami"];
/**
 * The identity of an API-key token.
 *
 * @example
 * const whoami = await si.keys.whoami();
 * if ("permissions" in whoami) console.log(whoami.permissions);
 */
type KeyWhoami = Extract<WhoamiSchema, {
  key: unknown;
}>;
/**
 * The identity of a signed-in person.
 *
 * @example
 * const whoami = await si.keys.whoami();
 * if ("email" in whoami) console.log(whoami.email);
 */
type PersonWhoami = Extract<WhoamiSchema, {
  email: string;
}>;
/**
 * The identity of the calling SVM.
 *
 * @example
 * const whoami = await si.keys.whoami();
 * if ("svm" in whoami) console.log(whoami.svm.id);
 */
type SvmWhoami = Extract<WhoamiSchema, {
  svm: unknown;
}>;
/**
 * The identity of the request key, the calling SVM or the signed-in person.
 *
 * @example
 * const whoami = await new Slashinfra({ apiKey: "si_key_..." }).whoami();
 * if ("org" in whoami) console.log(whoami.org);
 */
type Whoami = WhoamiSchema;
/**
 * The MCP connections of the signed-in person.
 *
 * @example
 * const connections = await si.mcpConnections.list();
 * console.log(connections[0]?.client_name);
 */
declare class McpConnections {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient);
  /**
   * Return the MCP connections of the signed-in person, newest first.
   *
   * @example
   * const connections = await si.mcpConnections.list();
   * console.log(connections[0]?.id);
   */
  list(options?: {
    signal?: AbortSignal;
  }): Promise<McpConnection[]>;
  /**
   * Create or update the person's connection to a discovered OAuth client.
   *
   * @example
   * const connection = await si.mcpConnections.save({
   *   client_id: "https://claude.ai/oauth/claude-code-client-metadata",
   *   access: "read",
   *   projects: ["proj_6f1c0f0e8a"],
   * });
   * console.log(connection.id);
   */
  save(options: McpConnectionSaveOptions): Promise<McpConnection>;
  /**
   * Delete one of the person's MCP connections.
   *
   * @example
   * await si.mcpConnections.delete("mcp_6f1c0f0e8a");
   */
  delete(id: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
}
/**
 * One MCP connection of the person to a discovered OAuth client.
 *
 * @example
 * const connections = await si.mcpConnections.list();
 * console.log(connections[0]?.client_name);
 */
type McpConnection = components["schemas"]["McpConnection"];
/**
 * The settings of `mcpConnections.save`.
 *
 * @example
 * await si.mcpConnections.save({
 *   client_id: "https://claude.ai/oauth/claude-code-client-metadata",
 *   access: "read",
 *   projects: ["proj_6f1c0f0e8a"],
 * });
 */
type McpConnectionSave = components["schemas"]["McpConnectionSave"];
/**
 * The options of `mcpConnections.save`.
 *
 * @example
 * await si.mcpConnections.save({
 *   client_id: "https://claude.ai/oauth/claude-code-client-metadata",
 *   access: "read",
 *   projects: ["proj_6f1c0f0e8a"],
 * });
 */
interface McpConnectionSaveOptions extends McpConnectionSave {
  /** Cancels the request. */
  signal?: AbortSignal;
}
/**
 * The console sessions and CLI and agent logins of the signed-in person.
 *
 * @example
 * const sessions = await si.sessions.list();
 * console.log(sessions[0]?.kind);
 */
declare class Sessions {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient);
  /**
   * Return the person's unexpired sessions and logins, newest first.
   *
   * @example
   * const sessions = await si.sessions.list();
   * console.log(sessions[0]?.id);
   */
  list(options?: {
    signal?: AbortSignal;
  }): Promise<Session[]>;
  /**
   * Sign out one session or login of the person.
   *
   * @example
   * await si.sessions.delete("grt_6f1c0f0e8a");
   */
  delete(id: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
}
/**
 * One console session, CLI login or agent login of the person.
 *
 * @example
 * const sessions = await si.sessions.list();
 * console.log(sessions[0]?.current);
 */
type Session = components["schemas"]["Session"];
interface ApiCalls {
  ref(): string;
  call<T>(method: HttpMethod, path: string, options?: ApiRequestOptions): Promise<T>;
  callBytes(method: HttpMethod, path: string, options?: ApiRequestOptions): Promise<Uint8Array>;
}
/**
 * The inbox messages of the calling SVM, addressed by its own key.
 *
 * @example
 * const page = await si.self.messages.list();
 * console.log(page.messages[0]?.subject);
 */
declare class SelfMessages {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient);
  /**
   * List one page of the messages of the calling SVM.
   *
   * @example
   * const page = await si.self.messages.list({ all: true, limit: 10 });
   * console.log(page.messages.length);
   */
  list(options?: {
    all?: boolean;
    limit?: number;
    signal?: AbortSignal;
  }): Promise<MessageList>;
  /**
   * Get one message of the calling SVM with its body.
   *
   * @example
   * const message = await si.self.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA");
   * console.log(message.subject);
   */
  get(id: string, options?: {
    signal?: AbortSignal;
  }): Promise<Message>;
  /**
   * Acknowledge one message of the calling SVM.
   *
   * @example
   * await si.self.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA");
   */
  ack(id: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Get the bytes of one attachment of a message.
   *
   * @example
   * const bytes = await si.self.messages.attachment("01JCK3AAAAAAAAAAAAAAAAAAAA", 0);
   * console.log(bytes.length);
   */
  attachment(id: string, index: number, options?: {
    signal?: AbortSignal;
  }): Promise<Uint8Array>;
  /**
   * Get the stored raw object of a message as bytes.
   *
   * @example
   * const raw = await si.self.messages.raw("01JCK3AAAAAAAAAAAAAAAAAAAA");
   * console.log(new TextDecoder().decode(raw));
   */
  raw(id: string, options?: {
    signal?: AbortSignal;
  }): Promise<Uint8Array>;
  /**
   * Reply to one Telegram message of the calling SVM.
   *
   * @example
   * await si.self.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", { text: "on it" });
   */
  reply(id: string, body: MessageReply, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
}
/**
 * The calling SVM with its inbox, ports and permissions.
 *
 * @example
 * const detail = await si.self.get();
 * console.log(detail.id);
 */
type SvmDetail = components["schemas"]["SvmDetail"];
/**
 * The calling SVM itself, addressed by its own key.
 *
 * @example
 * const page = await si.self.messages.list();
 * console.log(page.messages.length);
 */
declare class SelfResource {
  #private;
  /** The inbox messages of the calling SVM. */
  readonly messages: SelfMessages;
  /**
   * @internal
   */
  constructor(client: HttpClient);
  /**
   * Return the calling SVM with its inbox, ports and permissions.
   *
   * @example
   * const detail = await si.self.get();
   * console.log(detail.permissions.length);
   */
  get(options?: {
    signal?: AbortSignal;
  }): Promise<SvmDetail>;
}
/**
 * A message in the inbox of an SVM, with its body.
 *
 * @example
 * const message = await si.self.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA");
 * console.log(message.subject);
 */
type Message = components["schemas"]["Message"];
/**
 * One attachment of a message, without its bytes.
 *
 * @example
 * const message = await si.self.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA");
 * console.log(message.attachments[0]?.name);
 */
type MessageAttachment = components["schemas"]["MessageAttachment"];
/**
 * One page of the messages of the calling SVM.
 *
 * @example
 * const page = await si.self.messages.list();
 * console.log(page.messages.length);
 */
type MessageList = components["schemas"]["MessageList"];
/**
 * The settings of `self.messages.reply`.
 *
 * @example
 * await si.self.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", { text: "on it" });
 */
type MessageReply = components["schemas"]["MessageReply"];
/**
 * A summary of one message of an SVM, without its body.
 *
 * @example
 * const page = await si.self.messages.list();
 * console.log(page.messages[0]?.channel);
 */
type MessageSummary = components["schemas"]["MessageSummary"];
/**
 * The toolset catalog.
 *
 * @example
 * const toolsets = await si.toolsets.list();
 * console.log(toolsets.items[0]?.name);
 */
declare class Toolsets {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient);
  /**
   * List the toolsets with what each includes, needs and provides.
   *
   * @example
   * for (const toolset of (await si.toolsets.list()).items) console.log(toolset.name);
   */
  list(options?: {
    signal?: AbortSignal;
  }): Promise<ToolsetList>;
}
/**
 * One toolset of the catalog.
 *
 * @example
 * const toolsets = await si.toolsets.list();
 * console.log(toolsets.items[0]?.name);
 */
type Toolset = components["schemas"]["Toolset"];
/**
 * The toolset catalog returned by `toolsets.list`.
 *
 * @example
 * const toolsets = await si.toolsets.list();
 * console.log(toolsets.items.length);
 */
type ToolsetList = components["schemas"]["ToolsetList"];
/**
 * The usage of the organization.
 *
 * @example
 * const usage = await si.usage.get();
 * console.log(usage.plan.id);
 */
declare class UsageResource {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient, project?: string);
  /**
   * Sum the usage between two times.
   *
   * A `label` filter narrows the result to the usage rows whose SVM held
   * those labels at the end of their hour, deleted SVMs included; retained
   * object storage stays organization-wide.
   *
   * @example
   * const usage = await si.usage.get({ from: "1767225600000", label: { tenant: "acme" } });
   * console.log(usage.svms);
   */
  get(options?: {
    from?: string;
    to?: string;
    project?: string;
    label?: Record<string, string>;
    signal?: AbortSignal;
  }): Promise<Usage>;
}
/**
 * The usage of the organization and of each SVM between two times.
 *
 * @example
 * const usage = await si.usage.get();
 * console.log(usage.plan.id);
 */
type Usage = components["schemas"]["Usage"];
/**
 * The snapshots of one SVM.
 *
 * @example
 * const snapshot = await vm.snapshots.create({ name: "before-upgrade" });
 * console.log(snapshot.state);
 */
declare class SvmSnapshots {
  #private;
  /**
   * @internal
   */
  constructor(api: ApiCalls);
  /**
   * Capture the disk of the SVM.
   *
   * `ttl` is in seconds.
   *
   * @example
   * const snapshot = await vm.snapshots.create({ name: "before-upgrade", ttl: 604_800 });
   */
  create(options?: SnapshotCreateOptions, request?: {
    signal?: AbortSignal;
  }): Promise<Snapshot>;
}
/**
 * A disk-only snapshot.
 *
 * @example
 * const snapshot = await vm.snapshots.create({ name: "before-upgrade" });
 */
type Snapshot = components["schemas"]["Snapshot"];
/**
 * The snapshot returned by `snapshots.create`, with whether it reused an existing snapshot.
 *
 * @example
 * const snapshot = await si.snapshots.create({ image: "postgres:17" });
 * console.log(snapshot.reused);
 */
type SnapshotCreated = components["schemas"]["SnapshotCreated"];
/**
 * The API model of the settings of `vm.snapshots.create`.
 *
 * @example
 * const body: SnapshotCreate = { name: "before-upgrade", ttl_s: 604800 };
 */
type SnapshotCreate = components["schemas"]["SnapshotCreate"];
/**
 * The options of `vm.snapshots.create`.
 *
 * `ttl` is in seconds and the SDK sends the API's whole seconds.
 *
 * @example
 * await vm.snapshots.create({ name: "before-upgrade", ttl: 604_800 });
 */
interface SnapshotCreateOptions {
  /** The name of the snapshot; `<SVM name or id>-YYYYMMDD-HHMMSS-<4 hex>` by default. */
  name?: string;
  /** The lifetime in seconds, rounded up to whole seconds; the snapshot lives until deleted without one. */
  ttl?: number;
}
/** The input of `snapshots.create`'s `archive`: a local path or binary file object. */
type ArchiveInput = string | Blob | Uint8Array | ArrayBuffer;
/**
 * The snapshots of the client's project.
 *
 * @example
 * const snapshot = await vm.snapshots.create({ name: "before-upgrade" });
 * console.log(await si.snapshots.get(snapshot.id));
 */
declare class Snapshots {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient, project?: string);
  /**
   * Create a snapshot from a registry image or an uploaded archive.
   *
   * Exactly one of `image` and `archive` is required. A failed snapshot
   * rejects with `SnapshotFailedError`; the timeout rejects with `TimeoutError`
   * and leaves the snapshot running.
   *
   * @example
   * const snapshot = await si.snapshots.create({ image: "postgres:17" });
   * console.log(snapshot.state, snapshot.reused);
   */
  create(options: SnapshotCreateFromSourceOptions): Promise<SnapshotCreated>;
  /**
   * List the snapshots.
   *
   * @example
   * for (const snapshot of await si.snapshots.list()) console.log(snapshot.name);
   */
  list(options?: {
    signal?: AbortSignal;
  }): Promise<Snapshot[]>;
  /**
   * Get a snapshot by its id or name.
   *
   * @example
   * const snapshot = await si.snapshots.get("before-upgrade");
   */
  get(ref: string, options?: {
    signal?: AbortSignal;
  }): Promise<Snapshot>;
  /**
   * Rename a snapshot.
   *
   * @example
   * await si.snapshots.update("before-upgrade", { name: "before-v2" });
   */
  update(ref: string, body: SnapshotUpdate, options?: {
    signal?: AbortSignal;
  }): Promise<Snapshot>;
  /**
   * Delete a snapshot.
   *
   * @example
   * await si.snapshots.delete("before-upgrade");
   */
  delete(ref: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
}
/**
 * The settings of `snapshots.update`.
 *
 * @example
 * await si.snapshots.update("before-upgrade", { name: "before-v2" });
 */
type SnapshotUpdate = components["schemas"]["SnapshotUpdate"];
/** The options of `snapshots.create`. */
interface SnapshotCreateFromSourceOptions {
  /** A registry image reference, such as `postgres:17`; give `image` or `archive`, not both. */
  image?: string;
  /** A local path or binary file object of a docker save or OCI layout tar. */
  archive?: ArchiveInput;
  /** The snapshot name; the server chooses one when omitted. */
  name?: string;
  /** The image platform; only `linux/amd64` is supported. */
  platform?: string;
  /** The registry connection id or host. */
  registry?: string;
  /** Wait until the snapshot is ready; true by default. */
  wait?: boolean;
  /** How long to wait, in seconds; 1800 by default. */
  timeout?: number;
  /** Called with each polled snapshot record. */
  onProgress?: (snapshot: Snapshot) => void | Promise<void>;
  /** Cancels the request or wait. */
  signal?: AbortSignal;
}
/**
 * Archive uploads for image snapshots.
 *
 * @example
 * const upload = await si.uploads.create({ size_bytes: 5, sha256: "a".repeat(64) });
 * console.log(upload.method);
 */
declare class Uploads {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient, project?: string);
  /**
   * Create an upload for a docker save or OCI layout tar.
   *
   * @example
   * const upload = await si.uploads.create({ size_bytes: 5, sha256: "a".repeat(64) });
   */
  create(body: UploadCreate, options?: {
    signal?: AbortSignal;
  }): Promise<UploadCreated>;
}
/**
 * The settings of `uploads.create`.
 *
 * @example
 * const body: UploadCreate = { size_bytes: 5, sha256: "a".repeat(64) };
 */
type UploadCreate = components["schemas"]["UploadCreate"];
/**
 * One archive upload with its presigned PUT.
 *
 * @example
 * const upload = await si.uploads.create({ size_bytes: 5, sha256: "a".repeat(64) });
 * console.log(upload.id, upload.url);
 */
type UploadCreated = components["schemas"]["UploadCreated"];
/**
 * The result of `vm.exec`.
 *
 * @example
 * const { exitCode, stdout } = await vm.exec("echo hi");
 */
interface ExecResult {
  /** The exit code of the program; `124` when its timeout ended it. */
  exitCode: number;
  /** Standard output as UTF-8 text. */
  stdout: string;
  /** Standard error as UTF-8 text. */
  stderr: string;
  /** Whether the request timeout ended the program. */
  timedOut: boolean;
}
/**
 * One event of `vm.exec.stream`.
 *
 * @example
 * for await (const event of vm.exec.stream("echo hi")) {
 *   if (event.type === "stdout") console.log(event.data);
 * }
 */
type ExecEvent = {
  type: "stdout";
  data: string;
} | {
  type: "stderr";
  data: string;
} | {
  type: "exit";
  exitCode: number;
  timedOut: boolean;
};
/**
 * The standard input of an exec.
 *
 * @example
 * await vm.exec("cat", { stdin: "hello\n" });
 */
type ExecStdin = BodyInit;
/**
 * The options of `vm.exec` and `vm.exec.stream`.
 *
 * @example
 * await vm.exec(["python3", "app.py"], { cwd: "/home/user", env: { DEBUG: "1" } });
 */
interface ExecOptions {
  /** The absolute working directory; `/home/user` by default. */
  cwd?: string;
  /** Environment variables for this process only. */
  env?: Record<string, string>;
  /** The standard input of the program. */
  stdin?: ExecStdin;
  /** The timeout in seconds, from 1 to 30, rounded up to whole seconds; longer work belongs in a job. */
  timeout?: number;
  /** Run as this user, a name or uid in the SVM; the image's user or the default user otherwise. */
  user?: string;
  /** Cancels the request and the stream. */
  signal?: AbortSignal;
}
/**
 * Run a program in an SVM: collect its output, or stream it.
 *
 * @example
 * const vm = await si.svms.create({ name: "build-1" });
 * const result = await vm.exec("echo hi");
 * for await (const event of vm.exec.stream(["npm", "run", "dev"])) {
 *   console.log(event.type);
 * }
 */
interface Exec {
  /**
   * Run a program and collect its output.
   *
   * @example
   * const { exitCode, stdout } = await vm.exec(["python3", "app.py"]);
   */
  (command: string | string[], options?: ExecOptions): Promise<ExecResult>;
  /**
   * Run a program and stream its output as it arrives.
   *
   * @example
   * for await (const event of vm.exec.stream("npm run dev")) {
   *   if (event.type === "exit") console.log(event.exitCode);
   * }
   */
  stream(command: string | string[], options?: ExecOptions): AsyncIterable<ExecEvent>;
}
/**
 * One entry of a directory listing.
 *
 * @example
 * const entries = await vm.files.list("/home/user");
 * console.log(entries[0]?.name);
 */
interface FileEntry {
  /** The name of the entry, without its directory. */
  name: string;
  /** The kind of the entry. */
  type: "file" | "dir" | "symlink" | "other";
  /** The size in bytes. */
  size: number;
  /** The Unix permission bits. */
  mode: number;
  /** The modification time in seconds since the Unix epoch. */
  mtime: number;
}
/**
 * A file read with its validators, before its body is decoded.
 *
 * @example
 * const file = await vm.files.get("/home/user/notes.txt");
 * if (file.etag !== null) await vm.files.write("/home/user/notes.txt", "new", { ifMatch: file.etag });
 */
interface FileHandle {
  /** The path that was read. */
  path: string;
  /** The weak ETag of the file, for a conditional write; `null` when the API sent none. */
  etag: string | null;
  /** The content type of the file. */
  contentType: string;
  /** The file as UTF-8 text. */
  text(): string;
  /** The raw bytes of the file. */
  bytes(): Uint8Array;
}
/**
 * The options of `vm.files.write`.
 *
 * @example
 * await vm.files.write("/home/user/notes.txt", "new", { ifNoneMatch: "*" });
 */
interface FileWriteOptions {
  /** Write only when the file still has this ETag. */
  ifMatch?: string;
  /** Write only when the file does not exist. */
  ifNoneMatch?: "*";
  /** Cancels the upload. */
  signal?: AbortSignal;
}
/**
 * One change of a watched file or directory.
 *
 * @example
 * for await (const change of vm.files.watch("/home/user")) {
 *   console.log(change.path, change.kind);
 * }
 */
interface WatchEvent {
  /** The path that changed. */
  path: string;
  /** What happened to the path. */
  kind: "created" | "modified" | "deleted" | "moved";
}
/**
 * The state of a job.
 *
 * @example
 * const job = await vm.jobs.start("npm run build");
 * const { state } = await job.wait();
 */
type JobState = "running" | "exited" | "killed" | "oom";
/**
 * One row of `vm.jobs.list`.
 *
 * @example
 * for (const job of await vm.jobs.list()) console.log(job.id, job.state);
 */
interface JobInfo {
  /** The job number. */
  id: number;
  /** The state of the job. */
  state: JobState;
  /** The exit code, or `null` while the job runs. */
  exitCode: number | null;
  /** The leader's PID, or `null` when it does not run. */
  pid: number | null;
  /** CPU seconds of the job; `null` after the end of the VM. */
  cpuSeconds: number | null;
  /** Peak memory of the job in MiB; `null` after the end of the VM. */
  memoryMib: number | null;
  /** The start time, as UTC ISO 8601. */
  started: string;
  /** The command, shortened to its first line for a script. */
  command: string;
}
/**
 * The result of `job.wait`.
 *
 * @example
 * const { exitCode, state } = await job.wait();
 */
interface JobWaitResult {
  /** The exit code, or `null` when the wait's own timeout ended first. */
  exitCode: number | null;
  /** The state of the job after the wait. */
  state: JobState;
}
/**
 * The options of `vm.jobs.start`.
 *
 * @example
 * const job = await vm.jobs.start("npm run build", { key: "build" });
 */
interface JobStartOptions {
  /** A key that returns the existing job instead of starting a second one. */
  key?: string;
  /** The absolute working directory; `/home/user` when omitted. */
  cwd?: string;
  /** Environment variables for the job only. */
  env?: Record<string, string>;
  /** Run as this user, a name or uid in the SVM; the image's user or the default user otherwise. */
  user?: string;
  /** Cancels the start request. */
  signal?: AbortSignal;
}
/**
 * The options of `job.wait`.
 *
 * @example
 * const result = await job.wait({ timeout: 60 });
 */
interface JobWaitOptions {
  /** The longest time to wait in seconds; without it the wait runs until the job ends. */
  timeout?: number;
  /** Cancels the wait. */
  signal?: AbortSignal;
}
/**
 * The options of `vm.jobs.run`.
 *
 * @example
 * const result = await vm.jobs.run("npm run build", { timeout: 600 });
 */
interface JobRunOptions {
  /** The longest time to wait in seconds; without it the run waits until the job ends. */
  timeout?: number;
  /** The absolute working directory; `/home/user` when omitted. */
  cwd?: string;
  /** Environment variables for the job only. */
  env?: Record<string, string>;
  /** Run as this user, a name or uid in the SVM; the image's user or the default user otherwise. */
  user?: string;
  /** Cancels the run's requests. */
  signal?: AbortSignal;
}
/**
 * The result of `vm.jobs.run`.
 *
 * @example
 * const { exitCode, logs } = await vm.jobs.run("make test");
 * console.log(exitCode, logs);
 */
interface JobRunResult {
  /** The exit code, or `null` when the wait's own timeout ended first. */
  exitCode: number | null;
  /** The job's output so far. */
  logs: string;
}
/**
 * The coding agents of one SVM, run headless in a kept terminal by the guest
 * `agent` program.
 *
 * @example
 * const run = await vm.agents.run({ agent: "claude", prompt: "Build a counter page" });
 * for await (const event of run.events()) {
 *   if (event.type === "text") process.stdout.write(event.text);
 * }
 * await run.wait();
 */
declare class Agents {
  #private;
  /**
   * @internal
   */
  constructor(exec: Exec);
  /**
   * Start a coding agent in a kept terminal and return its run.
   *
   * The run survives a dropped connection and a sleep in memory: `run.events`
   * resumes from the last line it received.
   *
   * @example
   * const run = await vm.agents.run({ agent: "claude", prompt: "Build a counter page" });
   * console.log(run.name, run.session);
   */
  run(options: AgentRunOptions): Promise<AgentRun>;
  /**
   * Send the next prompt of a session; the run keeps the session's terminal.
   *
   * @example
   * const run = await vm.agents.send("s-1", "Add a reset button");
   * await run.wait();
   */
  send(session: string, prompt: string, options?: {
    signal?: AbortSignal;
  }): Promise<AgentRun>;
  /**
   * List the agent sessions of the SVM, newest change first.
   *
   * @example
   * for (const session of await vm.agents.sessions()) {
   *   console.log(session.name, session.agent, session.state);
   * }
   */
  sessions(options?: {
    signal?: AbortSignal;
  }): Promise<AgentSessionInfo[]>;
}
/**
 * One agent run in a kept terminal: its events, its completion and its
 * interrupt.
 *
 * @example
 * const run = await vm.agents.run({ agent: "claude", prompt: "Build a counter page" });
 * for await (const event of run.events()) {
 *   if (event.type === "tool") console.log(event.name, event.input);
 * }
 * const { exitCode } = await run.wait();
 */
declare class AgentRun {
  #private;
  /** The terminal that holds the run. */
  readonly name: string;
  /** The agent's session, for `vm.agents.send`. */
  readonly session: string;
  /**
   * @internal
   */
  constructor(exec: Exec, name: string, session: string, source: AgentSource);
  /**
   * Stream the run's events, from the first line a dropped stream missed.
   *
   * The stream ends after the `done` event.
   *
   * @example
   * for await (const event of run.events()) {
   *   if (event.type === "text") process.stdout.write(event.text);
   * }
   */
  events(): AsyncIterable<AgentEvent>;
  /**
   * Wait for the run to end.
   *
   * @example
   * const { exitCode, session } = await run.wait();
   * console.log(exitCode, session);
   */
  wait(): Promise<AgentRunResult>;
  /**
   * Stop the running turn; the session stays for `vm.agents.send`.
   *
   * @example
   * await run.interrupt();
   */
  interrupt(options?: {
    signal?: AbortSignal;
  }): Promise<void>;
}
declare class AgentSource {
  #private;
  constructor(exec: Exec, name: string, initial: AsyncIterable<ExecEvent>, signal: AbortSignal | undefined);
  set name(name: string);
  started(): Promise<void>;
  events(): AsyncIterable<AgentEvent>;
  wait(): Promise<AgentRunResult>;
}
/**
 * A coding agent that `vm.agents` runs headless in a kept terminal.
 *
 * @example
 * const run = await vm.agents.run({ agent: "claude", prompt: "Build a counter page" });
 */
type AgentName = "claude" | "codex" | "opencode";
/**
 * The state of an agent run, as the guest `agent` program reports it.
 *
 * @example
 * for await (const event of run.events()) {
 *   if (event.type === "status") console.log(event.state);
 * }
 */
type AgentState = "working" | "blocked" | "done" | "error";
/**
 * One event of an agent run.
 *
 * The agent's own stream format never reaches a caller: the guest `agent`
 * program normalises Claude Code, Codex and opencode to these events.
 *
 * @example
 * for await (const event of run.events()) {
 *   if (event.type === "text") process.stdout.write(event.text);
 * }
 */
type AgentEvent = {
  type: "text";
  text: string;
} | {
  type: "tool";
  name: string;
  input: unknown;
} | {
  type: "status";
  state: AgentState;
} | {
  type: "done";
  session: string;
  exitCode: number;
};
/**
 * The options of `vm.agents.run`.
 *
 * @example
 * const run = await vm.agents.run({ agent: "codex", prompt: "Add tests", cwd: "/home/user/app" });
 */
interface AgentRunOptions {
  /** The coding agent to run. */
  agent: AgentName;
  /** The prompt of the turn. */
  prompt: string;
  /** The absolute working directory; the SVM home by default. */
  cwd?: string;
  /** Resume this session in the new run. */
  session?: string;
  /** Cancels the stream; the run keeps going in its terminal. */
  signal?: AbortSignal;
}
/**
 * One agent session of an SVM, as the guest `agent` program reports it.
 *
 * @example
 * for (const session of await vm.agents.sessions()) {
 *   console.log(session.name, session.agent, session.state);
 * }
 */
interface AgentSessionInfo {
  /** The agent's session id. */
  session: string;
  /** The coding agent of the session. */
  agent: AgentName;
  /** The state of the last turn. */
  state: AgentState;
  /** The terminal that holds the run. */
  name: string;
  /** The working directory of the run. */
  cwd: string;
  /** The last change, as Unix epoch milliseconds. */
  updatedMs: number;
}
/**
 * The outcome of `AgentRun.wait`.
 *
 * @example
 * const { exitCode, session } = await run.wait();
 * console.log(exitCode, session);
 */
interface AgentRunResult {
  /** The exit code of the agent. */
  exitCode: number;
  /** The agent's session. */
  session: string;
}
/**
 * The files of one SVM.
 *
 * @example
 * const text = await vm.files.read("/home/user/notes.txt");
 * await vm.files.write("/home/user/notes.txt", "hello");
 */
declare class Files {
  #private;
  /**
   * @internal
   */
  constructor(client: SvmClient);
  /**
   * Read a file as UTF-8 text.
   *
   * @example
   * const text = await vm.files.read("/home/user/app.py");
   */
  read(path: string, options?: {
    signal?: AbortSignal;
  }): Promise<string>;
  /**
   * Read a file as raw bytes.
   *
   * @example
   * const bytes = await vm.files.readBytes("/home/user/logo.png");
   */
  readBytes(path: string, options?: {
    signal?: AbortSignal;
  }): Promise<Uint8Array>;
  /**
   * Read a file with its ETag and content type.
   *
   * @example
   * const file = await vm.files.get("/home/user/notes.txt");
   * console.log(file.etag, file.text());
   */
  get(path: string, options?: {
    signal?: AbortSignal;
  }): Promise<FileHandle>;
  /**
   * Write a file atomically, optionally under an ETag condition.
   *
   * @example
   * await vm.files.write("/home/user/notes.txt", "hello");
   * const file = await vm.files.get("/home/user/notes.txt");
   * if (file.etag !== null) await vm.files.write("/home/user/notes.txt", "world", { ifMatch: file.etag });
   */
  write(path: string, data: BodyInit, options?: FileWriteOptions): Promise<void>;
  /**
   * Upload a directory tree to an SVM, keeping modes and owners.
   *
   * @example
   * await vm.files.uploadDir("./site", "/home/user/site");
   */
  uploadDir(local: string, remote: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Download a directory tree from an SVM, keeping modes and owners.
   *
   * @example
   * await vm.files.downloadDir("/home/user/out", "./out");
   */
  downloadDir(remote: string, local: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * List a directory.
   *
   * @example
   * for (const entry of await vm.files.list("/home/user")) console.log(entry.name);
   */
  list(dir: string, options?: {
    signal?: AbortSignal;
  }): Promise<FileEntry[]>;
  /**
   * Watch a file or a directory tree for changes.
   *
   * @example
   * for await (const change of vm.files.watch("/home/user")) {
   *   console.log(change.path, change.kind);
   * }
   */
  watch(path: string, options?: {
    signal?: AbortSignal;
  }): AsyncIterable<WatchEvent>;
}
/**
 * The jobs of one SVM.
 *
 * @example
 * const job = await vm.jobs.start("npm run build");
 * const { exitCode } = await job.wait();
 * console.log(await job.logs());
 */
declare class Jobs {
  #private;
  /**
   * @internal
   */
  constructor(client: SvmClient);
  /**
   * Start a background job from a shell script or an argv list.
   *
   * A string is the script on the standard input of the job runner; a list is
   * the program and its arguments.
   *
   * @example
   * const job = await vm.jobs.start("npm run build", { key: "build" });
   * const server = await vm.jobs.start(["npm", "run", "dev"]);
   */
  start(command: string | string[], options?: JobStartOptions): Promise<Job>;
  /**
   * List the jobs of the SVM, newest first.
   *
   * @example
   * for (const job of await vm.jobs.list()) console.log(job.id, job.state);
   */
  list(options?: {
    signal?: AbortSignal;
  }): Promise<JobInfo[]>;
  /**
   * Get one job by its number.
   *
   * @example
   * const job = await vm.jobs.get(7);
   */
  get(id: number, options?: {
    signal?: AbortSignal;
  }): Promise<Job>;
  /**
   * Start a job, wait for it and return its exit code and logs.
   *
   * @example
   * const { exitCode, logs } = await vm.jobs.run("npm run build", { timeout: 600 });
   * if (exitCode !== 0) console.log(logs);
   */
  run(command: string | string[], options?: JobRunOptions): Promise<JobRunResult>;
}
/**
 * One job of an SVM.
 *
 * @example
 * const job = await vm.jobs.start("make test");
 * await job.wait();
 */
export declare class Job {
  #private;
  /** The job number. */
  readonly id: number;
  /**
   * @internal
   */
  constructor(client: SvmClient, id: number);
  /**
   * Wait for the job to end, in bounded steps.
   *
   * @example
   * const { exitCode, state } = await job.wait({ timeout: 120 });
   */
  wait(options?: JobWaitOptions): Promise<JobWaitResult>;
  /**
   * Read the log of the job.
   *
   * @example
   * console.log(await job.logs());
   */
  logs(options?: {
    signal?: AbortSignal;
  }): Promise<string>;
  /**
   * Kill the job and every process it started.
   *
   * @example
   * await job.kill();
   */
  kill(options?: {
    signal?: AbortSignal;
  }): Promise<void>;
}
/**
 * The grants of one SVM.
 *
 * A grant is an access token the authorization server exchanges for this SVM
 * host, narrowed by `authorization_details` to the methods, paths and arguments
 * it admits. It lives for its `ttl`, or for up to one hour without one.
 *
 * @example
 * const grant = await vm.grants.create({ methods: ["GET"], paths: ["/home/user/**"] });
 * console.log(grant.url);
 */
declare class Grants {
  #private;
  /**
   * @internal
   */
  constructor(auth: Auth, origin: string);
  /**
   * Mint a grant for a scope. Without `ttl` it lives for up to one hour.
   *
   * `ttl` is in seconds; a value above 900 throws an error with code
   * `invalid_ttl` before any request.
   *
   * @example
   * const grant = await vm.grants.create({
   *   methods: ["GET", "POST"],
   *   paths: ["/home/user/**"],
   *   ttl: 900,
   * });
   */
  create(options: GrantOptions): Promise<Grant>;
  /**
   * Mint a grant for attach (`GET /bin/terminal`) only, for an embedded end-user terminal.
   *
   * `ttl` is in seconds and at most 900. The gate pins a grant's `arg` values, not the `name` query of
   * `/bin/terminal`, so this grant admits attach to any terminal of this SVM; it still
   * cannot run `exec` or read files.
   *
   * @example
   * const grant = await vm.grants.terminal({ ttl: 900 });
   * console.log(grant.url);
   */
  terminal(options?: {
    ttl?: number;
    signal?: AbortSignal;
  }): Promise<Grant>;
  /**
   * Revoke a grant's token at the authorization server (RFC 7009).
   *
   * Revoking a grant leaves every other grant of the SVM working; its token
   * answers 401 at its next request.
   *
   * @example
   * const grant = await vm.grants.create({ methods: ["GET"], paths: ["/home/user/**"] });
   * await vm.grants.revoke(grant);
   */
  revoke(grant: Grant, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
}
/**
 * An SVM API grant: its browser link, its exchanged token and its expiry.
 *
 * @example
 * const grant = await vm.grants.create({ methods: ["GET"], paths: ["/home/user/**"] });
 * console.log(grant.url, grant.expires_at);
 */
interface Grant {
  /** The link `https://<host>/?si_access=<token>`, which opens in a browser. */
  url: string;
  /** The exchanged access token, which a client sends in `Authorization` or `X-Si-Authorization`. */
  token: string;
  /** The expiry of the grant in milliseconds since the Unix epoch. */
  expires_at: number;
}
/**
 * The model of a grant as the API stores it.
 *
 * `GrantOptions` is the shape that `vm.grants.create` accepts.
 *
 * @example
 * const model: GrantCreate = { methods: ["GET"], paths: ["/home/user/**"] };
 */
interface GrantCreate {
  /** The exact `arg` values that a request must carry, in order. */
  args?: string[];
  /** The HTTP methods that the grant admits. */
  methods: string[];
  /** The path globs in the SVM. */
  paths: string[];
  /** The life of the grant in seconds; at most 900. */
  ttl_s?: number;
}
/**
 * The options of `vm.grants.create`.
 *
 * `ttl` is in seconds, at most 900.
 *
 * @example
 * await vm.grants.create({ methods: ["GET"], paths: ["/home/user/**"], ttl: 900 });
 */
interface GrantOptions {
  /** The HTTP methods that the grant admits. */
  methods: GrantCreate["methods"];
  /** The path globs that the grant admits. */
  paths: GrantCreate["paths"];
  /** The exact `arg` values that a request must carry, in order. */
  args?: GrantCreate["args"];
  /** The lifetime in seconds, at most 900; the authorization server's lifetime without one. */
  ttl?: number;
  /** Cancels the create request. */
  signal?: AbortSignal;
}
/**
 * The ports of one SVM.
 *
 * @example
 * const preview = await vm.ports.open(3000, { access: "public" });
 * console.log(preview.url);
 */
declare class Ports {
  #private;
  /**
   * @internal
   */
  constructor(api: ApiCalls);
  /**
   * Open a port and get its preview.
   *
   * @example
   * const preview: Preview = await vm.ports.open(8080);
   */
  open(port: number, options?: PortOpenOptions): Promise<Preview>;
  /**
   * Close a port.
   *
   * @example
   * await vm.ports.close(8080);
   */
  close(port: number, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * List the open ports.
   *
   * @example
   * for (const port of await vm.ports.list()) console.log(port.port);
   */
  list(options?: {
    signal?: AbortSignal;
  }): Promise<Port[]>;
  /**
   * Mint a presigned link for a port.
   *
   * `ttl` is in seconds.
   *
   * @example
   * const link: PortLink = await vm.ports.presign(8080, { ttl: 3600 });
   */
  presign(port: number, options?: PortPresignOptions): Promise<PortLink>;
  /**
   * Open a port and mint its presigned link in one call.
   *
   * A public port answers its plain address with no expiry.
   *
   * @example
   * const share = await vm.ports.share(3000, { ttl: 3600 });
   * console.log(share.url, share.expiresAt);
   */
  share(port: number, options?: PortShareOptions): Promise<PortShare>;
  /**
   * Rotate the presigned link of an open port, ending every old link.
   *
   * @example
   * const preview = await vm.ports.rotate(3000);
   * console.log(preview.url);
   */
  rotate(port: number, options?: {
    signal?: AbortSignal;
  }): Promise<Preview>;
}
/**
 * One open port of an SVM.
 *
 * @example
 * const ports = await vm.ports.list();
 * console.log(ports[0]?.port);
 */
type Port = components["schemas"]["Port"];
/**
 * A preview of one open port.
 *
 * `url` is a fresh presigned link for an authenticated port and the plain
 * address of a public one.
 *
 * @example
 * const preview = await vm.ports.open(3000, { access: "public" });
 * console.log(preview.url);
 */
type Preview = components["schemas"]["Port"];
/**
 * A presigned link of one port and its expiry.
 *
 * @example
 * const link = await vm.ports.presign(3000);
 * console.log(link.url, link.expires_at);
 */
type PortLink = components["schemas"]["PortLink"];
/**
 * A shared preview: the open port and its link.
 *
 * @example
 * const share = await vm.ports.share(3000);
 * console.log(share.url, share.expiresAt);
 */
interface PortShare {
  /** The address of the port: a fresh presigned link for an authenticated port, the plain address of a public one. */
  url: string;
  /** When the link expires, as Unix epoch milliseconds, or `null` for a public port. */
  expiresAt: number | null;
}
/**
 * The options of `vm.ports.share`: open and presign in one call.
 *
 * `ttl` is in seconds.
 *
 * @example
 * const share = await vm.ports.share(3000, { ttl: 3600 });
 */
interface PortShareOptions {
  /** `authenticated` accepts members and link holders; `public` accepts anyone. */
  access?: PortAccess;
  /** The lifetime of the link in seconds, rounded up to whole seconds; one hour by default. */
  ttl?: number;
  /** Cancels the share request. */
  signal?: AbortSignal;
}
/**
 * Who may reach an open port: `authenticated` or `public`, from the spec.
 *
 * @example
 * const access: PortAccess = "authenticated";
 */
type PortAccess = components["schemas"]["PortOpen"]["access"];
/**
 * The options of `vm.ports.open`.
 *
 * @example
 * const preview = await vm.ports.open(3000, { access: "public" });
 */
interface PortOpenOptions {
  /** `authenticated` accepts members and link holders; `public` accepts anyone. */
  access?: PortAccess;
  /** Cancels the open request. */
  signal?: AbortSignal;
}
/**
 * The options of `vm.ports.presign`.
 *
 * @example
 * const link = await vm.ports.presign(3000, { ttl: 3600 });
 */
interface PortPresignOptions {
  /** The lifetime of the link in seconds, rounded up to whole seconds; one hour by default. */
  ttl?: number;
  /** Cancels the request. */
  signal?: AbortSignal;
}
/**
 * The Telegram users whose messages reach the inbox of one SVM.
 *
 * @example
 * const status = await vm.inbox.telegram.users.set({ allowed_users: ["123456789"] });
 * console.log(status.allowed_users);
 */
declare class SvmInboxTelegramUsers {
  #private;
  /**
   * @internal
   */
  constructor(api: ApiCalls);
  /**
   * Set the Telegram users that may write to the inbox.
   *
   * @example
   * const status = await vm.inbox.telegram.users.set({ allowed_users: ["123456789"] });
   * console.log(status.connected);
   */
  set(body: TelegramUsersSet, options?: {
    signal?: AbortSignal;
  }): Promise<TelegramStatus>;
}
/**
 * The Telegram bot of one SVM.
 *
 * @example
 * const connected = await vm.inbox.telegram.set({ bot_token: "123456:ABC" });
 * console.log(connected.pair_code);
 */
declare class SvmInboxTelegram {
  #private;
  /** The Telegram users of the bot. */
  readonly users: SvmInboxTelegramUsers;
  /**
   * @internal
   */
  constructor(api: ApiCalls);
  /**
   * Connect a Telegram bot to the inbox.
   *
   * @example
   * const connected = await vm.inbox.telegram.set({ bot_token: "123456:ABC" });
   * console.log(connected.bot_username);
   */
  set(body: TelegramConnect, options?: {
    signal?: AbortSignal;
  }): Promise<TelegramConnected>;
  /**
   * Disconnect the Telegram bot of the inbox.
   *
   * @example
   * await vm.inbox.telegram.delete();
   */
  delete(options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Mint a pairing code for the Telegram bot.
   *
   * @example
   * const pair = await vm.inbox.telegram.pair();
   * console.log(pair.pair_code);
   */
  pair(options?: {
    signal?: AbortSignal;
  }): Promise<TelegramPairCode>;
}
/**
 * The signed webhook of the inbox of one SVM.
 *
 * @example
 * const inbox = await vm.inbox.webhook.rotate();
 * console.log(inbox.webhook_url);
 */
declare class SvmInboxWebhook {
  #private;
  /**
   * @internal
   */
  constructor(api: ApiCalls);
  /**
   * Rotate the webhook secret of the inbox.
   *
   * @example
   * const inbox = await vm.inbox.webhook.rotate();
   * console.log(inbox.webhook_secret !== null);
   */
  rotate(options?: {
    signal?: AbortSignal;
  }): Promise<InboxIssued>;
}
/**
 * The email inbox of one SVM, its Telegram bot and webhook.
 *
 * @example
 * const inbox = await vm.inbox.get();
 * console.log(inbox.address);
 */
declare class SvmInbox {
  #private;
  /** The Telegram bot of the inbox. */
  readonly telegram: SvmInboxTelegram;
  /** The signed webhook of the inbox. */
  readonly webhook: SvmInboxWebhook;
  /**
   * @internal
   */
  constructor(api: ApiCalls);
  /**
   * Get the inbox settings of the SVM.
   *
   * @example
   * const inbox = await vm.inbox.get();
   * console.log(inbox.enabled);
   */
  get(options?: {
    signal?: AbortSignal;
  }): Promise<Inbox>;
  /**
   * Change the inbox settings of the SVM.
   *
   * @example
   * const inbox = await vm.inbox.set({ enabled: true });
   * console.log(inbox.webhook_secret !== null);
   */
  set(body: InboxSet, options?: {
    signal?: AbortSignal;
  }): Promise<InboxIssued>;
}
/**
 * The messages that other SVMs send into the inbox of one SVM.
 *
 * @example
 * const sent = await vm.messages.send({ subject: "deploy", text: "v1 is live" });
 * console.log(sent.id);
 */
declare class SvmMessages {
  #private;
  /**
   * @internal
   */
  constructor(api: ApiCalls);
  /**
   * List one page of the messages of the SVM.
   *
   * @example
   * const page = await vm.messages.list({ all: true, limit: 10 });
   * console.log(page.messages.length);
   */
  list(options?: {
    all?: boolean;
    limit?: number;
    signal?: AbortSignal;
  }): Promise<MessageList>;
  /**
   * Get one message of the SVM with its body.
   *
   * @example
   * const message = await vm.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA");
   * console.log(message.subject);
   */
  get(id: string, options?: {
    signal?: AbortSignal;
  }): Promise<Message>;
  /**
   * Acknowledge one message of the SVM.
   *
   * @example
   * await vm.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA");
   */
  ack(id: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Get the bytes of one attachment of a message.
   *
   * @example
   * const bytes = await vm.messages.attachment("01JCK3AAAAAAAAAAAAAAAAAAAA", 0);
   * console.log(bytes.length);
   */
  attachment(id: string, index: number, options?: {
    signal?: AbortSignal;
  }): Promise<Uint8Array>;
  /**
   * Get the stored raw object of a message as bytes.
   *
   * @example
   * const raw = await vm.messages.raw("01JCK3AAAAAAAAAAAAAAAAAAAA");
   * console.log(new TextDecoder().decode(raw));
   */
  raw(id: string, options?: {
    signal?: AbortSignal;
  }): Promise<Uint8Array>;
  /**
   * Reply to one Telegram message of the SVM.
   *
   * @example
   * await vm.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", { text: "on it" });
   */
  reply(id: string, body: MessageReply, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Send a message to the inbox of the SVM.
   *
   * @example
   * const sent = await vm.messages.send({ text: "hello" });
   * console.log(sent.id);
   */
  send(body: MessageSend, options?: {
    signal?: AbortSignal;
  }): Promise<MessageSent>;
}
/**
 * The email inbox of an SVM, without its webhook secret.
 *
 * @example
 * const inbox = await vm.inbox.get();
 * console.log(inbox.address);
 */
type Inbox = components["schemas"]["Inbox"];
/**
 * The inbox of an SVM with its webhook secret, after a change or rotation.
 *
 * @example
 * const inbox = await vm.inbox.set({ enabled: true });
 * console.log(inbox.webhook_secret !== null);
 */
type InboxIssued = components["schemas"]["InboxIssued"];
/**
 * The settings of `svms.inbox.set`.
 *
 * @example
 * await vm.inbox.set({ enabled: true, wake: false });
 */
type InboxSet = components["schemas"]["InboxSet"];
/**
 * The settings of `svms.messages.send`.
 *
 * @example
 * await vm.messages.send({ subject: "deploy", text: "v1 is live" });
 */
type MessageSend = components["schemas"]["MessageSend"];
/**
 * The answer of `svms.messages.send`: the id of the sent message.
 *
 * @example
 * const sent = await vm.messages.send({ text: "hello" });
 * console.log(sent.id);
 */
type MessageSent = components["schemas"]["MessageSent"];
/**
 * The settings of `svms.inbox.telegram.set`.
 *
 * @example
 * await vm.inbox.telegram.set({ bot_token: "123456:ABC" });
 */
type TelegramConnect = components["schemas"]["TelegramConnect"];
/**
 * The answer of `svms.inbox.telegram.set`: the bot username and a pairing code.
 *
 * @example
 * const connected = await vm.inbox.telegram.set({ bot_token: "123456:ABC" });
 * console.log(connected.pair_code);
 */
type TelegramConnected = components["schemas"]["TelegramConnected"];
/**
 * A pairing code of the Telegram bot of an SVM and its expiry.
 *
 * @example
 * const pair = await vm.inbox.telegram.pair();
 * console.log(pair.pair_code);
 */
type TelegramPairCode = components["schemas"]["TelegramPairCode"];
/**
 * The Telegram status of the inbox of an SVM.
 *
 * @example
 * const inbox = await vm.inbox.get();
 * console.log(inbox.telegram.connected);
 */
type TelegramStatus = components["schemas"]["TelegramStatus"];
/**
 * The settings of `svms.inbox.telegram.users.set`.
 *
 * @example
 * await vm.inbox.telegram.users.set({ allowed_users: ["123456789"] });
 */
type TelegramUsersSet = components["schemas"]["TelegramUsersSet"];
/**
 * The past fires of one schedule of an SVM.
 *
 * @example
 * const runs = await vm.schedules.runs.list("01JCK3AAAAAAAAAAAAAAAAAAAA");
 * console.log(runs[0]?.status);
 */
declare class SvmScheduleRuns {
  #private;
  /**
   * @internal
   */
  constructor(api: ApiCalls);
  /**
   * List the last 50 runs of a schedule, newest first.
   *
   * @example
   * const runs = await vm.schedules.runs.list("01JCK3AAAAAAAAAAAAAAAAAAAA");
   * console.log(runs.length);
   */
  list(scheduleId: string, options?: {
    signal?: AbortSignal;
  }): Promise<ScheduleRun[]>;
}
/**
 * The schedules of one SVM.
 *
 * @example
 * const schedule = await vm.schedules.create({
 *   name: "nightly",
 *   cron: "0 3 * * *",
 *   action: { type: "command", command: "make backup" },
 * });
 * console.log(schedule.next_at);
 */
declare class SvmSchedules {
  #private;
  /** The past fires of each schedule. */
  readonly runs: SvmScheduleRuns;
  /**
   * @internal
   */
  constructor(api: ApiCalls);
  /**
   * List the schedules of the SVM, by name.
   *
   * @example
   * for (const schedule of await vm.schedules.list()) console.log(schedule.name);
   */
  list(options?: {
    signal?: AbortSignal;
  }): Promise<Schedule[]>;
  /**
   * Create a schedule of the SVM.
   *
   * @example
   * const schedule = await vm.schedules.create({
   *   name: "nightly",
   *   cron: "0 3 * * *",
   *   action: { type: "command", command: "make backup" },
   * });
   * console.log(schedule.name);
   */
  create(body: ScheduleCreate, options?: {
    signal?: AbortSignal;
  }): Promise<Schedule>;
  /**
   * Get one schedule of the SVM by id or name.
   *
   * @example
   * const schedule = await vm.schedules.get("nightly");
   * console.log(schedule.cron);
   */
  get(id: string, options?: {
    signal?: AbortSignal;
  }): Promise<Schedule>;
  /**
   * Change a schedule of the SVM.
   *
   * @example
   * await vm.schedules.update("nightly", { enabled: false });
   */
  update(id: string, body: ScheduleUpdate, options?: {
    signal?: AbortSignal;
  }): Promise<Schedule>;
  /**
   * Delete a schedule of the SVM.
   *
   * @example
   * await vm.schedules.delete("nightly");
   */
  delete(id: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Fire a schedule of the SVM now.
   *
   * @example
   * await vm.schedules.run("nightly");
   */
  run(id: string, options?: {
    signal?: AbortSignal;
  }): Promise<ScheduleRunStarted>;
}
/**
 * One schedule of an SVM.
 *
 * @example
 * const schedule = await vm.schedules.create({
 *   name: "nightly",
 *   cron: "0 3 * * *",
 *   action: { type: "command", command: "make backup" },
 * });
 * console.log(schedule.next_at);
 */
type Schedule = components["schemas"]["Schedule"];
/**
 * The settings of `svms.schedules.create`.
 *
 * @example
 * await vm.schedules.create({
 *   name: "nightly",
 *   cron: "0 3 * * *",
 *   action: { type: "snapshot", keep: 7 },
 * });
 */
type ScheduleCreate = components["schemas"]["ScheduleCreate"];
/**
 * One past fire of a schedule.
 *
 * @example
 * const runs = await vm.schedules.runs.list("01JCK3AAAAAAAAAAAAAAAAAAAA");
 * console.log(runs[0]?.status);
 */
type ScheduleRun = components["schemas"]["ScheduleRun"];
/**
 * The answer of `svms.schedules.run`: the queued run and its due time.
 *
 * @example
 * const started = await vm.schedules.run("nightly");
 * console.log(started.run);
 */
type ScheduleRunStarted = components["schemas"]["ScheduleRunStarted"];
/**
 * The settings of `svms.schedules.update`.
 *
 * @example
 * await vm.schedules.update("nightly", { enabled: false });
 */
type ScheduleUpdate = components["schemas"]["ScheduleUpdate"];
/**
 * The supervised services of one SVM, kept running by the guest `svc` program.
 *
 * @example
 * const service = await vm.services.add("web", ["npm", "start"], { port: 3000 });
 * console.log(await vm.services.logs("web"));
 */
declare class Services {
  #private;
  /**
   * @internal
   */
  constructor(exec: Exec);
  /**
   * Add or replace a service and start it.
   *
   * A service of the same name is replaced. A call whose command, port,
   * directory, environment and needs match the stored definition keeps a
   * running service as it is. When `port` is given, the call returns only once
   * the port accepts connections.
   *
   * A string command runs through `bash -c`; a list is the program and its arguments.
   *
   * @example
   * const service = await vm.services.add("web", ["npm", "start"], { port: 3000 });
   * console.log(service.state);
   */
  add(name: string, command: string | string[], options?: ServiceAddOptions): Promise<Service>;
  /**
   * List the services of the SVM.
   *
   * @example
   * for (const service of await vm.services.list()) console.log(service.name, service.state);
   */
  list(options?: {
    signal?: AbortSignal;
  }): Promise<Service[]>;
  /**
   * Get one service by name.
   *
   * @example
   * const service = await vm.services.get("web");
   * console.log(service.pid);
   */
  get(name: string, options?: {
    signal?: AbortSignal;
  }): Promise<Service>;
  /**
   * Start a service now and after every wake.
   *
   * @example
   * const service = await vm.services.start("web");
   * console.log(service.state);
   */
  start(name: string, options?: {
    signal?: AbortSignal;
  }): Promise<Service>;
  /**
   * Stop a service; it stays stopped across sleep and wake.
   *
   * @example
   * const service = await vm.services.stop("web");
   * console.log(service.state);
   */
  stop(name: string, options?: {
    signal?: AbortSignal;
  }): Promise<Service>;
  /**
   * Restart a service and wait until it runs again.
   *
   * @example
   * const service = await vm.services.restart("web");
   * console.log(service.restarts);
   */
  restart(name: string, options?: {
    signal?: AbortSignal;
  }): Promise<Service>;
  /**
   * Remove a service definition and stop the service.
   *
   * @example
   * await vm.services.remove("web");
   */
  remove(name: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Read the log of a service.
   *
   * @example
   * console.log(await vm.services.logs("web"));
   */
  logs(name: string, options?: {
    signal?: AbortSignal;
  }): Promise<string>;
}
/**
 * The state of a service, as `svc ls --json` reports it.
 *
 * @example
 * const service = await vm.services.get("web");
 * if (service.state === "running") console.log(service.pid);
 */
type ServiceState = "stopped" | "starting" | "running" | "backoff";
/**
 * One supervised service of an SVM, as `svc ls --json` and `svc get --json` report it.
 *
 * @example
 * const service = await vm.services.add("web", ["npm", "start"], { port: 3000 });
 * console.log(service.state, service.port);
 */
interface Service {
  /** The service name. */
  name: string;
  /** What the service does now. */
  state: ServiceState;
  /** The leader's PID, or `null` when it does not run. */
  pid: number | null;
  /** How often the service restarted after a crash. */
  restarts: number;
  /** The TCP port the service listens on, or `null` without one. */
  port: number | null;
  /** The program and its arguments, as an argv array. */
  command: string[];
  /** The working directory, or `null` for the home directory. */
  dir: string | null;
  /** The environment variables of the service. */
  env: Record<string, string>;
  /** The services that must run before this one starts. */
  needs: string[];
}
/**
 * The options of `vm.services.add`.
 *
 * @example
 * const service = await vm.services.add("web", "npm start", { port: 3000, env: { DEBUG: "1" } });
 */
interface ServiceAddOptions {
  /** The TCP port the service listens on. */
  port?: number;
  /** The working directory; the home directory by default. */
  dir?: string;
  /** The environment variables of the service. */
  env?: Record<string, string>;
  /** The services that must run before this one starts. */
  needs?: string[];
  /** The leader's first signal at a stop: `TERM` by default, or `INT` for a fast shutdown. */
  stopSignal?: "TERM" | "INT";
  /** The longest wait in seconds for the port to accept connections; 60 by default. */
  timeout?: number;
  /** Cancels the add request. */
  signal?: AbortSignal;
}
/**
 * The sleep policy of one SVM.
 *
 * @example
 * const sleep = await vm.sleep.set({ mode: "off" });
 * console.log(sleep.mode);
 */
declare class SvmSleep {
  #private;
  /**
   * @internal
   */
  constructor(api: ApiCalls);
  /**
   * Set the sleep policy of the SVM.
   *
   * @example
   * const sleep = await vm.sleep.set({ mode: "timer", after_s: 1800 });
   * console.log(sleep.mode);
   */
  set(body: SleepSet, options?: {
    signal?: AbortSignal;
  }): Promise<Sleep>;
}
/**
 * The sleep policy of an SVM: `auto`, `timer` with `after_s`, or `off`.
 *
 * @example
 * const sleep = await vm.sleep.set({ mode: "off" });
 * console.log(sleep.mode);
 */
type Sleep = components["schemas"]["Sleep"];
/**
 * The settings of `svms.sleep.set`.
 *
 * @example
 * await vm.sleep.set({ mode: "timer", after_s: 1800 });
 */
type SleepSet = components["schemas"]["SleepSet"];
/**
 * The desktop of one SVM, driven by the guest `desktop` program.
 *
 * The view link is full control of the SVM, like the desktop itself.
 *
 * @example
 * await vm.desktop.start({ width: 1280, height: 800 });
 * const view = await vm.desktop.link({ ttl: 900 });
 * console.log(view.url);
 */
declare class Desktop {
  #private;
  /**
   * @internal
   */
  constructor(exec: Exec, presign: (options?: PortPresignOptions) => Promise<PortLink>, readBytes: (path: string, signal?: AbortSignal) => Promise<Uint8Array>);
  /**
   * Start the desktop display and its web view.
   *
   * @example
   * await vm.desktop.start({ width: 1280, height: 800 });
   */
  start(options?: DesktopStartOptions): Promise<void>;
  /**
   * Stop the desktop display and its web view.
   *
   * @example
   * await vm.desktop.stop();
   */
  stop(options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Mint a view link for the desktop web view.
   *
   * The link is full control of the SVM, like the desktop itself. `ttl` is in seconds.
   *
   * @example
   * const view = await vm.desktop.link({ ttl: 900 });
   * console.log(view.url);
   */
  link(options?: {
    ttl?: number;
    signal?: AbortSignal;
  }): Promise<PortShare>;
  /**
   * Take a screenshot of the desktop as PNG bytes.
   *
   * @example
   * const png = await vm.desktop.screenshot();
   * console.log(png.length);
   */
  screenshot(options?: {
    signal?: AbortSignal;
  }): Promise<Uint8Array>;
  /**
   * Click at a pixel.
   *
   * @example
   * await vm.desktop.click(500, 300, { button: "right", double: true });
   */
  click(x: number, y: number, options?: DesktopClickOptions): Promise<void>;
  /**
   * Move the pointer to a pixel.
   *
   * @example
   * await vm.desktop.move(500, 300);
   */
  move(x: number, y: number, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Drag from one pixel to another.
   *
   * @example
   * await vm.desktop.drag([100, 100], [400, 300]);
   */
  drag(from: [number, number], to: [number, number], options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Scroll by whole steps.
   *
   * @example
   * await vm.desktop.scroll({ dy: 3 });
   */
  scroll(options?: DesktopScrollOptions): Promise<void>;
  /**
   * Type text into the focused window.
   *
   * @example
   * await vm.desktop.type("Hello");
   */
  type(text: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Press one key chord, such as `ctrl` then `l`.
   *
   * @example
   * await vm.desktop.press(["ctrl", "l"]);
   */
  press(keys: string[], options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Read the pointer position.
   *
   * @example
   * const { x, y } = await vm.desktop.cursor();
   * console.log(x, y);
   */
  cursor(options?: {
    signal?: AbortSignal;
  }): Promise<CursorPosition>;
  /**
   * Launch a GUI program on the desktop and return its pid.
   *
   * @example
   * const pid = await vm.desktop.launch(["xterm"]);
   * console.log(pid);
   */
  launch(command: string | string[], options?: {
    signal?: AbortSignal;
  }): Promise<number>;
}
interface BrowserHost {
  exec: Exec;
  fetch: typeof fetch;
  token: (origin: string) => Promise<string>;
}
interface PlaywrightChromiumLike {
  connectOverCDP(url: string, options?: {
    headers?: Record<string, string>;
  }): Promise<unknown>;
}
interface PlaywrightCoreLike {
  chromium: PlaywrightChromiumLike;
}
/**
 * The browser of one SVM, driven by the guest `browser` program.
 *
 * @example
 * const cdp = await vm.browser.cdp();
 * console.log(cdp.url);
 */
declare class Browser {
  #private;
  /**
   * @internal
   */
  constructor(host: BrowserHost, loadPlaywright?: () => Promise<PlaywrightCoreLike>);
  /**
   * Start (or reuse) Chromium with the DevTools protocol and return its address.
   *
   * `headed` shows the same Chromium on the desktop, starting it first.
   *
   * @example
   * const cdp = await vm.browser.cdp({ headed: true });
   * console.log(cdp.url);
   */
  cdp(options?: {
    headed?: boolean;
    signal?: AbortSignal;
  }): Promise<{
    url: string;
  }>;
  /**
   * Start (or reuse) the Playwright MCP server over streamable HTTP and return its address.
   *
   * @example
   * const mcp = await vm.browser.mcp();
   * console.log(mcp.url);
   */
  mcp(options?: {
    signal?: AbortSignal;
  }): Promise<{
    url: string;
  }>;
  /**
   * Stop the Chromium and the MCP server.
   *
   * @example
   * await vm.browser.stop();
   */
  stop(options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Connect Playwright to the Chromium of this SVM over CDP.
   *
   * `playwright-core` is an optional peer dependency; install it to use this method.
   * The DevTools address is read from `GET /json/version` and rewritten to the preview
   * host (`wss://9222-<id>.<domain>/devtools/browser/<id>`), with a token exchanged for
   * the preview host in the `Authorization` and `X-Si-Authorization` headers, so the
   * connection works from outside the SVM.
   *
   * @example
   * const browser = await vm.browser.connect({ headed: true });
   * const page = await browser.newPage();
   * await page.goto("https://example.com");
   */
  connect(options?: BrowserConnectOptions): Promise<Browser$1>;
}
/**
 * The pointer position on the desktop.
 *
 * @example
 * const { x, y } = await vm.desktop.cursor();
 * console.log(x, y);
 */
interface CursorPosition {
  /** The horizontal pixel. */
  x: number;
  /** The vertical pixel. */
  y: number;
}
/**
 * The options of `vm.desktop.start`.
 *
 * @example
 * await vm.desktop.start({ width: 1280, height: 800 });
 */
interface DesktopStartOptions {
  /** The width in pixels; 1280 by default. */
  width?: number;
  /** The height in pixels; 800 by default. */
  height?: number;
  /** Cancels the start request. */
  signal?: AbortSignal;
}
/**
 * The options of `vm.desktop.click`.
 *
 * @example
 * await vm.desktop.click(500, 300, { button: "right", double: true });
 */
interface DesktopClickOptions {
  /** The mouse button; `left` by default. */
  button?: "left" | "middle" | "right";
  /** Click twice. */
  double?: boolean;
  /** Cancels the click request. */
  signal?: AbortSignal;
}
/**
 * The options of `vm.desktop.scroll`.
 *
 * @example
 * await vm.desktop.scroll({ dy: 3 });
 */
interface DesktopScrollOptions {
  /** The horizontal steps; positive is right. */
  dx?: number;
  /** The vertical steps; positive is down. */
  dy?: number;
  /** Cancels the scroll request. */
  signal?: AbortSignal;
}
/**
 * The options of `vm.browser.connect`.
 *
 * @example
 * const browser = await vm.browser.connect({ headed: true });
 * const page = await browser.newPage();
 */
interface BrowserConnectOptions {
  /** Show the browser on the desktop (starting it first). */
  headed?: boolean;
  /** Cancels the connect requests. */
  signal?: AbortSignal;
}
/**
 * One persistent terminal of an SVM, kept running by the guest `terminal` program.
 *
 * Detaching (`TerminalStream.close`) leaves it running; `kill` ends its program and
 * `remove` deletes an exited terminal.
 *
 * @example
 * const terminal = await vm.terminals.create({ name: "dev", command: "npm run dev" });
 * await terminal.send("npm test");
 * console.log(await terminal.read());
 */
declare class Terminal {
  #private;
  /** The terminal name. */
  readonly name: string;
  /** The terminal as last read from the guest program. */
  info: TerminalInfo;
  /**
   * @internal
   */
  constructor(exec: Exec, connect: (name: string, signal?: AbortSignal) => Promise<TerminalStream>, info: TerminalInfo);
  /**
   * Read the screen and history of the terminal as text.
   *
   * @example
   * console.log(await terminal.read({ lines: 50 }));
   */
  read(options?: {
    lines?: number;
    signal?: AbortSignal;
  }): Promise<string>;
  /**
   * Paste text into the terminal and press enter.
   *
   * @example
   * await terminal.send("npm test");
   */
  send(text: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Press keys in the terminal, such as `enter`, `ctrl+c` or `up`.
   *
   * @example
   * await terminal.keys(["ctrl+c"]);
   */
  keys(keys: string[], options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Wait until the terminal is idle, or until the output text is printed.
   *
   * @example
   * await terminal.wait({ output: "ready", timeout: 60 });
   */
  wait(options?: TerminalWaitOptions): Promise<void>;
  /**
   * End the program of the terminal.
   *
   * @example
   * await terminal.kill();
   */
  kill(options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Remove an exited terminal.
   *
   * @example
   * await terminal.remove();
   */
  remove(options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Attach to the terminal as a byte stream; closing the stream detaches.
   *
   * @example
   * const stream = await terminal.attach();
   * stream.write("ls\r");
   * stream.close();
   */
  attach(options?: {
    signal?: AbortSignal;
  }): Promise<TerminalStream>;
}
/**
 * The persistent terminals of one SVM, kept by the guest `terminal` program.
 *
 * @example
 * const terminal = await vm.terminals.create({ name: "dev", command: "npm run dev" });
 * await terminal.send("echo ready");
 */
declare class Terminals {
  #private;
  /**
   * @internal
   */
  constructor(exec: Exec, connect: (name: string, signal?: AbortSignal) => Promise<TerminalStream>);
  /**
   * Create a terminal and read it back.
   *
   * A string command runs through `bash -c`; a list is the program and its arguments.
   * Without a command the terminal starts a login shell.
   *
   * @example
   * const terminal = await vm.terminals.create({ name: "dev", command: ["claude"] });
   * console.log(terminal.info.state);
   */
  create(options?: TerminalCreateOptions): Promise<Terminal>;
  /**
   * List the persistent terminals, optionally only those carrying a label.
   *
   * @example
   * for (const terminal of await vm.terminals.list({ label: { team: "core" } })) {
   *   console.log(terminal.name, terminal.state);
   * }
   */
  list(options?: {
    label?: Record<string, string>;
    signal?: AbortSignal;
  }): Promise<TerminalInfo[]>;
  /**
   * Get one terminal by name as a handle.
   *
   * @example
   * const terminal = await vm.terminals.get("dev");
   * console.log(await terminal.read());
   */
  get(name: string, options?: {
    signal?: AbortSignal;
  }): Promise<Terminal>;
  /**
   * Attach to a terminal by name as a byte stream; a missing name creates it with a login shell.
   *
   * @example
   * const stream = await vm.terminals.attach("dev");
   * stream.write("ls\r");
   * stream.close();
   */
  attach(name: string, options?: {
    signal?: AbortSignal;
  }): Promise<TerminalStream>;
}
/**
 * The state of a persistent terminal: `running`, or `exited` when its program ended.
 *
 * @example
 * const terminal = await vm.terminals.get("dev");
 * if (terminal.info.state === "running") console.log(terminal.info.command);
 */
type TerminalState = "running" | "exited";
/**
 * One persistent terminal, as the guest `terminal` program reports it.
 *
 * @example
 * const terminals = await vm.terminals.list();
 * console.log(terminals[0]?.name, terminals[0]?.command);
 */
interface TerminalInfo {
  /** The terminal name. */
  name: string;
  /** The program and its arguments, as an argv array. */
  command: string[];
  /** Whether the program runs or has exited. */
  state: TerminalState;
  /** The exit code, or `null` while it runs. */
  exitCode: number | null;
  /** The labels of the terminal. */
  labels: Record<string, string>;
  /** The creation time, as Unix epoch milliseconds. */
  createdMs: number;
}
/**
 * The options of `vm.terminals.create`.
 *
 * @example
 * const terminal = await vm.terminals.create({ name: "dev", command: ["claude"], cwd: "/home/user/app" });
 */
interface TerminalCreateOptions {
  /** The terminal name; the program picks one when omitted. */
  name?: string;
  /** A shell script run with `bash -c`, or a program and its arguments; a login shell by default. */
  command?: string | string[];
  /** The absolute working directory; the home directory by default. */
  cwd?: string;
  /** The labels of the terminal, for `vm.terminals.list({ label })`. */
  labels?: Record<string, string>;
  /** Cancels the create request. */
  signal?: AbortSignal;
}
/**
 * The options of `Terminal.wait`.
 *
 * `timeout` is in seconds.
 *
 * @example
 * await terminal.wait({ output: "ready", timeout: 60 });
 */
interface TerminalWaitOptions {
  /** Wait until this text is printed. */
  output?: string;
  /** The longest time to wait in seconds, rounded up to whole seconds. */
  timeout?: number;
  /** Cancels the wait. */
  signal?: AbortSignal;
}
/**
 * An attached persistent terminal: a byte stream that detaches without ending the program.
 *
 * Obtain one from `Terminal.attach`; closing it detaches.
 *
 * @example
 * const stream = await terminal.attach();
 * stream.write("ls\r");
 * for await (const bytes of stream) console.log(new TextDecoder().decode(bytes));
 * stream.close();
 */
interface TerminalStream extends AsyncIterable<Uint8Array> {
  /** Send input bytes, or text encoded as UTF-8. Input before open is queued. */
  write(data: string | Uint8Array): void;
  /** Resize the pseudo-terminal. */
  resize(cols: number, rows: number): void;
  /** Detach; the terminal keeps running. */
  close(): void;
}
/**
 * The connections attached to one SVM.
 *
 * @example
 * const detail = await vm.connections.attach("github");
 * console.log(detail.connections);
 */
declare class SvmConnections {
  #private;
  /**
   * @internal
   */
  constructor(api: ApiCalls);
  /**
   * Attach one connection to the SVM, by id or name.
   *
   * @example
   * await vm.connections.attach("github");
   */
  attach(name: string, options?: {
    signal?: AbortSignal;
  }): Promise<SvmDetail$1>;
  /**
   * Detach one connection from the SVM, by id or name.
   *
   * @example
   * await vm.connections.detach("github");
   */
  detach(name: string, options?: {
    signal?: AbortSignal;
  }): Promise<SvmDetail$1>;
  /**
   * Older name of {@link attach}: attach one connection to the SVM by id or name.
   *
   * @example
   * await vm.connections.add("github");
   */
  add(name: string, options?: {
    signal?: AbortSignal;
  }): Promise<SvmDetail$1>;
  /**
   * Older name of {@link detach}: detach one connection from the SVM by id or name.
   *
   * @example
   * await vm.connections.remove("github");
   */
  remove(name: string, options?: {
    signal?: AbortSignal;
  }): Promise<SvmDetail$1>;
}
/**
 * One SVM with its inbox, ports, connections and the permissions of its own identity.
 *
 * @example
 * const detail = await vm.connections.add("github");
 * console.log(detail.connections);
 */
type SvmDetail$1 = components["schemas"]["SvmDetail"];
type ForkSvm = (settings: Omit<SvmCreateOptions, "fork_of">, options?: {
  signal?: AbortSignal;
}) => Promise<Svm>;
/**
 * A handle of one SVM: its data, lifecycle, and its exec, files, jobs, ports,
 * grants, services, terminals and snapshots.
 *
 * Obtain one from `si.svms`; the handle is refreshed in place by its methods.
 *
 * @example
 * const vm = await si.svms.create({ name: "build-1" });
 * const { exitCode, stdout } = await vm.exec("echo hi");
 * await vm.files.write("/home/user/note.txt", "hello");
 * await vm.stop();
 */
export declare class Svm {
  #private;
  /** The full API model of the SVM. */
  data: SvmData;
  /** Run a program, or stream its output. */
  readonly exec: Exec;
  /** Read, write, list and watch files. */
  readonly files: Files;
  /** Start, list, wait on and read jobs. */
  readonly jobs: Jobs;
  /** Open, close and presign ports. */
  readonly ports: Ports;
  /** Mint and revoke SVM API grants (exchanged access tokens). */
  readonly grants: Grants;
  /** Capture the disk of the SVM. */
  readonly snapshots: SvmSnapshots;
  /** Schedule commands, inbox messages and snapshots of the SVM. */
  readonly schedules: SvmSchedules;
  /** The email inbox of the SVM, its Telegram bot and webhook. */
  readonly inbox: SvmInbox;
  /** Send messages into the inbox of the SVM. */
  readonly messages: SvmMessages;
  /** The connections attached to the SVM. */
  readonly connections: SvmConnections;
  /** The sleep policy of the SVM. */
  readonly sleep: SvmSleep;
  /** The supervised services of the SVM. */
  readonly services: Services;
  /** The persistent terminals of the SVM. */
  readonly terminals: Terminals;
  /** The coding agents of the SVM: run, follow, interrupt and resume sessions. */
  readonly agents: Agents;
  /** The desktop of the SVM: start, view link, screenshot and input. */
  readonly desktop: Desktop;
  /** The browser of the SVM: CDP, MCP and a Playwright connection. */
  readonly browser: Browser;
  /**
   * @internal
   */
  constructor(client: HttpClient, data: SvmData, forkSvm: ForkSvm);
  /** The SVM id. */
  get id(): string;
  /** The SVM name, or `null` when it has none. */
  get name(): string | null;
  /** The reported runtime state. */
  get state(): SvmData["state"];
  /** The origin of the SVM API, `https://<id>.slashinfra.dev`. */
  get url(): string;
  /**
   * The host name of the SVM, such as `quiet-otter-k4m2.slashinfra.dev`.
   *
   * @example
   * console.log(vm.host);
   */
  get host(): string;
  /**
   * Read the SVM again from the API.
   *
   * @example
   * await vm.refresh();
   * console.log(vm.state);
   */
  refresh(options?: {
    signal?: AbortSignal;
  }): Promise<Svm>;
  /**
   * Start the SVM, or wake it.
   *
   * @example
   * await vm.start();
   */
  start(options?: {
    signal?: AbortSignal;
  }): Promise<Svm>;
  /**
   * Stop the SVM, keeping its disk.
   *
   * @example
   * await vm.stop();
   */
  stop(options?: {
    signal?: AbortSignal;
  }): Promise<Svm>;
  /**
   * Pause the SVM, keeping its memory checkpoint.
   *
   * @example
   * await vm.pause();
   */
  pause(options?: {
    signal?: AbortSignal;
  }): Promise<Svm>;
  /**
   * Mark the SVM for deletion.
   *
   * @example
   * await vm.delete();
   */
  delete(options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * Delete the SVM when an `await using` block ends; a missing SVM is already gone.
   *
   * @example
   * await using vm = await si.svms.create();
   */
  [Symbol.asyncDispose](): Promise<void>;
  /**
   * Create a new SVM from a snapshot of this one's disk as of now; running programs and memory do not
   * carry over.
   *
   * @example
   * const forked = await vm.fork({ name: "build-2" });
   */
  fork(settings?: Omit<SvmCreateOptions, "fork_of">, options?: {
    signal?: AbortSignal;
  }): Promise<Svm>;
  /**
   * Change the settings of the SVM.
   *
   * @example
   * await vm.update({ labels: { team: "core" }, concurrency: 32 });
   */
  update(settings: SvmUpdate, options?: {
    signal?: AbortSignal;
  }): Promise<Svm>;
  /**
   * Add the settings of a profile to the SVM; nothing is removed.
   *
   * @example
   * const { added } = await vm.applyProfile("web-team");
   */
  applyProfile(profile: string, options?: {
    signal?: AbortSignal;
  }): Promise<SvmAppliedProfile>;
  /**
   * Return one page of what the SVM did, newest first.
   *
   * @example
   * const page = await vm.activity({ limit: 60 });
   * console.log(page.next_cursor);
   */
  activity(options?: {
    from?: number;
    to?: number;
    limit?: number;
    cursor?: string;
    signal?: AbortSignal;
  }): Promise<ActivityPage>;
  /**
   * Wait until the SVM reaches a state, up to an optional deadline.
   *
   * `timeout` is the overall deadline in seconds; without it the wait runs
   * until the SVM reaches the state. At the deadline the refreshed handle is
   * returned instead of an error.
   *
   * @example
   * await vm.wait("running", { timeout: 120 });
   */
  wait(state: Exclude<SvmData["state"], "unknown">, options?: {
    timeout?: number;
    signal?: AbortSignal;
  }): Promise<Svm>;
}
/**
 * The full API model of an SVM, as the API returns it.
 *
 * It is the `data` of an {@link Svm} handle.
 *
 * @example
 * const vm = await new Slashinfra({ apiKey: "si_key_..." }).svms.get("build-1");
 * const data: SvmData = vm.data;
 * console.log(data.memory_mib);
 */
type SvmData = components["schemas"]["Svm"] & {
  /** The host name of the SVM. */
  host?: string;
};
/**
 * The API model of the settings of `svms.create`.
 *
 * @example
 * const body: SvmCreate = { name: "build-1", memory_mib: 4096, ttl_s: 86400 };
 */
type SvmCreate = components["schemas"]["SvmCreate"];
/**
 * The settings of `svms.create`.
 *
 * `profile` is shorthand for the API's `profile_id`; every duration is in
 * seconds and the SDK sends the API's whole seconds.
 *
 * @example
 * await svms.create({ name: "build-1", profile: "worker", ttl: 86_400 });
 */
interface SvmCreateOptions extends Omit<SvmCreate, "ttl_s" | "get_or_create" | "github"> {
  /** The workload profile to copy, by id or by name; shorthand for `profile_id`. */
  profile?: string;
  /** The lifetime of the SVM in seconds, rounded up to whole seconds; it lives until deleted without one. */
  ttl?: number;
  /** Create from this registry image; creates the snapshot first. */
  image?: string;
  /** Create from this archive path or binary file object; creates the snapshot first. */
  archive?: ArchiveInput;
}
/**
 * The settings of `svms.getOrCreate`.
 *
 * A plain create that failed with a taken name answers `409 name_taken`;
 * this create returns the SVM that already has the name instead.
 *
 * @example
 * const vm = await si.svms.getOrCreate({ name: "build-1", profile: "worker" });
 */
type SvmGetOrCreateOptions = SvmCreateOptions & {
  name: string;
};
/**
 * The settings of `svms.update`.
 *
 * @example
 * await vm.update({ labels: { team: "core" } });
 */
type SvmUpdate = Omit<components["schemas"]["SvmUpdate"], "github">;
/**
 * One event of a minute of activity: a wake, a sleep or a crash.
 *
 * @example
 * const page = await vm.activity({ limit: 60 });
 * console.log(page.items[0]?.events[0]?.type);
 */
type ActivityEvent = components["schemas"]["ActivityEvent"];
/**
 * One host that the SVM tried to reach in a minute.
 *
 * @example
 * const page = await vm.activity({ limit: 60 });
 * console.log(page.items[0]?.hosts[0]?.name);
 */
type ActivityHost = components["schemas"]["ActivityHost"];
/**
 * One minute of activity of an SVM.
 *
 * @example
 * const page = await vm.activity({ limit: 60 });
 * console.log(page.items[0]?.at_ms);
 */
type ActivityItem = components["schemas"]["ActivityItem"];
/**
 * One page of what an SVM did, newest first.
 *
 * @example
 * const page = await vm.activity({ limit: 60 });
 * console.log(page.next_cursor);
 */
type ActivityPage = components["schemas"]["ActivityPage"];
/**
 * What applying a profile added and changed, as `<kind>:<name>`.
 *
 * @example
 * const applied: SvmAppliedProfile = { added: ["connection:github"], changed: [] };
 */
type SvmAppliedProfile = components["schemas"]["SvmAppliedProfile"];
/**
 * The options of `si.svms.list`.
 *
 * @example
 * for await (const vm of si.svms.list({ label: { team: "core" }, limit: 50 })) {
 *   console.log(vm.id);
 * }
 */
interface SvmListOptions {
  /** Label filters, encoded as `label.<key>=<value>` and ANDed. */
  label?: Record<string, string>;
  /** The page size, from 1 to 200. */
  limit?: number;
  /** The project id or name; the client's project when omitted. */
  project?: string;
  /** Cancels the listing. */
  signal?: AbortSignal;
}
/**
 * The SVMs of the client's project.
 *
 * @example
 * const vm = await si.svms.create({ name: "build-1" });
 */
declare class Svms {
  #private;
  /**
   * @internal
   */
  constructor(client: HttpClient, project?: string);
  /**
   * Create an SVM.
   *
   * A taken name answers `409 name_taken` and the request is never retried;
   * use {@link Svms.getOrCreate} to get the existing SVM instead. The answer
   * is read once from the API as a full handle. `ttl` is in seconds.
   *
   * @example
   * const vm = await si.svms.create({ name: "build-1", memory_mib: 4096, ttl: 86_400 });
   */
  create(settings?: SvmCreateOptions, options?: {
    signal?: AbortSignal;
  }): Promise<Svm>;
  /**
   * Get the SVM with that name, or create it.
   *
   * The request may be retried safely: it creates the named SVM at most once.
   * `ttl` is in seconds.
   *
   * @example
   * const vm = await si.svms.getOrCreate({ name: "build-1", profile: "worker" });
   */
  getOrCreate(settings: SvmGetOrCreateOptions, options?: {
    signal?: AbortSignal;
  }): Promise<Svm>;
  /**
   * Get an SVM by its id, name or host.
   *
   * @example
   * const vm = await si.svms.get("build-1");
   */
  get(ref: string, options?: {
    project?: string;
    signal?: AbortSignal;
  }): Promise<Svm>;
  /**
   * Mark an SVM for deletion.
   *
   * @example
   * await si.svms.delete("6f1c0f0e8a");
   */
  delete(id: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  /**
   * List the SVMs, a page at a time.
   *
   * @example
   * for await (const vm of si.svms.list({ label: { team: "core" } })) {
   *   console.log(vm.name);
   * }
   */
  list(options?: SvmListOptions): AsyncIterable<Svm>;
}
/**
 * The options of {@link Slashinfra}.
 *
 * Every option falls back to its environment variable or its default.
 *
 * @example
 * const si = new Slashinfra({ apiKey: "si_key_...", project: "staging", timeout: 30 });
 */
interface SlashinfraOptions {
  /** The API key, `si_key_<client id>.<secret>`; defaults to `SI_API_KEY`. A missing or old key fails at the first request; inside an SVM with neither, the workload identity is used. */
  apiKey?: string;
  /** The project id or name; defaults to `SI_PROJECT`, else the key's default project. */
  project?: string;
  /** The API base URL; defaults to `SI_BASE_URL`, `SI_API_URL` or the CLI config's `api_url`, else `https://api.slashinfra.com`. */
  baseUrl?: string;
  /** The fetch implementation; defaults to the global `fetch`. */
  fetch?: typeof fetch;
  /** The timeout of one API request in seconds; 60 by default. */
  timeout?: number;
  /** The retries of an idempotent request; 2 by default. */
  maxRetries?: number;
}
/**
 * The SlashInfra API client: SVMs and their resources, projects,
 * profiles, snapshots, secrets, SSH keys and usage.
 *
 * @example
 * import { Slashinfra } from "slashinfra";
 *
 * const si = new Slashinfra(); // SI_API_KEY, SI_PROJECT from the environment
 * const vm = await si.svms.create({ name: "user-ada" });
 * const { stdout } = await vm.exec("echo hi");
 * console.log(stdout);
 */
export declare class Slashinfra {
  #private;
  /** The SVMs of the client's project. */
  readonly svms: Svms;
  /** The projects of the organization. */
  readonly projects: Projects;
  /** The profiles of the client's project. */
  readonly profiles: Profiles;
  /** The snapshots of the client's project. */
  readonly snapshots: Snapshots;
  /** Archive uploads for snapshots. */
  readonly uploads: Uploads;
  /** The secrets of the client's project. */
  readonly secrets: Secrets;
  /** The SSH keys of the organization. */
  readonly sshKeys: SshKeys;
  /** The usage of the organization. */
  readonly usage: UsageResource;
  /** The agent sessions of the organization. */
  readonly agentSessions: AgentSessions;
  /** The audit log of the organization. */
  readonly audit: Audit;
  /** Commands, jobs and files across SVMs. */
  readonly commands: Commands;
  /** The connections of the organization. */
  readonly connections: Connections;
  /** The API key of this client. */
  readonly keys: Keys;
  /** The MCP connections of the signed-in person. */
  readonly mcpConnections: McpConnections;
  /** The console sessions and CLI and agent logins of the signed-in person. */
  readonly sessions: Sessions;
  /** The toolset catalog. */
  readonly toolsets: Toolsets;
  /** The calling SVM itself, for a key that belongs to an SVM. */
  readonly self: SelfResource;
  /**
   * Create a client.
   *
   * @param options - The API key, project, base URL, fetch, timeout and retries.
   *
   * @example
   * const si = new Slashinfra({ apiKey: "si_key_...", project: "staging" });
   */
  constructor(options?: SlashinfraOptions);
  /**
   * Return the organization and key of this client's API key.
   *
   * @example
   * const whoami = await si.whoami();
   * if ("org" in whoami) console.log(whoami.org);
   */
  whoami(options?: {
    signal?: AbortSignal;
  }): Promise<Whoami>;
  /**
   * Call any API operation with typed path, query and body parameters.
   *
   * @example
   * const vm = await si.request("GET", "/svms/{ref}", {
   *   params: { ref: "build-1" },
   *   query: { project: "staging" },
   * });
   * console.log(vm.id);
   */
  request<P extends RequestPath, M extends RequestMethod<P>>(method: M, path: P, options?: RequestOptions<P, M>): Promise<RequestResult<P, M>>;
  /**
   * Return a view of the client fixed to one project.
   *
   * Every resource of the view belongs to that project and its methods have no
   * `project` option, so a missed argument cannot reach another tenant. The
   * view prevents mistakes in the platform's code, not a leaked key: the key
   * is still organization-wide until keys can be created by API.
   *
   * @example
   * const acme = si.project("acme");
   * const vm = await acme.svms.getOrCreate({ name: "user-ada" });
   * await acme.secrets.create({ name: "anthropic", value });
   */
  project(name: string): ProjectClient;
}
/**
 * The SVMs of a {@link ProjectClient}'s project.
 */
interface ProjectSvms {
  create(settings?: Omit<SvmCreateOptions, "project">, options?: {
    signal?: AbortSignal;
  }): Promise<Svm>;
  getOrCreate(settings: Omit<SvmGetOrCreateOptions, "project">, options?: {
    signal?: AbortSignal;
  }): Promise<Svm>;
  /** Get an SVM of the project by its id, name or host. */
  get(ref: string, options?: {
    signal?: AbortSignal;
  }): Promise<Svm>;
  delete(id: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  list(options?: Omit<SvmListOptions, "project">): AsyncIterable<Svm>;
}
/**
 * The profiles of a {@link ProjectClient}'s project.
 */
interface ProjectProfiles {
  list(options?: {
    signal?: AbortSignal;
  }): Promise<Profile[]>;
  get(ref: string, options?: {
    signal?: AbortSignal;
  }): Promise<Profile>;
  create(body: Omit<ProfileCreate, "project">, options?: {
    signal?: AbortSignal;
  }): Promise<Profile>;
  update(ref: string, body: ProfileUpdate, options?: {
    signal?: AbortSignal;
  }): Promise<Profile>;
  delete(ref: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
}
type WithoutProject<T> = T extends unknown ? Omit<T, "project"> : never;
/**
 * The connections of a {@link ProjectClient}'s project.
 */
interface ProjectConnections {
  list(options?: {
    provider?: string;
    signal?: AbortSignal;
  }): Promise<Connection[]>;
  get(ref: string, options?: {
    signal?: AbortSignal;
  }): Promise<ConnectionDetail>;
  create(body: WithoutProject<ConnectionCreate>, options?: {
    signal?: AbortSignal;
  }): Promise<ConnectionCreateAnswer | Connection>;
  update(ref: string, body: ConnectionUpdate, options?: {
    signal?: AbortSignal;
  }): Promise<Connection>;
  attach(ref: string, body: ConnectionAttachmentBody, options?: {
    signal?: AbortSignal;
  }): Promise<ConnectionAttachAnswer>;
  detach(ref: string, body: ConnectionAttachmentBody, options?: {
    signal?: AbortSignal;
  }): Promise<ConnectionDetachAnswer>;
  delete(ref: string, options?: {
    signal?: AbortSignal;
  }): Promise<void>;
  reconnect(ref: string, options?: {
    signal?: AbortSignal;
  }): Promise<ConnectionReconnected>;
  repositories(ref: string, options?: {
    signal?: AbortSignal;
  }): Promise<ConnectionRepositoryList>;
  uses(ref: string, options?: {
    cursor?: string;
    signal?: AbortSignal;
  }): Promise<ConnectionUses>;
  wait(id: string, timeout: number): Promise<ConnectionDetail>;
}
/**
 * The usage of a {@link ProjectClient}'s project.
 */
type ProjectUsage = Omit<UsageResource, "get"> & {
  get(options?: {
    from?: string;
    to?: string;
    label?: Record<string, string>;
    signal?: AbortSignal;
  }): Promise<Usage>;
};
/**
 * The agent sessions of a {@link ProjectClient}'s project.
 */
type ProjectAgentSessions = Omit<AgentSessions, "list"> & {
  list(options?: {
    seen?: string;
    signal?: AbortSignal;
  }): Promise<AgentSessionList>;
};
/**
 * A client view fixed to one project: every request it makes carries the
 * project, and no method takes a `project` option.
 *
 * It prevents mistakes in the platform's code, not a leaked key: the key is
 * still organization-wide until keys can be created by API.
 *
 * @example
 * const acme = si.project("acme");
 * const vm = await acme.svms.getOrCreate({ name: "user-ada", fork_of: base });
 * await acme.secrets.create({ name: "anthropic", value });
 * console.log((await acme.usage.get()).totals.running_ms);
 * await acme.accessRules.set([{ from: { role: "worker" }, to: {}, permissions: ["svms:read"] }]);
 */
export declare class ProjectClient {
  /** The SVMs of the project. */
  readonly svms: ProjectSvms;
  /** The profiles of the project. */
  readonly profiles: ProjectProfiles;
  /** The connections of the project. */
  readonly connections: ProjectConnections;
  /** The snapshots of the project. */
  readonly snapshots: Snapshots;
  /** Archive uploads for snapshots. */
  readonly uploads: Uploads;
  /** The secrets of the project; the preset catalog is not part of the view. */
  readonly secrets: BoundSecrets;
  /** The usage of the project. */
  readonly usage: ProjectUsage;
  /** The agent sessions of the project. */
  readonly agentSessions: ProjectAgentSessions;
  /** The access rules of the project. */
  readonly accessRules: BoundAccessRules;
  /** Commands, jobs and files across SVMs of the project. */
  readonly commands: ProjectCommands;
  /**
   * @internal
   */
  constructor(client: HttpClient, project: string);
}
/**
 * A path of the API, as generated from its OpenAPI document.
 *
 * @example
 * const path: RequestPath = "/svms/{ref}";
 */
type RequestPath = keyof paths;
/**
 * An HTTP method that a API path supports.
 *
 * @example
 * const method: RequestMethod<"/svms/{ref}"> = "GET";
 */
type RequestMethod<P extends RequestPath> = Uppercase<Extract<MethodsAt<P>, string>>;
type Operations = paths[keyof paths];
type Operation = Operations[keyof Operations];
type MethodsAt<P extends RequestPath> = { [M in keyof paths[P]]: paths[P][M] extends {
  responses: unknown;
} ? M : never; }[keyof paths[P]];
type OperationAt<P extends RequestPath, M extends RequestMethod<P>> = Extract<paths[P][Lowercase<M> & keyof paths[P]], Operation>;
type PathParams<O> = O extends {
  parameters: {
    path: infer P;
  };
} ? P : never;
type QueryParams<O> = O extends {
  parameters: {
    query?: infer Q;
  };
} ? Q : never;
type BodyParams<O> = O extends {
  requestBody?: {
    content: {
      "application/json": infer B;
    };
  };
} ? B : never;
type SuccessResponses<O> = O extends {
  responses: infer R;
} ? { [K in keyof R]: K extends number ? (`${K}` extends `2${string}` ? R[K] : never) : never; }[keyof R] : never;
type ResponseBody<R> = R extends {
  content: infer C;
} ? C extends {
  "application/json": infer B;
} ? B : C extends {
  "text/plain": infer B;
} ? B : C extends {
  "application/octet-stream": unknown;
} ? Uint8Array : void : void;
/**
 * The options of {@link Slashinfra.request}: path parameters, query parameters
 * and a JSON body, typed by the operation at that path and method.
 *
 * @example
 * await si.request("GET", "/svms/{ref}", { params: { ref: "build-1" } });
 */
interface RequestOptions<P extends RequestPath, M extends RequestMethod<P>> {
  /** The values of the `{name}` placeholders in the path. */
  params?: PathParams<OperationAt<P, M>>;
  /** The query parameters of the operation. */
  query?: QueryParams<OperationAt<P, M>>;
  /** The JSON body of the operation. */
  body?: BodyParams<OperationAt<P, M>>;
  /** Cancels the request. */
  signal?: AbortSignal;
}
/**
 * The parsed answer of {@link Slashinfra.request}, typed by the operation's
 * first successful response.
 *
 * @example
 * const vm: RequestResult<"/svms/{ref}", "GET"> = await si.request("GET", "/svms/{ref}", {
 *   params: { ref: "build-1" },
 * });
 */
type RequestResult<P extends RequestPath, M extends RequestMethod<P>> = ResponseBody<SuccessResponses<OperationAt<P, M>>>;
/** The named permissions of an API key and of an SVM access rule, in canonical order. */
export declare const PERMISSIONS: readonly ["svms:read", "svms:create", "svms:write", "svms:exec", "svms:delete", "svms:snapshot", "messages:send", "messages:read", "messages:write", "snapshots:read", "snapshots:write", "secrets:read", "secrets:write", "profiles:read", "profiles:write", "schedules:read", "schedules:write", "databases:read", "databases:write", "projects:read", "projects:write", "access_rules:write", "keys:write", "ssh_keys:write", "connections:read", "connections:write", "connections:use", "usage:read", "audit:read", "infrastructure:write"];
/**
 * One named permission.
 *
 * @example
 * const permission: Permission = "svms:read";
 */
type Permission = (typeof PERMISSIONS)[number];
/** The fields of a {@link SlashinfraError}. */
interface SlashinfraErrorOptions {
  /** The HTTP status, or 0 for a client-side error. */
  status: number;
  /** The stable code of the error, from the error catalog when known. */
  code: string;
  /** The one-sentence description of what happened. */
  summary: string;
  /** The immediate fix, when one is known. */
  fix?: string | undefined;
  /** The permanent fix, when there is one. */
  prevent?: string | undefined;
  /** A docs page for the error. */
  docs?: string | undefined;
  /** The request field the error is about, when the API sent one. */
  field?: string | undefined;
  /** The API's reference id for the request, when it sent one. */
  requestId?: string | undefined;
  /** The `Retry-After` delay in seconds, when the API sent one. */
  retryAfter?: number | undefined;
}
/**
 * An error returned by SlashInfra, or raised before a request when the client
 * has no API key.
 *
 * @example
 * try {
 *   await new Slashinfra({ apiKey: "si_key_..." }).whoami();
 * } catch (error) {
 *   if (error instanceof SlashinfraError) console.log(error.status, error.code, error.fix);
 * }
 */
export declare class SlashinfraError extends Error {
  /** The HTTP status, or 0 for a client-side error. */
  readonly status: number;
  /** The stable code of the error, from the error catalog when known. */
  readonly code: string;
  /** The one-sentence description of what happened. */
  readonly summary: string;
  /** The immediate fix, when one is known. */
  readonly fix: string | undefined;
  /** The permanent fix, when there is one. */
  readonly prevent: string | undefined;
  /** A docs page for the error; always set. */
  readonly docs: string;
  /** The request field the error is about, when the API sent one. */
  readonly field: string | undefined;
  /** The API's reference id for the request, when it sent one. */
  readonly requestId: string | undefined;
  /** The `Retry-After` delay in seconds, when the API sent one. */
  readonly retryAfter: number | undefined;
  /**
   * Create an error.
   *
   * @example
   * throw new SlashinfraError({ status: 404, code: "not_found", summary: "The SVM does not exist." });
   */
  constructor(options: SlashinfraErrorOptions);
}
/**
 * A 401 answer: the key is missing, invalid, expired, or revoked.
 *
 * @example
 * catch (error) {
 *   if (error instanceof AuthenticationError) console.log("check SI_API_KEY");
 * }
 */
export declare class AuthenticationError extends SlashinfraError {}
/**
 * A 403 answer: the key or grant does not admit this request.
 *
 * @example
 * catch (error) {
 *   if (error instanceof PermissionDeniedError) console.log("narrow the grant");
 * }
 */
export declare class PermissionDeniedError extends SlashinfraError {}
/**
 * A 404 answer: the SVM, file, job or other resource does not exist.
 *
 * @example
 * catch (error) {
 *   if (error instanceof NotFoundError) console.log(error.code);
 * }
 */
export declare class NotFoundError extends SlashinfraError {}
/**
 * A 409 answer: the resource is in a state that refuses the change.
 *
 * @example
 * catch (error) {
 *   if (error instanceof ConflictError) console.log(error.summary);
 * }
 */
export declare class ConflictError extends SlashinfraError {}
/**
 * A 412 answer: an `If-Match` or `If-None-Match` condition did not hold.
 *
 * @example
 * catch (error) {
 *   if (error instanceof PreconditionFailedError) {
 *     const file = await vm.files.get("/home/user/notes.txt");
 *     if (file.etag !== null) await vm.files.write("/home/user/notes.txt", "new", { ifMatch: file.etag });
 *   }
 * }
 */
export declare class PreconditionFailedError extends SlashinfraError {}
/**
 * A 429 answer: the request was rate limited.
 *
 * @example
 * catch (error) {
 *   if (error instanceof RateLimitError) console.log("retry later");
 * }
 */
export declare class RateLimitError extends SlashinfraError {}
/**
 * A network failure that stayed after the configured retries.
 *
 * @example
 * catch (error) {
 *   if (error instanceof ConnectionFailedError) console.log(error.summary);
 * }
 */
export declare class ConnectionFailedError extends SlashinfraError {}
/**
 * The wait for a snapshot ran past its timeout; the snapshot keeps running.
 *
 * @example
 * try {
 *   await si.snapshots.create({ image: "postgres:17", timeout: 1 });
 * } catch (error) {
 *   if (error instanceof TimeoutError) console.log(error.message);
 * }
 */
export declare class TimeoutError extends Error {
  constructor(message: string);
}
/**
 * A snapshot import or capture failed.
 *
 * @example
 * try {
 *   await si.snapshots.create({ image: "postgres:17" });
 * } catch (error) {
 *   if (error instanceof SnapshotFailedError) {
 *     console.log(error.code, error.detail, error.snapshot.state);
 *   }
 * }
 */
export declare class SnapshotFailedError extends SlashinfraError {
  /** The last lines of the import log, from the snapshot's `error_detail`. */
  readonly detail: string | null;
  /** The failed snapshot record. */
  readonly snapshot: Snapshot;
  /**
   * Create a failed snapshot error.
   *
   * @example
   * const error = new SnapshotFailedError({ snapshot });
   */
  constructor(options: {
    snapshot: Snapshot;
    summary?: string;
  });
}
/**
 * A webhook delivery whose signature does not match, or is older than the
 * tolerance.
 *
 * @example
 * try {
 *   await verifyWebhook(body, signature, secret);
 * } catch (error) {
 *   if (error instanceof WebhookSignatureError) console.log(error.code);
 * }
 */
export declare class WebhookSignatureError extends SlashinfraError {}
/**
 * Verify the `X-Slashinfra-Signature` of an inbox webhook delivery.
 *
 * The signature is the hex HMAC-SHA256 of `<unix seconds>.<raw body>`, keyed
 * with the webhook secret; each `v1` value of the header may match. A
 * timestamp further than `tolerance` from now is refused, so a captured
 * delivery cannot be replayed.
 *
 * @example
 * const body = await request.text();
 * await verifyWebhook(body, request.headers.get("x-slashinfra-signature") ?? "", secret);
 */
export declare function verifyWebhook(body: string | Uint8Array, signature: string, secret: string, options?: {
  tolerance?: number;
}): Promise<void>;
export type { AccessRule, AccessRuleSet, AccessRules, AccessRulesSet, ActivityEvent, ActivityHost, ActivityItem, ActivityPage, AgentEvent, AgentName, AgentRunOptions, AgentRunResult, AgentSession, AgentSessionInfo, AgentSessionList, AgentState, ArchiveInput, AuditActor, AuditActors, AuditEntry, AuditPage, BrowserConnectOptions, CommandExecOptions, CommandExecResult, CommandExecResults, CommandFailure, CommandReadFileOptions, CommandReadFileResult, CommandStartJobResult, CommandStartJobsOptions, CommandStartJobsResults, CommandStopJobResult, CommandStopJobsOptions, CommandStopJobsResults, CommandWaitJobResult, CommandWaitJobsOptions, CommandWaitJobsResults, CommandWriteFileResult, CommandWriteFilesOptions, CommandWriteFilesResults, Connection, ConnectionApiKeySendAs, ConnectionAttachAnswer, ConnectionAttachment, ConnectionAttachmentBody, ConnectionAttachmentFailure, ConnectionAttachmentTarget, ConnectionAuthorization, ConnectionCreate, ConnectionCreateAnswer, ConnectionDetachAnswer, ConnectionDetail, ConnectionFinish, ConnectionFinishAnswer, ConnectionFinishBody, ConnectionFinishPreview, ConnectionProvider, ConnectionReconnected, ConnectionRepositoryList, ConnectionTailscaleAuthorization, ConnectionUpdate, ConnectionUses, CursorPosition, DesktopClickOptions, DesktopScrollOptions, DesktopStartOptions, Exec, ExecEvent, ExecOptions, ExecResult, ExecStdin, FileEntry, FileHandle, FileWriteOptions, Grant, GrantCreate, GrantOptions, Inbox, InboxIssued, InboxSet, JobInfo, JobRunOptions, JobRunResult, JobStartOptions, JobState, JobWaitOptions, JobWaitResult, KeyWhoami, McpConnection, McpConnectionSave, McpConnectionSaveOptions, Message, MessageAttachment, MessageList, MessageReply, MessageSend, MessageSent, MessageSummary, Permission, PersonWhoami, Port, PortAccess, PortLink, PortOpenOptions, PortPresignOptions, PortShare, PortShareOptions, Preview, Profile, ProfileCreate, ProfileUpdate, Project, ProjectCreate, ProjectUpdate, RequestMethod, RequestOptions, RequestPath, RequestResult, Schedule, ScheduleCreate, ScheduleRun, ScheduleRunStarted, ScheduleUpdate, Secret, SecretCreate, SecretPreset, SecretPresetRule, SecretReplace, SecretUpdate, Service, ServiceAddOptions, ServiceState, Session, SlashinfraErrorOptions, SlashinfraOptions, Sleep, SleepSet, Snapshot, SnapshotCreate, SnapshotCreateFromSourceOptions, SnapshotCreateOptions, SnapshotCreated, SnapshotUpdate, SshKey, SshKeyCreate, SvmAppliedProfile, SvmCreate, SvmCreateOptions, SvmData, SvmDetail, SvmGetOrCreateOptions, SvmListOptions, SvmUpdate, SvmWhoami, TelegramConnect, TelegramConnected, TelegramPairCode, TelegramStatus, TelegramUsersSet, TerminalCreateOptions, TerminalInfo, TerminalState, TerminalStream, TerminalWaitOptions, Toolset, ToolsetList, UploadCreate, UploadCreated, Usage, WatchEvent, Whoami };