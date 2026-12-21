/**
 * The result of `vm.exec`.
 *
 * @example
 * const { exitCode, stdout } = await vm.exec("echo hi");
 */
export interface ExecResult {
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
export type ExecEvent =
  | { type: "stdout"; data: string }
  | { type: "stderr"; data: string }
  | { type: "exit"; exitCode: number; timedOut: boolean };

/**
 * The standard input of an exec.
 *
 * @example
 * await vm.exec("cat", { stdin: "hello\n" });
 */
export type ExecStdin = BodyInit;

/**
 * The options of `vm.exec` and `vm.exec.stream`.
 *
 * @example
 * await vm.exec(["python3", "app.py"], { cwd: "/home/user", env: { DEBUG: "1" } });
 */
export interface ExecOptions {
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
export interface Exec {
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
export interface FileEntry {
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
export interface FileHandle {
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
export interface FileWriteOptions {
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
export interface WatchEvent {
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
export type JobState = "running" | "exited" | "killed" | "oom";

/**
 * One row of `vm.jobs.list`.
 *
 * @example
 * for (const job of await vm.jobs.list()) console.log(job.id, job.state);
 */
export interface JobInfo {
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
export interface JobWaitResult {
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
export interface JobStartOptions {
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
export interface JobWaitOptions {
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
export interface JobRunOptions {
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
export interface JobRunResult {
  /** The exit code, or `null` when the wait's own timeout ended first. */
  exitCode: number | null;
  /** The job's output so far. */
  logs: string;
}
