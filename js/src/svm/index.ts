import { createExec } from "./exec.js";
import type { components } from "../generated/api.js";
import type { ArchiveInput } from "../api/snapshots.js";
import type { Exec } from "./types.js";
import { Agents } from "./agents.js";
import { ConnectionFailedError, NotFoundError, SlashinfraError } from "../errors.js";
import { type HttpClient, type ApiRequestOptions, type HttpMethod, type Query } from "../http.js";
import { Files } from "./files.js";
import { Jobs } from "./jobs.js";
import { Grants } from "./grants.js";
import { Ports } from "./ports.js";
import { SvmInbox, SvmMessages } from "./inbox.js";
import { SvmSchedules } from "./schedules.js";
import { Services } from "./services.js";
import { SvmSleep } from "./sleep.js";
import { SvmSnapshots } from "./snapshots.js";
import { Browser, Desktop } from "./desktop.js";
import { Terminals, type TerminalStream } from "./terminals.js";
import { type ApiCalls } from "./shared.js";
import { withSignal } from "../api/shared.js";
import { SvmConnections } from "./connections.js";

type ForkSvm = (
  settings: Omit<SvmCreateOptions, "fork_of">,
  options?: { signal?: AbortSignal },
) => Promise<Svm>;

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
export class Svm {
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

  readonly #client: HttpClient;
  readonly #forkSvm: ForkSvm;

  /**
   * @internal
   */
  constructor(client: HttpClient, data: SvmData, forkSvm: ForkSvm) {
    this.#client = client;
    this.data = data;
    this.#forkSvm = forkSvm;
    const origin = new URL(data.url).origin;
    const transport = client.svm(origin);
    const api: ApiCalls = {
      ref: () => this.id,
      call: (method, path, options) => this.#call(method, path, options),
      callBytes: (method, path, options) =>
        this.#client.callBytes(method, path, {
          ...options,
          query: { project: this.data.project, ...options?.query },
        }),
    };
    this.exec = createExec(transport);
    this.files = new Files(transport);
    this.jobs = new Jobs(transport);
    const ports = new Ports(api);
    this.ports = ports;
    this.grants = new Grants(client.auth, origin);
    this.snapshots = new SvmSnapshots(api);
    this.connections = new SvmConnections(api);
    this.schedules = new SvmSchedules(api);
    this.inbox = new SvmInbox(api);
    this.messages = new SvmMessages(api);
    this.sleep = new SvmSleep(api);
    this.services = new Services(this.exec);
    this.terminals = new Terminals(this.exec, (name, signal) =>
      connectTerminalStream(origin, name, () => client.auth.hostToken(origin), signal),
    );
    this.agents = new Agents(this.exec);
    this.desktop = new Desktop(
      this.exec,
      (options) => ports.presign(6080, options),
      (path, signal) => this.files.readBytes(path, signal === undefined ? {} : { signal }),
    );
    this.browser = new Browser({
      exec: this.exec,
      fetch: client.transport,
      token: (hostOrigin) => client.auth.hostToken(hostOrigin),
    });
  }

  /** The SVM id. */
  get id(): string {
    return this.data.id;
  }

  /** The SVM name, or `null` when it has none. */
  get name(): string | null {
    return this.data.name;
  }

  /** The reported runtime state. */
  get state(): SvmData["state"] {
    return this.data.state;
  }

  /** The origin of the SVM API, `https://<id>.slashinfra.dev`. */
  get url(): string {
    return new URL(this.data.url).origin;
  }

  /**
   * The host name of the SVM, such as `quiet-otter-k4m2.slashinfra.dev`.
   *
   * @example
   * console.log(vm.host);
   */
  get host(): string {
    return this.data.host ?? new URL(this.data.url).hostname;
  }

  /**
   * Read the SVM again from the API.
   *
   * @example
   * await vm.refresh();
   * console.log(vm.state);
   */
  async refresh(options?: { signal?: AbortSignal }): Promise<Svm> {
    const data = await this.#call<SvmData>("GET", `/svms/${encodeURIComponent(this.id)}`, {
      ...options,
    });
    this.data = data;
    return this;
  }

  /**
   * Start the SVM, or wake it.
   *
   * @example
   * await vm.start();
   */
  async start(options?: { signal?: AbortSignal }): Promise<Svm> {
    await this.#action("start", options);
    return this;
  }

  /**
   * Stop the SVM, keeping its disk.
   *
   * @example
   * await vm.stop();
   */
  async stop(options?: { signal?: AbortSignal }): Promise<Svm> {
    await this.#action("stop", options);
    return this;
  }

  /**
   * Pause the SVM, keeping its memory checkpoint.
   *
   * @example
   * await vm.pause();
   */
  async pause(options?: { signal?: AbortSignal }): Promise<Svm> {
    await this.#action("pause", options);
    return this;
  }

  /**
   * Mark the SVM for deletion.
   *
   * @example
   * await vm.delete();
   */
  async delete(options?: { signal?: AbortSignal }): Promise<void> {
    await this.#client.call<void>("DELETE", `/svms/${encodeURIComponent(this.id)}`, {
      ...options,
    });
  }

  /**
   * Delete the SVM when an `await using` block ends; a missing SVM is already gone.
   *
   * @example
   * await using vm = await si.svms.create();
   */
  async [Symbol.asyncDispose](): Promise<void> {
    try {
      await this.delete();
    } catch (error) {
      if (!(error instanceof NotFoundError)) {
        throw error;
      }
    }
  }

  /**
   * Create a new SVM from a snapshot of this one's disk as of now; running programs and memory do not
   * carry over.
   *
   * @example
   * const forked = await vm.fork({ name: "build-2" });
   */
  async fork(
    settings: Omit<SvmCreateOptions, "fork_of"> = {},
    options?: { signal?: AbortSignal },
  ): Promise<Svm> {
    return this.#forkSvm(settings, options);
  }

  /**
   * Change the settings of the SVM.
   *
   * @example
   * await vm.update({ labels: { team: "core" }, concurrency: 32 });
   */
  async update(settings: SvmUpdate, options?: { signal?: AbortSignal }): Promise<Svm> {
    if ("github" in settings) {
      throw new TypeError("svms.update takes connections, not github.");
    }
    const data = await this.#call<SvmData>("PATCH", `/svms/${encodeURIComponent(this.id)}`, {
      body: settings,
      ...options,
    });
    this.data = data;
    return this;
  }

  /**
   * Add the settings of a profile to the SVM; nothing is removed.
   *
   * @example
   * const { added } = await vm.applyProfile("web-team");
   */
  applyProfile(profile: string, options?: { signal?: AbortSignal }): Promise<SvmAppliedProfile> {
    return this.#call<SvmAppliedProfile>(
      "POST",
      `/svms/${encodeURIComponent(this.id)}/apply-profile`,
      { body: { profile }, ...options },
    );
  }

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
  }): Promise<ActivityPage> {
    const query: Query = {};
    if (options?.from !== undefined) {
      query.from = options.from;
    }
    if (options?.to !== undefined) {
      query.to = options.to;
    }
    if (options?.limit !== undefined) {
      query.limit = options.limit;
    }
    if (options?.cursor !== undefined) {
      query.cursor = options.cursor;
    }
    return this.#call<ActivityPage>("GET", `/svms/${encodeURIComponent(this.id)}/activity`, {
      query,
      ...withSignal(options?.signal),
    });
  }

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
  async wait(
    state: Exclude<SvmData["state"], "unknown">,
    options?: { timeout?: number; signal?: AbortSignal },
  ): Promise<Svm> {
    const deadline =
      options?.timeout === undefined ? undefined : Date.now() + options.timeout * 1000;
    const signal = options?.signal === undefined ? {} : { signal: options.signal };
    while (true) {
      const remaining = deadline === undefined ? undefined : deadline - Date.now();
      if (remaining !== undefined && remaining <= 0) {
        return this.refresh(signal);
      }
      try {
        const data = await this.#call<SvmData>("GET", `/svms/${encodeURIComponent(this.id)}/wait`, {
          query: {
            state,
            generation: this.data.generation,
            timeout_s: waitSeconds(remaining),
          },
          ...signal,
        });
        this.data = data;
        return this;
      } catch (error) {
        if (error instanceof SlashinfraError && error.code === "wait_timeout") {
          continue;
        }
        if (error instanceof SlashinfraError && error.code === "generation_moved") {
          await this.refresh(signal);
          continue;
        }
        throw error;
      }
    }
  }

  async #action(
    action: "start" | "stop" | "pause",
    options: { signal?: AbortSignal } | undefined,
  ): Promise<void> {
    await this.#call("POST", `/svms/${encodeURIComponent(this.id)}/${action}`, {
      ...options,
    });
    await this.refresh(options);
  }

  #call<T>(method: HttpMethod, path: string, options: ApiRequestOptions = {}): Promise<T> {
    return this.#client.call<T>(method, path, {
      ...options,
      query: { project: this.data.project, ...options.query },
    });
  }
}

async function connectTerminalStream(
  origin: string,
  name: string,
  tokenFor: () => Promise<string>,
  signal?: AbortSignal,
): Promise<TerminalStream> {
  const token = await tokenFor();
  const WebSocketImpl = globalThis.WebSocket;
  if (WebSocketImpl === undefined) {
    throw new ConnectionFailedError({
      status: 0,
      code: "network_error",
      summary: "terminal attach needs a global WebSocket (Node 22+ or Bun).",
    });
  }
  const url = new URL("/bin/terminal", origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.searchParams.set("name", name);
  const socketUnknown: unknown = Reflect.construct(WebSocketImpl, [
    url.toString(),
    { headers: { Authorization: `Bearer ${token}` } },
  ]);
  if (!(socketUnknown instanceof WebSocketImpl)) {
    throw new ConnectionFailedError({
      status: 0,
      code: "network_error",
      summary: "terminal attach could not connect.",
    });
  }
  socketUnknown.binaryType = "arraybuffer";
  const stream = new TerminalStreamImpl(socketUnknown, signal);
  await stream.opened();
  return stream;
}

class TerminalStreamImpl implements TerminalStream {
  readonly #socket: WebSocket;
  readonly #queue: Uint8Array[] = [];
  readonly #pending: Uint8Array[] = [];
  readonly #waiters: (() => void)[] = [];
  readonly #opening: Promise<void>;
  #opened = false;
  #closed = false;
  #error: ConnectionFailedError | undefined;
  #size: { cols: number; rows: number } | undefined;
  #resolveOpening: (() => void) | undefined;
  #rejectOpening: ((error: unknown) => void) | undefined;

  constructor(socket: WebSocket, signal?: AbortSignal) {
    this.#socket = socket;
    this.#opening = new Promise<void>((resolve, reject) => {
      this.#resolveOpening = resolve;
      this.#rejectOpening = reject;
    });
    this.#opening.catch(() => {});
    socket.addEventListener("open", () => {
      this.#opened = true;
      if (this.#size !== undefined) {
        this.#sendText(this.#size);
      }
      for (const bytes of this.#pending.splice(0)) {
        socket.send(new Uint8Array(bytes));
      }
      this.#resolveOpening?.();
      this.#wake();
    });
    socket.addEventListener("message", (event) => {
      this.#receive(event.data);
    });
    socket.addEventListener("error", () => {
      const error = new ConnectionFailedError({
        status: 0,
        code: "network_error",
        summary: "The terminal connection failed.",
      });
      this.#fail(error);
    });
    socket.addEventListener("close", () => {
      this.#closed = true;
      if (!this.#opened) {
        this.#rejectOpening?.(
          new ConnectionFailedError({
            status: 0,
            code: "network_error",
            summary: "The terminal connection closed.",
          }),
        );
      }
      this.#wake();
    });
    if (signal !== undefined) {
      const onAbort = () => {
        this.#rejectOpening?.(signal.reason ?? new Error("Aborted"));
        socket.close();
      };
      if (signal.aborted) {
        onAbort();
      } else {
        signal.addEventListener("abort", onAbort, { once: true });
      }
    }
  }

  async opened(): Promise<void> {
    await this.#opening;
  }

  write(data: string | Uint8Array): void {
    if (this.#closed) {
      return;
    }
    const bytes = typeof data === "string" ? new TextEncoder().encode(data) : data;
    if (this.#opened && this.#socket.readyState === 1) {
      this.#socket.send(new Uint8Array(bytes));
    } else {
      this.#pending.push(bytes);
    }
  }

  resize(cols: number, rows: number): void {
    if (
      !Number.isInteger(cols) ||
      !Number.isInteger(rows) ||
      cols < 1 ||
      rows < 1 ||
      cols > 65_535 ||
      rows > 65_535
    ) {
      throw new RangeError("resize needs cols and rows from 1 to 65535.");
    }
    this.#size = { cols, rows };
    if (this.#opened && this.#socket.readyState === 1) {
      this.#sendText(this.#size);
    }
  }

  close(): void {
    if (this.#closed) {
      return;
    }
    this.#closed = true;
    if (this.#socket.readyState === 0 || this.#socket.readyState === 1) {
      this.#socket.close(1000);
    }
    this.#wake();
  }

  async *[Symbol.asyncIterator](): AsyncGenerator<Uint8Array> {
    while (true) {
      const chunk = this.#queue.shift();
      if (chunk !== undefined) {
        yield chunk;
        continue;
      }
      if (this.#error !== undefined) {
        throw this.#error;
      }
      if (this.#closed) {
        return;
      }
      await new Promise<void>((resolve) => {
        this.#waiters.push(resolve);
      });
    }
  }

  #receive(data: unknown): void {
    if (data instanceof ArrayBuffer) {
      this.#enqueue(new Uint8Array(data));
    } else if (ArrayBuffer.isView(data)) {
      this.#enqueue(new Uint8Array(data.buffer, data.byteOffset, data.byteLength));
    } else if (typeof Blob !== "undefined" && data instanceof Blob) {
      void data
        .arrayBuffer()
        .then((buffer) => {
          this.#enqueue(new Uint8Array(buffer));
        })
        .catch(() => {
          this.#fail(
            new ConnectionFailedError({
              status: 0,
              code: "network_error",
              summary: "The terminal connection failed.",
            }),
          );
        });
    }
  }

  #enqueue(chunk: Uint8Array): void {
    this.#queue.push(chunk);
    this.#wake();
  }

  #fail(error: ConnectionFailedError): void {
    this.#error ??= error;
    if (!this.#opened) {
      this.#rejectOpening?.(error);
    }
    this.#wake();
  }

  #sendText(value: { cols: number; rows: number }): void {
    this.#socket.send(JSON.stringify(value));
  }

  #wake(): void {
    for (const resolve of this.#waiters.splice(0)) {
      resolve();
    }
  }
}

function waitSeconds(remaining: number | undefined): number {
  return remaining === undefined ? 30 : Math.max(1, Math.min(30, Math.ceil(remaining / 1000)));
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
export type SvmData = components["schemas"]["Svm"] & {
  /** The host name of the SVM. */
  host?: string;
};

/**
 * The API model of the settings of `svms.create`.
 *
 * @example
 * const body: SvmCreate = { name: "build-1", memory_mib: 4096, ttl_s: 86400 };
 */
export type SvmCreate = components["schemas"]["SvmCreate"];

/**
 * The settings of `svms.create`.
 *
 * `profile` is shorthand for the API's `profile_id`; every duration is in
 * seconds and the SDK sends the API's whole seconds.
 *
 * @example
 * await svms.create({ name: "build-1", profile: "worker", ttl: 86_400 });
 */
export interface SvmCreateOptions extends Omit<SvmCreate, "ttl_s" | "get_or_create" | "github"> {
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
export type SvmGetOrCreateOptions = SvmCreateOptions & { name: string };

/**
 * The settings of `svms.update`.
 *
 * @example
 * await vm.update({ labels: { team: "core" } });
 */
export type SvmUpdate = Omit<components["schemas"]["SvmUpdate"], "github">;

/**
 * One event of a minute of activity: a wake, a sleep or a crash.
 *
 * @example
 * const page = await vm.activity({ limit: 60 });
 * console.log(page.items[0]?.events[0]?.type);
 */
export type ActivityEvent = components["schemas"]["ActivityEvent"];

/**
 * One host that the SVM tried to reach in a minute.
 *
 * @example
 * const page = await vm.activity({ limit: 60 });
 * console.log(page.items[0]?.hosts[0]?.name);
 */
export type ActivityHost = components["schemas"]["ActivityHost"];

/**
 * One minute of activity of an SVM.
 *
 * @example
 * const page = await vm.activity({ limit: 60 });
 * console.log(page.items[0]?.at_ms);
 */
export type ActivityItem = components["schemas"]["ActivityItem"];

/**
 * One page of what an SVM did, newest first.
 *
 * @example
 * const page = await vm.activity({ limit: 60 });
 * console.log(page.next_cursor);
 */
export type ActivityPage = components["schemas"]["ActivityPage"];

/**
 * What applying a profile added and changed, as `<kind>:<name>`.
 *
 * @example
 * const applied: SvmAppliedProfile = { added: ["connection:github"], changed: [] };
 */
export type SvmAppliedProfile = components["schemas"]["SvmAppliedProfile"];

/**
 * The options of `si.svms.list`.
 *
 * @example
 * for await (const vm of si.svms.list({ label: { team: "core" }, limit: 50 })) {
 *   console.log(vm.id);
 * }
 */
export interface SvmListOptions {
  /** Label filters, encoded as `label.<key>=<value>` and ANDed. */
  label?: Record<string, string>;
  /** The page size, from 1 to 200. */
  limit?: number;
  /** The project id or name; the client's project when omitted. */
  project?: string;
  /** Cancels the listing. */
  signal?: AbortSignal;
}
