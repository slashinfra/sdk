import { SlashinfraError } from "../errors.js";
import { isRecord, serviceCommand } from "./shared.js";
import type { Exec, ExecResult } from "./types.js";

const WAIT_INTERVAL_MS = 250;

/**
 * The supervised services of one SVM, kept running by the guest `svc` program.
 *
 * @example
 * const service = await vm.services.add("web", ["npm", "start"], { port: 3000 });
 * console.log(await vm.services.logs("web"));
 */
export class Services {
  readonly #exec: Exec;

  /**
   * @internal
   */
  constructor(exec: Exec) {
    this.#exec = exec;
  }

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
  async add(
    name: string,
    command: string | string[],
    options?: ServiceAddOptions,
  ): Promise<Service> {
    const program = serviceCommand(command, "services.add");
    const argv = ["/usr/bin/svc", "add", name];
    if (options?.port !== undefined) {
      argv.push("--port", String(options.port));
    }
    if (options?.dir !== undefined) {
      argv.push("--dir", options.dir);
    }
    if (options?.env !== undefined) {
      for (const [key, value] of Object.entries(options.env)) {
        argv.push("--env", `${key}=${value}`);
      }
    }
    if (options?.needs !== undefined && options.needs.length > 0) {
      argv.push("--needs", options.needs.join(","));
    }
    if (options?.stopSignal !== undefined) {
      argv.push("--stop-signal", options.stopSignal);
    }
    argv.push("--", ...program);
    const signal = options?.signal === undefined ? {} : { signal: options.signal };
    const existing = (await this.list(signal)).find((service) => service.name === name);
    if (existing !== undefined && sameDefinition(existing, program, options)) {
      if (existing.state === "running") {
        return existing;
      }
      if (existing.state === "starting" && options?.port !== undefined) {
        return this.#waitRunning(name, options);
      }
    }
    if (existing !== undefined) {
      await this.#run(["/usr/bin/svc", "rm", name], options?.signal);
    }
    await this.#run(argv, options?.signal);
    if (options?.port === undefined) {
      return this.get(name, signal);
    }
    return this.#waitRunning(name, options);
  }

  /**
   * List the services of the SVM.
   *
   * @example
   * for (const service of await vm.services.list()) console.log(service.name, service.state);
   */
  async list(options?: { signal?: AbortSignal }): Promise<Service[]> {
    const result = await this.#run(["/usr/bin/svc", "ls", "--json"], options?.signal);
    return parseServices(result.stdout);
  }

  /**
   * Get one service by name.
   *
   * @example
   * const service = await vm.services.get("web");
   * console.log(service.pid);
   */
  async get(name: string, options?: { signal?: AbortSignal }): Promise<Service> {
    const result = await this.#run(["/usr/bin/svc", "get", name, "--json"], options?.signal);
    return parseService(result.stdout);
  }

  /**
   * Start a service now and after every wake.
   *
   * @example
   * const service = await vm.services.start("web");
   * console.log(service.state);
   */
  async start(name: string, options?: { signal?: AbortSignal }): Promise<Service> {
    return this.#change("start", name, options);
  }

  /**
   * Stop a service; it stays stopped across sleep and wake.
   *
   * @example
   * const service = await vm.services.stop("web");
   * console.log(service.state);
   */
  async stop(name: string, options?: { signal?: AbortSignal }): Promise<Service> {
    return this.#change("stop", name, options);
  }

  /**
   * Restart a service and wait until it runs again.
   *
   * @example
   * const service = await vm.services.restart("web");
   * console.log(service.restarts);
   */
  async restart(name: string, options?: { signal?: AbortSignal }): Promise<Service> {
    return this.#change("restart", name, options);
  }

  /**
   * Remove a service definition and stop the service.
   *
   * @example
   * await vm.services.remove("web");
   */
  async remove(name: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#run(["/usr/bin/svc", "rm", name], options?.signal);
  }

  /**
   * Read the log of a service.
   *
   * @example
   * console.log(await vm.services.logs("web"));
   */
  async logs(name: string, options?: { signal?: AbortSignal }): Promise<string> {
    const result = await this.#run(["/usr/bin/svc", "logs", name], options?.signal);
    return result.stdout;
  }

  async #waitRunning(name: string, options: ServiceAddOptions): Promise<Service> {
    const deadline = Date.now() + (options.timeout ?? 60) * 1000;
    const signal = options.signal === undefined ? {} : { signal: options.signal };
    for (;;) {
      const service = await this.get(name, signal);
      if (service.state === "running") {
        return service;
      }
      const remaining = deadline - Date.now();
      if (remaining <= 0) {
        throw new SlashinfraError({
          status: 408,
          code: "wait_timeout",
          summary: "The state did not change in time.",
          fix: "Wait again.",
        });
      }
      await pause(Math.min(WAIT_INTERVAL_MS, remaining), options.signal);
    }
  }

  async #change(
    action: "start" | "stop" | "restart",
    name: string,
    options?: { signal?: AbortSignal },
  ): Promise<Service> {
    await this.#run(["/usr/bin/svc", action, name], options?.signal);
    return this.get(name, options);
  }

  async #run(argv: string[], signal: AbortSignal | undefined): Promise<ExecResult> {
    const result = await this.#exec(argv, signal === undefined ? {} : { signal });
    if (result.exitCode !== 0) {
      const message =
        result.stderr.trim() || result.stdout.trim() || `svc exited with ${result.exitCode}.`;
      throw new SlashinfraError({ status: 200, code: "svc_failed", summary: message });
    }
    return result;
  }
}

function sameDefinition(service: Service, program: string[], options?: ServiceAddOptions): boolean {
  return (
    sameStrings(service.command, program) &&
    service.port === (options?.port ?? null) &&
    service.dir === (options?.dir ?? null) &&
    sameEnvironment(service.env, options?.env ?? {}) &&
    sameStrings(service.needs, options?.needs ?? [])
  );
}

function sameStrings(left: string[], right: string[]): boolean {
  return left.length === right.length && left.every((value, index) => value === right[index]);
}

function sameEnvironment(left: Record<string, string>, right: Record<string, string>): boolean {
  const names = Object.keys(left);
  return (
    names.length === Object.keys(right).length &&
    names.every((name) => Object.hasOwn(right, name) && left[name] === right[name])
  );
}

function pause(ms: number, signal: AbortSignal | undefined): Promise<void> {
  return new Promise((resolve, reject) => {
    const onAbort = (): void => {
      clearTimeout(timer);
      // eslint-disable-next-line typescript/prefer-promise-reject-errors -- AbortSignal.reason is unknown by design
      reject(signal?.reason ?? new Error("Aborted"));
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    if (signal?.aborted === true) {
      onAbort();
      return;
    }
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

function parseService(text: string): Service {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    throw new SlashinfraError({
      status: 0,
      code: "invalid_response",
      summary: "svc get did not return JSON.",
    });
  }
  if (!isService(parsed)) {
    throw new SlashinfraError({
      status: 0,
      code: "invalid_response",
      summary: "svc get returned an invalid service.",
    });
  }
  return parsed;
}

function parseServices(text: string): Service[] {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    throw new SlashinfraError({
      status: 0,
      code: "invalid_response",
      summary: "svc ls did not return JSON.",
    });
  }
  if (!Array.isArray(parsed) || !parsed.every(isService)) {
    throw new SlashinfraError({
      status: 0,
      code: "invalid_response",
      summary: "svc ls returned an invalid service list.",
    });
  }
  return parsed;
}

function isServiceState(value: unknown): value is ServiceState {
  return value === "stopped" || value === "starting" || value === "running" || value === "backoff";
}

function isService(value: unknown): value is Service {
  return (
    isRecord(value) &&
    typeof value.name === "string" &&
    isServiceState(value.state) &&
    (typeof value.pid === "number" || value.pid === null) &&
    typeof value.restarts === "number" &&
    (typeof value.port === "number" || value.port === null) &&
    Array.isArray(value.command) &&
    value.command.every((item) => typeof item === "string") &&
    (typeof value.dir === "string" || value.dir === null) &&
    isRecord(value.env) &&
    Object.values(value.env).every((item) => typeof item === "string") &&
    Array.isArray(value.needs) &&
    value.needs.every((item) => typeof item === "string")
  );
}

/**
 * The state of a service, as `svc ls --json` reports it.
 *
 * @example
 * const service = await vm.services.get("web");
 * if (service.state === "running") console.log(service.pid);
 */
export type ServiceState = "stopped" | "starting" | "running" | "backoff";

/**
 * One supervised service of an SVM, as `svc ls --json` and `svc get --json` report it.
 *
 * @example
 * const service = await vm.services.add("web", ["npm", "start"], { port: 3000 });
 * console.log(service.state, service.port);
 */
export interface Service {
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
export interface ServiceAddOptions {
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
