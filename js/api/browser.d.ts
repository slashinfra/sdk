import { Terminal } from "@xterm/xterm";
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
declare class Job {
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
 * The options of {@link Svm.fromGrant}.
 *
 * @example
 * const vm = Svm.fromGrant(grantUrl, { fetch: window.fetch.bind(window) });
 */
export interface SvmOptions {
  /** The fetch implementation; defaults to the global `fetch`. */
  fetch?: typeof fetch;
  /** The WebSocket implementation; defaults to the global `WebSocket`. */
  WebSocket?: typeof WebSocket;
  /**
   * Mint a fresh grant URL for this SVM when a terminal socket reconnects, for example from the
   * page's own backend. A grant lives 15 minutes at most for a terminal, so a socket that
   * reconnects after that sends the new token; without this, the socket retries the token it
   * started with and gives up after a minute of refusals.
   *
   * @example
   * const vm = Svm.fromGrant(grantUrl, { refresh: async () => (await fetch("/grant")).text() });
   */
  refresh?: () => Promise<string>;
}
/**
 * The options of {@link Svm.terminalSocket}.
 *
 * @example
 * const socket = vm.terminalSocket({ program: "/bin/bash", cols: 120, rows: 40 });
 */
export interface TerminalSocketOptions {
  /** The program to run; `/bin/bash` by default. */
  program?: string;
  /** The persistent terminal to attach, on `/bin/terminal?name=`; overrides `program`. */
  name?: string;
  /** The initial number of columns; 80 by default. */
  cols?: number;
  /** The initial number of rows; 24 by default. */
  rows?: number;
}
/**
 * Why a terminal socket closed.
 *
 * `ended` is the program's exit, `slept` is the SVM going to sleep, and
 * `closed` is a user close, a start failure, or a reconnect that gave up.
 *
 * @example
 * socket.onClose((reason) => console.log(reason));
 */
export type TerminalCloseReason = "ended" | "slept" | "closed";
/**
 * The transport of one terminal, for any UI.
 *
 * Obtain one from {@link Svm.terminalSocket}; the server sends output as
 * binary frames and accepts input as binary frames.
 *
 * @example
 * const socket = vm.terminalSocket({ cols: 80, rows: 24 });
 * socket.onData((bytes) => console.log(new TextDecoder().decode(bytes)));
 * socket.send("ls\r");
 * socket.close();
 */
export interface TerminalSocket {
  /** Receive the output bytes; returns an unsubscribe function. */
  onData(listener: (bytes: Uint8Array) => void): () => void;
  /** Receive the close reason; returns an unsubscribe function. */
  onClose(listener: (reason: TerminalCloseReason) => void): () => void;
  /** Send input bytes, or text encoded as UTF-8. Input before open is queued. */
  send(data: string | Uint8Array): void;
  /** Resize the pseudo-terminal. */
  resize(cols: number, rows: number): void;
  /** Close the socket and end the program. */
  close(): void;
}
/**
 * The options of {@link Svm.terminal}.
 *
 * @example
 * await vm.terminal(element, { name: "dev" });
 */
export interface TerminalOptions {
  /** The persistent terminal to attach; `shell` by default, created when missing. */
  name?: string;
}
/**
 * An xterm.js terminal and its socket.
 *
 * @example
 * const session = await vm.terminal(element);
 * session.terminal.focus();
 * session.close();
 */
export interface TerminalSession {
  /** The xterm.js terminal. */
  terminal: Terminal;
  /** The socket behind the terminal. */
  socket: TerminalSocket;
  /** Close the socket and dispose the terminal. */
  close(): void;
}
/**
 * A browser SVM built from a grant.
 *
 * It reaches the SVM directly with the grant's exchanged access token, so it needs no API key
 * and no platform backend at call time. Create one from the `url` of a Grant (`vm.grants.create`):
 *
 * @example
 * import { Svm } from "slashinfra/browser";
 * import "@xterm/xterm/css/xterm.css";
 *
 * const vm = Svm.fromGrant(grantUrl); // https://<id>.<domain>/?si_access=<jwt>
 * const { stdout } = await vm.exec("echo hi");
 * const session = await vm.terminal(document.getElementById("terminal")!);
 */
export declare class Svm {
  #private;
  /** Run a program, or stream its output. */
  readonly exec: Exec;
  /** Read, write, list and watch files. */
  readonly files: Files;
  /** Start, list, wait on and read jobs. */
  readonly jobs: Jobs;
  private constructor();
  /**
   * Build a browser SVM from the `url` of a Grant.
   *
   * The URL's origin is the SVM API host and its `si_access` exchanged token authorizes
   * every request. A URL without the token, or an `si_` API key passed by
   * mistake, throws a `TypeError`: the browser entry never takes API keys.
   *
   * @example
   * const vm = Svm.fromGrant("https://6f1c0f0e8a.slashinfra.dev/?si_access=eyJ...");
   */
  static fromGrant(url: string, options?: SvmOptions): Svm;
  /** The origin of the SVM API that the grant names. */
  get url(): string;
  /**
   * The host name of the SVM that the grant names.
   *
   * @example
   * console.log(vm.host);
   */
  get host(): string;
  /**
   * Open a terminal transport, for xterm.js or any other UI.
   *
   * The socket offers the grant in `Sec-WebSocket-Protocol: si.grant.<jwt>`,
   * because browsers cannot set an upgrade's headers but can offer a
   * subprotocol. It reconnects with 1, 2, 4 and 8 second backoff for up to a
   * minute when the connection drops abnormally, and asks
   * {@link SvmOptions.refresh} for a fresh grant before each attempt.
   *
   * @example
   * const socket = vm.terminalSocket({ program: "/bin/bash", cols: 80, rows: 24 });
   * socket.onData((bytes) => console.log(new TextDecoder().decode(bytes)));
   */
  terminalSocket(options?: TerminalSocketOptions): TerminalSocket;
  /**
   * Open an xterm.js terminal in an element.
   *
   * `@xterm/xterm` and `@xterm/addon-fit` are optional peer dependencies; a
   * missing one throws an error that names both packages. Import the xterm
   * stylesheet once in your application: `import "@xterm/xterm/css/xterm.css"`.
   *
   * @example
   * import "@xterm/xterm/css/xterm.css";
   * const session = await vm.terminal(document.getElementById("terminal")!);
   * window.addEventListener("beforeunload", () => session.close());
   */
  terminal(element: HTMLElement, options?: TerminalOptions): Promise<TerminalSession>;
}
export type { SlashinfraErrorOptions };