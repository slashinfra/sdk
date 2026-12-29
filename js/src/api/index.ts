import { readFileSync } from "node:fs";
import { join } from "node:path";

import { HttpClient, type HttpMethod } from "../http.js";
import { type BoundAccessRules, ProjectAccessRules, Projects } from "./projects.js";
import { Profiles, type Profile, type ProfileCreate, type ProfileUpdate } from "./profiles.js";
import { type BoundSecrets, Secrets } from "./secrets.js";
import { SshKeys } from "./ssh-keys.js";
import { AgentSessions, type AgentSessionList } from "./agent-sessions.js";
import { Audit } from "./audit.js";
import { Commands, type ProjectCommands } from "./commands.js";
import {
  Connections,
  type Connection,
  type ConnectionAttachAnswer,
  type ConnectionAttachmentBody,
  type ConnectionCreate,
  type ConnectionCreateAnswer,
  type ConnectionDetail,
  type ConnectionDetachAnswer,
  type ConnectionReconnected,
  type ConnectionUpdate,
  type ConnectionRepositoryList,
  type ConnectionUses,
} from "./connections.js";
import { Keys, type Whoami } from "./keys.js";
import { McpConnections } from "./mcp-connections.js";
import { Sessions } from "./sessions.js";
import { SelfResource } from "./self.js";
import { Toolsets } from "./toolsets.js";
import { UsageResource, type Usage } from "./usage.js";
import { Snapshots } from "./snapshots.js";
import { Uploads } from "./uploads.js";
import { Svms } from "./svms.js";
import { withSignal } from "./shared.js";
import type { Svm, SvmCreateOptions, SvmGetOrCreateOptions, SvmListOptions } from "../svm/index.js";
import type { paths } from "../generated/api.js";

/**
 * The options of {@link Slashinfra}.
 *
 * Every option falls back to its environment variable or its default.
 *
 * @example
 * const si = new Slashinfra({ apiKey: "si_key_...", project: "staging", timeout: 30 });
 */
export interface SlashinfraOptions {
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
export class Slashinfra {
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

  readonly #client: HttpClient;

  /**
   * Create a client.
   *
   * @param options - The API key, project, base URL, fetch, timeout and retries.
   *
   * @example
   * const si = new Slashinfra({ apiKey: "si_key_...", project: "staging" });
   */
  constructor(options: SlashinfraOptions = {}) {
    const apiKey = options.apiKey ?? readEnv("SI_API_KEY");
    const project = options.project ?? readEnv("SI_PROJECT");
    const baseUrl = (
      options.baseUrl ??
      readEnv("SI_BASE_URL") ??
      readEnv("SI_API_URL") ??
      readConfigApiUrl() ??
      "https://api.slashinfra.com"
    ).replace(/\/+$/u, "");
    const timeout = options.timeout ?? 60;
    const maxRetries = options.maxRetries ?? 2;
    if (!Number.isFinite(timeout) || timeout <= 0) {
      throw new RangeError("timeout must be a positive number of seconds.");
    }
    if (!Number.isInteger(maxRetries) || maxRetries < 0) {
      throw new RangeError("maxRetries must be a whole number, zero or more.");
    }
    this.#client = new HttpClient({
      apiKey,
      project,
      baseUrl,
      timeoutMs: Math.ceil(timeout * 1000),
      maxRetries,
      fetch: options.fetch ?? fetch,
    });
    this.svms = new Svms(this.#client);
    this.projects = new Projects(this.#client);
    this.profiles = new Profiles(this.#client);
    this.snapshots = new Snapshots(this.#client);
    this.uploads = new Uploads(this.#client);
    this.secrets = new Secrets(this.#client);
    this.sshKeys = new SshKeys(this.#client);
    this.usage = new UsageResource(this.#client);
    this.agentSessions = new AgentSessions(this.#client);
    this.audit = new Audit(this.#client);
    this.commands = new Commands(this.#client);
    this.connections = new Connections(this.#client);
    this.keys = new Keys(this.#client);
    this.mcpConnections = new McpConnections(this.#client);
    this.sessions = new Sessions(this.#client);
    this.toolsets = new Toolsets(this.#client);
    this.self = new SelfResource(this.#client);
  }

  /**
   * Return the organization and key of this client's API key.
   *
   * @example
   * const whoami = await si.whoami();
   * if ("org" in whoami) console.log(whoami.org);
   */
  whoami(options?: { signal?: AbortSignal }): Promise<Whoami> {
    return this.#client.call<Whoami>("GET", "/whoami", { ...options });
  }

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
  request<P extends RequestPath, M extends RequestMethod<P>>(
    method: M,
    path: P,
    options?: RequestOptions<P, M>,
  ): Promise<RequestResult<P, M>> {
    const filled = fillPath(path, options?.params);
    return this.#client.call<RequestResult<P, M>>(httpMethod(method.toUpperCase()), filled, {
      ...(options?.query === undefined ? {} : { query: options.query }),
      ...(options?.body === undefined ? {} : { body: options.body }),
      ...withSignal(options?.signal),
    });
  }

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
  project(name: string): ProjectClient {
    return new ProjectClient(this.#client, name);
  }
}

/**
 * The SVMs of a {@link ProjectClient}'s project.
 */
interface ProjectSvms {
  create(
    settings?: Omit<SvmCreateOptions, "project">,
    options?: { signal?: AbortSignal },
  ): Promise<Svm>;
  getOrCreate(
    settings: Omit<SvmGetOrCreateOptions, "project">,
    options?: { signal?: AbortSignal },
  ): Promise<Svm>;
  /** Get an SVM of the project by its id, name or host. */
  get(ref: string, options?: { signal?: AbortSignal }): Promise<Svm>;
  delete(id: string, options?: { signal?: AbortSignal }): Promise<void>;
  list(options?: Omit<SvmListOptions, "project">): AsyncIterable<Svm>;
}

/**
 * The profiles of a {@link ProjectClient}'s project.
 */
interface ProjectProfiles {
  list(options?: { signal?: AbortSignal }): Promise<Profile[]>;
  get(ref: string, options?: { signal?: AbortSignal }): Promise<Profile>;
  create(
    body: Omit<ProfileCreate, "project">,
    options?: { signal?: AbortSignal },
  ): Promise<Profile>;
  update(ref: string, body: ProfileUpdate, options?: { signal?: AbortSignal }): Promise<Profile>;
  delete(ref: string, options?: { signal?: AbortSignal }): Promise<void>;
}

type WithoutProject<T> = T extends unknown ? Omit<T, "project"> : never;

/**
 * The connections of a {@link ProjectClient}'s project.
 */
interface ProjectConnections {
  list(options?: { provider?: string; signal?: AbortSignal }): Promise<Connection[]>;
  get(ref: string, options?: { signal?: AbortSignal }): Promise<ConnectionDetail>;
  create(
    body: WithoutProject<ConnectionCreate>,
    options?: { signal?: AbortSignal },
  ): Promise<ConnectionCreateAnswer | Connection>;
  update(
    ref: string,
    body: ConnectionUpdate,
    options?: { signal?: AbortSignal },
  ): Promise<Connection>;
  attach(
    ref: string,
    body: ConnectionAttachmentBody,
    options?: { signal?: AbortSignal },
  ): Promise<ConnectionAttachAnswer>;
  detach(
    ref: string,
    body: ConnectionAttachmentBody,
    options?: { signal?: AbortSignal },
  ): Promise<ConnectionDetachAnswer>;
  delete(ref: string, options?: { signal?: AbortSignal }): Promise<void>;
  reconnect(ref: string, options?: { signal?: AbortSignal }): Promise<ConnectionReconnected>;
  repositories(ref: string, options?: { signal?: AbortSignal }): Promise<ConnectionRepositoryList>;
  uses(ref: string, options?: { cursor?: string; signal?: AbortSignal }): Promise<ConnectionUses>;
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
  list(options?: { seen?: string; signal?: AbortSignal }): Promise<AgentSessionList>;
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
export class ProjectClient {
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
  constructor(client: HttpClient, project: string) {
    this.svms = new Svms(client, project);
    this.profiles = new Profiles(client, project);
    this.connections = new Connections(client, project);
    this.snapshots = new Snapshots(client, project);
    this.uploads = new Uploads(client, project);
    this.secrets = new Secrets(client, project);
    this.usage = new UsageResource(client, project);
    this.agentSessions = new AgentSessions(client, project);
    const rules = new ProjectAccessRules(client);
    this.accessRules = {
      get: (options) => rules.get(project, options),
      set: (list, options) => rules.set(project, { rules: list }, options),
      put: (name, rule, options) => rules.put(project, name, rule, options),
      delete: (name, options) => rules.delete(project, name, options),
    };
    this.commands = new Commands(client, project);
  }
}

function fillPath(path: string, params: Record<string, unknown> | undefined): string {
  return path.replaceAll(/\{([^}]+)\}/gu, (_segment, name: string) => {
    const value = params?.[name];
    if (value === undefined || value === null) {
      throw new TypeError(`Missing path parameter "${name}".`);
    }
    return encodeURIComponent(pathValue(value));
  });
}

function pathValue(value: unknown): string {
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  throw new TypeError("A path parameter must be a string, a number or a boolean.");
}

function httpMethod(method: string): HttpMethod {
  switch (method) {
    case "GET":
      return "GET";
    case "POST":
      return "POST";
    case "PUT":
      return "PUT";
    case "PATCH":
      return "PATCH";
    case "DELETE":
      return "DELETE";
    default:
      throw new TypeError(`Unsupported HTTP method: ${method}`);
  }
}

function readEnv(name: string): string | undefined {
  if (typeof process === "undefined" || process.env === undefined) {
    return undefined;
  }
  return process.env[name];
}
/**
 * A path of the API, as generated from its OpenAPI document.
 *
 * @example
 * const path: RequestPath = "/svms/{ref}";
 */
export type RequestPath = keyof paths;

/**
 * An HTTP method that a API path supports.
 *
 * @example
 * const method: RequestMethod<"/svms/{ref}"> = "GET";
 */
export type RequestMethod<P extends RequestPath> = Uppercase<Extract<MethodsAt<P>, string>>;

type Operations = paths[keyof paths];
type Operation = Operations[keyof Operations];

type MethodsAt<P extends RequestPath> = {
  [M in keyof paths[P]]: paths[P][M] extends { responses: unknown } ? M : never;
}[keyof paths[P]];

type OperationAt<P extends RequestPath, M extends RequestMethod<P>> = Extract<
  paths[P][Lowercase<M> & keyof paths[P]],
  Operation
>;

type PathParams<O> = O extends { parameters: { path: infer P } } ? P : never;
type QueryParams<O> = O extends { parameters: { query?: infer Q } } ? Q : never;
type BodyParams<O> = O extends {
  requestBody?: { content: { "application/json": infer B } };
}
  ? B
  : never;

type SuccessResponses<O> = O extends { responses: infer R }
  ? {
      [K in keyof R]: K extends number ? (`${K}` extends `2${string}` ? R[K] : never) : never;
    }[keyof R]
  : never;

type ResponseBody<R> = R extends { content: infer C }
  ? C extends { "application/json": infer B }
    ? B
    : C extends { "text/plain": infer B }
      ? B
      : C extends { "application/octet-stream": unknown }
        ? Uint8Array
        : void
  : void;

/**
 * The options of {@link Slashinfra.request}: path parameters, query parameters
 * and a JSON body, typed by the operation at that path and method.
 *
 * @example
 * await si.request("GET", "/svms/{ref}", { params: { ref: "build-1" } });
 */
export interface RequestOptions<P extends RequestPath, M extends RequestMethod<P>> {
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
export type RequestResult<P extends RequestPath, M extends RequestMethod<P>> = ResponseBody<
  SuccessResponses<OperationAt<P, M>>
>;

function readConfigApiUrl(): string | undefined {
  if (typeof process === "undefined" || process.env === undefined) {
    return undefined;
  }
  const directory = process.env.SI_CONFIG_DIR;
  const home = process.env.HOME;
  const path =
    directory !== undefined && directory !== ""
      ? join(directory, "config.json")
      : home !== undefined && home !== ""
        ? join(home, ".config", "si", "config.json")
        : undefined;
  if (path === undefined) {
    return undefined;
  }
  try {
    const parsed: unknown = JSON.parse(readFileSync(path, "utf8"));
    if (
      typeof parsed === "object" &&
      parsed !== null &&
      "api_url" in parsed &&
      typeof parsed.api_url === "string" &&
      parsed.api_url.length > 0
    ) {
      return parsed.api_url;
    }
  } catch {
    return undefined;
  }
  return undefined;
}
