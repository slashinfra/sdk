import type { HttpClient } from "../http.js";
import type { components } from "../generated/api.js";
import { withSignal } from "./shared.js";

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
export class Commands {
  readonly #client: HttpClient;
  readonly #project: string | undefined;

  /**
   * @internal
   */
  constructor(client: HttpClient, project?: string) {
    this.#client = client;
    this.#project = project;
  }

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
  exec(options: CommandExecOptions): Promise<CommandExecResults> {
    const { signal, project, timeout, ...rest } = options;
    const body = {
      ...rest,
      ...withProject(this.#client, this.#project, project),
      ...(timeout === undefined ? {} : { timeout_s: timeoutSeconds(timeout) }),
    };
    return this.#client.call<CommandExecResults>("POST", "/exec", {
      body,
      ...withSignal(signal),
    });
  }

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
  startJobs(options: CommandStartJobsOptions): Promise<CommandStartJobsResults> {
    const { signal, project, ...rest } = options;
    const body = { ...rest, ...withProject(this.#client, this.#project, project) };
    return this.#client.call<CommandStartJobsResults>("POST", "/jobs", {
      body,
      ...withSignal(signal),
    });
  }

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
  waitJobs(options: CommandWaitJobsOptions): Promise<CommandWaitJobsResults> {
    const { signal, project, timeout, ...rest } = options;
    const body = {
      ...rest,
      ...withProject(this.#client, this.#project, project),
      ...(timeout === undefined ? {} : { timeout_s: timeoutSeconds(timeout) }),
    };
    return this.#client.call<CommandWaitJobsResults>("POST", "/jobs/wait", {
      body,
      ...withSignal(signal),
    });
  }

  /**
   * Stop 1 to 100 jobs and every process they started.
   *
   * @example
   * const { results } = await si.commands.stopJobs({
   *   jobs: [{ svm: "build-1", job: 1 }],
   * });
   * console.log(results[0]?.stopped);
   */
  stopJobs(options: CommandStopJobsOptions): Promise<CommandStopJobsResults> {
    const { signal, project, ...rest } = options;
    const body = { ...rest, ...withProject(this.#client, this.#project, project) };
    return this.#client.call<CommandStopJobsResults>("POST", "/jobs/stop", {
      body,
      ...withSignal(signal),
    });
  }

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
  readFile(options: CommandReadFileOptions): Promise<CommandReadFileResult> {
    const { signal, project, ...rest } = options;
    const body = { ...rest, ...withProject(this.#client, this.#project, project) };
    return this.#client.call<CommandReadFileResult>("POST", "/files/read", {
      body,
      ...withSignal(signal),
    });
  }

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
  writeFiles(options: CommandWriteFilesOptions): Promise<CommandWriteFilesResults> {
    const { signal, project, ...rest } = options;
    const body = { ...rest, ...withProject(this.#client, this.#project, project) };
    return this.#client.call<CommandWriteFilesResults>("POST", "/files/write", {
      body,
      ...withSignal(signal),
    });
  }
}

function withProject(
  client: HttpClient,
  bound: string | undefined,
  project: string | undefined,
): { project?: string } {
  const value = bound ?? project ?? client.project;
  return value === undefined ? {} : { project: value };
}

function timeoutSeconds(timeout: number): number {
  if (!Number.isFinite(timeout) || timeout < 0) {
    throw new RangeError("timeout must be a non-negative number of seconds.");
  }
  return Math.ceil(timeout);
}

/**
 * Commands, jobs and files across SVMs of a {@link ProjectClient}'s project.
 *
 * @example
 * const { results } = await acme.commands.exec({ svms: ["build-1"], script: "uname -a" });
 * console.log(results[0]?.stdout);
 */
export class ProjectCommands {
  readonly #commands: Commands;

  /**
   * @internal
   */
  constructor(client: HttpClient, project: string) {
    this.#commands = new Commands(client, project);
  }

  /**
   * Run one shell script in 1 to 100 SVMs, each with its own result.
   *
   * @example
   * const { results } = await acme.commands.exec({ svms: ["build-1"], script: "echo hi" });
   * console.log(results[0]?.exit_code);
   */
  exec(options: Omit<CommandExecOptions, "project">): Promise<CommandExecResults> {
    return this.#commands.exec(options);
  }

  /**
   * Start one shell script as a background job in 1 to 100 SVMs.
   *
   * @example
   * const { results } = await acme.commands.startJobs({ svms: ["build-1"], script: "true" });
   * console.log(results[0]?.job);
   */
  startJobs(options: Omit<CommandStartJobsOptions, "project">): Promise<CommandStartJobsResults> {
    return this.#commands.startJobs(options);
  }

  /**
   * Wait for 1 to 100 jobs until every job ended or the timeout passed.
   *
   * @example
   * const { results } = await acme.commands.waitJobs({
   *   jobs: [{ svm: "build-1", job: 1 }],
   *   timeout: 0,
   * });
   * console.log(results[0]?.state);
   */
  waitJobs(options: Omit<CommandWaitJobsOptions, "project">): Promise<CommandWaitJobsResults> {
    return this.#commands.waitJobs(options);
  }

  /**
   * Stop 1 to 100 jobs and every process they started.
   *
   * @example
   * const { results } = await acme.commands.stopJobs({
   *   jobs: [{ svm: "build-1", job: 1 }],
   * });
   * console.log(results[0]?.stopped);
   */
  stopJobs(options: Omit<CommandStopJobsOptions, "project">): Promise<CommandStopJobsResults> {
    return this.#commands.stopJobs(options);
  }

  /**
   * Read one file of an SVM from its start, at most 512 KiB.
   *
   * @example
   * const file = await acme.commands.readFile({ svm: "build-1", path: "/home/user/notes.txt" });
   * console.log(file.content);
   */
  readFile(options: Omit<CommandReadFileOptions, "project">): Promise<CommandReadFileResult> {
    return this.#commands.readFile(options);
  }

  /**
   * Write one file to 1 to 100 SVMs, replacing an existing file.
   *
   * @example
   * const { results } = await acme.commands.writeFiles({
   *   svms: ["build-1"],
   *   path: "/home/user/notes.txt",
   *   content: "hello",
   * });
   * console.log(results[0]?.size);
   */
  writeFiles(
    options: Omit<CommandWriteFilesOptions, "project">,
  ): Promise<CommandWriteFilesResults> {
    return this.#commands.writeFiles(options);
  }
}

/**
 * The options of `si.commands.exec`.
 *
 * @example
 * await si.commands.exec({ svms: ["build-1"], script: "echo hi", timeout: 5 });
 */
export interface CommandExecOptions extends Omit<CommandExecSchema, "timeout_s"> {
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
export interface CommandStartJobsOptions extends CommandStartJobsSchema {
  /** Cancels the request. */
  signal?: AbortSignal;
}

/**
 * The options of `si.commands.waitJobs`.
 *
 * @example
 * await si.commands.waitJobs({ jobs: [{ svm: "build-1", job: 1 }], timeout: 0 });
 */
export interface CommandWaitJobsOptions extends Omit<CommandWaitJobsSchema, "timeout_s"> {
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
export interface CommandStopJobsOptions extends CommandStopJobsSchema {
  /** Cancels the request. */
  signal?: AbortSignal;
}

/**
 * The options of `si.commands.readFile`.
 *
 * @example
 * await si.commands.readFile({ svm: "build-1", path: "/home/user/notes.txt" });
 */
export interface CommandReadFileOptions extends CommandReadFileSchema {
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
export interface CommandWriteFilesOptions extends CommandWriteFilesSchema {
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
export type CommandExecResult = components["schemas"]["CommandExecResult"];

/**
 * One SVM of a command request that failed; the other SVMs still ran.
 *
 * @example
 * const { results } = await si.commands.exec({ svms: ["missing"], script: "true" });
 * console.log(results[0]?.error);
 */
export type CommandFailure = components["schemas"]["CommandFailure"];

/**
 * The answer of `commands.exec`.
 *
 * @example
 * const { results } = await si.commands.exec({ svms: ["build-1"], script: "echo hi" });
 * console.log(results[0]?.exit_code);
 */
export type CommandExecResults = components["schemas"]["CommandExecResults"];

/**
 * One job started in one SVM.
 *
 * @example
 * const { results } = await si.commands.startJobs({ svms: ["build-1"], script: "true" });
 * console.log(results[0]?.job);
 */
export type CommandStartJobResult = components["schemas"]["CommandStartJobResult"];

/**
 * The answer of `commands.startJobs`.
 *
 * @example
 * const { results } = await si.commands.startJobs({ svms: ["build-1"], script: "true" });
 * console.log(results[0]?.job);
 */
export type CommandStartJobsResults = components["schemas"]["CommandStartJobsResults"];

/**
 * The state and end of the log of one job.
 *
 * @example
 * const { results } = await si.commands.waitJobs({ jobs: [{ svm: "build-1", job: 1 }] });
 * console.log(results[0]?.state);
 */
export type CommandWaitJobResult = components["schemas"]["CommandWaitJobResult"];

/**
 * The answer of `commands.waitJobs`.
 *
 * @example
 * const { results } = await si.commands.waitJobs({ jobs: [{ svm: "build-1", job: 1 }] });
 * console.log(results[0]?.log);
 */
export type CommandWaitJobsResults = components["schemas"]["CommandWaitJobsResults"];

/**
 * One stopped job.
 *
 * @example
 * const { results } = await si.commands.stopJobs({ jobs: [{ svm: "build-1", job: 1 }] });
 * console.log(results[0]?.stopped);
 */
export type CommandStopJobResult = components["schemas"]["CommandStopJobResult"];

/**
 * The answer of `commands.stopJobs`.
 *
 * @example
 * const { results } = await si.commands.stopJobs({ jobs: [{ svm: "build-1", job: 1 }] });
 * console.log(results[0]?.stopped);
 */
export type CommandStopJobsResults = components["schemas"]["CommandStopJobsResults"];

/**
 * The start of one file of an SVM.
 *
 * @example
 * const file = await si.commands.readFile({ svm: "build-1", path: "/home/user/notes.txt" });
 * console.log(file.content);
 */
export type CommandReadFileResult = components["schemas"]["CommandReadFileResult"];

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
export type CommandWriteFileResult = components["schemas"]["CommandWriteFileResult"];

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
export type CommandWriteFilesResults = components["schemas"]["CommandWriteFilesResults"];
