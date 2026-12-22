import { NotFoundError, SlashinfraError } from "../errors.js";
import { JOB_LOG_DIR, PROGRAM_PATHS } from "../generated/guest.js";
import type { Query, SvmClient } from "../transport.js";
import type {
  JobInfo,
  JobRunOptions,
  JobRunResult,
  JobStartOptions,
  JobState,
  JobWaitOptions,
  JobWaitResult,
} from "./types.js";

/**
 * The jobs of one SVM.
 *
 * @example
 * const job = await vm.jobs.start("npm run build");
 * const { exitCode } = await job.wait();
 * console.log(await job.logs());
 */
export class Jobs {
  readonly #client: SvmClient;

  /**
   * @internal
   */
  constructor(client: SvmClient) {
    this.#client = client;
  }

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
  async start(command: string | string[], options?: JobStartOptions): Promise<Job> {
    const args = ["-q"];
    if (options?.key !== undefined) {
      args.push("--key", options.key);
    }
    let script: string | undefined;
    if (typeof command === "string") {
      script = command;
    } else {
      if (command.length === 0) {
        throw new RangeError("jobs.start needs a program.");
      }
      args.push(...command);
    }
    const query: Query = { arg: args };
    if (options?.cwd !== undefined) {
      query.cwd = options.cwd;
    }
    if (options?.user !== undefined) {
      query.user = options.user;
    }
    if (options?.env !== undefined) {
      const env = Object.entries(options.env).map(([key, value]) => `${key}=${value}`);
      if (env.length > 0) {
        query.env = env;
      }
    }
    const response = await this.#post(query, script, options?.signal);
    const text = (await response.text()).trim();
    const exit = response.headers.get("x-exit-code");
    if (exit !== null && exit !== "0") {
      throw new SlashinfraError({
        status: 0,
        code: "invalid_response",
        summary: text || "The job did not start.",
      });
    }
    const id = Number(text);
    if (!Number.isInteger(id) || id <= 0) {
      throw new SlashinfraError({
        status: 0,
        code: "invalid_response",
        summary: "The job start did not return a job number.",
      });
    }
    return new Job(this.#client, id);
  }

  /**
   * List the jobs of the SVM, newest first.
   *
   * @example
   * for (const job of await vm.jobs.list()) console.log(job.id, job.state);
   */
  async list(options?: { signal?: AbortSignal }): Promise<JobInfo[]> {
    const response = await this.#post({ arg: ["ls"] }, undefined, options?.signal);
    return parseJobRows(await response.text());
  }

  /**
   * Get one job by its number.
   *
   * @example
   * const job = await vm.jobs.get(7);
   */
  async get(id: number, options?: { signal?: AbortSignal }): Promise<Job> {
    await this.#info(id, options?.signal);
    return new Job(this.#client, id);
  }

  /**
   * Start a job, wait for it and return its exit code and logs.
   *
   * @example
   * const { exitCode, logs } = await vm.jobs.run("npm run build", { timeout: 600 });
   * if (exitCode !== 0) console.log(logs);
   */
  async run(command: string | string[], options?: JobRunOptions): Promise<JobRunResult> {
    const signal = options?.signal === undefined ? {} : { signal: options.signal };
    const job = await this.start(command, {
      ...signal,
      ...(options?.cwd === undefined ? {} : { cwd: options.cwd }),
      ...(options?.env === undefined ? {} : { env: options.env }),
      ...(options?.user === undefined ? {} : { user: options.user }),
    });
    const waited = await job.wait({
      ...(options?.timeout === undefined ? {} : { timeout: options.timeout }),
      ...signal,
    });
    const logs = await job.logs(signal);
    return { exitCode: waited.exitCode, logs };
  }

  async #info(id: number, signal: AbortSignal | undefined): Promise<JobInfo> {
    const response = await this.#post({ arg: ["ls", String(id)] }, undefined, signal);
    const rows = parseJobRows(await response.text());
    const row = rows[0];
    if (row === undefined) {
      throw new NotFoundError({
        status: 404,
        code: "not_found",
        summary: `Job ${id} does not exist.`,
      });
    }
    return row;
  }

  async #post(
    query: Query,
    body: string | undefined,
    signal: AbortSignal | undefined,
  ): Promise<Response> {
    const init: RequestInit = { method: "POST" };
    if (body !== undefined) {
      init.body = body;
      init.headers = { "Content-Type": "text/plain; charset=utf-8" };
    }
    return this.#client.send(this.#client.url(PROGRAM_PATHS.job, query), init, {
      retry: false,
      signal,
    });
  }
}

/**
 * One job of an SVM.
 *
 * @example
 * const job = await vm.jobs.start("make test");
 * await job.wait();
 */
export class Job {
  /** The job number. */
  readonly id: number;
  readonly #client: SvmClient;

  /**
   * @internal
   */
  constructor(client: SvmClient, id: number) {
    this.#client = client;
    this.id = id;
  }

  /**
   * Wait for the job to end, in bounded steps.
   *
   * @example
   * const { exitCode, state } = await job.wait({ timeout: 120 });
   */
  async wait(options?: JobWaitOptions): Promise<JobWaitResult> {
    const deadline =
      options?.timeout === undefined ? undefined : Date.now() + options.timeout * 1000;
    while (true) {
      const remaining = deadline === undefined ? undefined : Math.max(deadline - Date.now(), 0);
      if (remaining !== undefined && remaining === 0) {
        return { exitCode: null, state: "running" };
      }
      const step =
        remaining === undefined ? 25 : Math.max(1, Math.min(30, Math.ceil(remaining / 1000)));
      const response = await this.#client.send(
        this.#client.url(PROGRAM_PATHS.job, { arg: ["wait", String(this.id)], timeout: step }),
        { method: "POST" },
        { retry: false, signal: options?.signal },
      );
      if (response.headers.get("x-timeout") === "1") {
        if (deadline !== undefined && Date.now() >= deadline) {
          return { exitCode: null, state: "running" };
        }
        continue;
      }
      const text = await response.text();
      if (response.headers.get("x-exit-code") === "127") {
        throw new NotFoundError({
          status: 404,
          code: "not_found",
          summary: `Job ${this.id} does not exist.`,
        });
      }
      return parseWait(text);
    }
  }

  /**
   * Read the log of the job.
   *
   * @example
   * console.log(await job.logs());
   */
  async logs(options?: { signal?: AbortSignal }): Promise<string> {
    const response = await this.#client.send(
      this.#client.url(`${JOB_LOG_DIR}/${this.id}.log`),
      { method: "GET" },
      { retry: true, signal: options?.signal },
    );
    return response.text();
  }

  /**
   * Kill the job and every process it started.
   *
   * @example
   * await job.kill();
   */
  async kill(options?: { signal?: AbortSignal }): Promise<void> {
    const response = await this.#client.send(
      this.#client.url(PROGRAM_PATHS.job, { arg: ["kill", String(this.id)] }),
      { method: "POST" },
      { retry: false, signal: options?.signal },
    );
    if (response.headers.get("x-exit-code") === "127") {
      throw new NotFoundError({
        status: 404,
        code: "not_found",
        summary: `Job ${this.id} does not exist.`,
      });
    }
    await response.text();
  }
}

function parseJobRows(text: string): JobInfo[] {
  const lines = text.split("\n").filter((line) => line.length > 0);
  if (lines.length === 0) {
    return [];
  }
  return lines.slice(1).map((line) => parseJobRow(line));
}

function parseJobRow(line: string): JobInfo {
  const [id, state, code, pid, cpu, memory, started, ...command] = line.split("\t");
  if (
    id === undefined ||
    state === undefined ||
    code === undefined ||
    pid === undefined ||
    cpu === undefined ||
    memory === undefined ||
    started === undefined
  ) {
    throw new SlashinfraError({
      status: 0,
      code: "invalid_response",
      summary: "The API returned an invalid job row.",
    });
  }
  return {
    id: Number(id),
    state: parseJobState(state),
    exitCode: numberOrNull(code),
    pid: numberOrNull(pid),
    cpuSeconds: numberOrNull(cpu),
    memoryMib: numberOrNull(memory),
    started,
    command: command.join("\t"),
  };
}

function parseJobState(value: string): JobState {
  if (value === "running" || value === "exited" || value === "killed" || value === "oom") {
    return value;
  }
  throw new SlashinfraError({
    status: 0,
    code: "invalid_response",
    summary: "The API returned an invalid job state.",
  });
}

function numberOrNull(value: string): number | null {
  if (value === "-" || value === "") {
    return null;
  }
  const number = Number(value);
  if (!Number.isFinite(number)) {
    throw new SlashinfraError({
      status: 0,
      code: "invalid_response",
      summary: "The API returned a non-numeric job field.",
    });
  }
  return number;
}

function parseWait(text: string): JobWaitResult {
  const exited = /^job \d+ exited: code (\d+),/u.exec(text);
  if (exited !== null && exited[1] !== undefined) {
    return { exitCode: Number(exited[1]), state: "exited" };
  }
  const killed = /^job \d+ killed: code (\d+)(, out of memory)?/u.exec(text);
  if (killed !== null && killed[1] !== undefined) {
    return {
      exitCode: Number(killed[1]),
      state: killed[2] === undefined ? "killed" : "oom",
    };
  }
  throw new SlashinfraError({
    status: 0,
    code: "invalid_response",
    summary: "The API returned an invalid job wait.",
  });
}
