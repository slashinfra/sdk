import { PROGRAM_PATHS } from "../generated/guest.js";
import { serviceCommand } from "./shared.js";
import { field, parseRecord, parseRecords, runProgram } from "./program.js";
import type { Exec } from "./types.js";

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
export class Terminal {
  /** The terminal name. */
  readonly name: string;

  /** The terminal as last read from the guest program. */
  info: TerminalInfo;

  readonly #exec: Exec;
  readonly #connect: (name: string, signal?: AbortSignal) => Promise<TerminalStream>;

  /**
   * @internal
   */
  constructor(
    exec: Exec,
    connect: (name: string, signal?: AbortSignal) => Promise<TerminalStream>,
    info: TerminalInfo,
  ) {
    this.#exec = exec;
    this.#connect = connect;
    this.info = info;
    this.name = info.name;
  }

  /**
   * Read the screen and history of the terminal as text.
   *
   * @example
   * console.log(await terminal.read({ lines: 50 }));
   */
  async read(options?: { lines?: number; signal?: AbortSignal }): Promise<string> {
    const argv = [PROGRAM_PATHS.terminal, "read", this.name];
    if (options?.lines !== undefined) {
      argv.push("--lines", String(options.lines));
    }
    const result = await runProgram(this.#exec, "terminal", argv, options?.signal);
    return result.stdout;
  }

  /**
   * Paste text into the terminal and press enter.
   *
   * @example
   * await terminal.send("npm test");
   */
  async send(text: string, options?: { signal?: AbortSignal }): Promise<void> {
    await runProgram(
      this.#exec,
      "terminal",
      [PROGRAM_PATHS.terminal, "send", this.name, text],
      options?.signal,
    );
  }

  /**
   * Press keys in the terminal, such as `enter`, `ctrl+c` or `up`.
   *
   * @example
   * await terminal.keys(["ctrl+c"]);
   */
  async keys(keys: string[], options?: { signal?: AbortSignal }): Promise<void> {
    if (keys.length === 0) {
      throw new RangeError("terminals.keys needs at least one key.");
    }
    await runProgram(
      this.#exec,
      "terminal",
      [PROGRAM_PATHS.terminal, "keys", this.name, ...keys],
      options?.signal,
    );
  }

  /**
   * Wait until the terminal is idle, or until the output text is printed.
   *
   * @example
   * await terminal.wait({ output: "ready", timeout: 60 });
   */
  async wait(options?: TerminalWaitOptions): Promise<void> {
    const argv = [PROGRAM_PATHS.terminal, "wait", this.name];
    if (options?.output !== undefined) {
      argv.push("--output", options.output);
    }
    if (options?.timeout !== undefined) {
      if (!Number.isFinite(options.timeout) || options.timeout <= 0) {
        throw new RangeError("timeout must be a positive number of seconds.");
      }
      argv.push("--timeout", String(Math.ceil(options.timeout)));
    }
    await runProgram(this.#exec, "terminal", argv, options?.signal);
  }

  /**
   * End the program of the terminal.
   *
   * @example
   * await terminal.kill();
   */
  async kill(options?: { signal?: AbortSignal }): Promise<void> {
    await runProgram(
      this.#exec,
      "terminal",
      [PROGRAM_PATHS.terminal, "kill", this.name],
      options?.signal,
    );
  }

  /**
   * Remove an exited terminal.
   *
   * @example
   * await terminal.remove();
   */
  async remove(options?: { signal?: AbortSignal }): Promise<void> {
    await runProgram(
      this.#exec,
      "terminal",
      [PROGRAM_PATHS.terminal, "rm", this.name],
      options?.signal,
    );
  }

  /**
   * Attach to the terminal as a byte stream; closing the stream detaches.
   *
   * @example
   * const stream = await terminal.attach();
   * stream.write("ls\r");
   * stream.close();
   */
  async attach(options?: { signal?: AbortSignal }): Promise<TerminalStream> {
    return this.#connect(this.name, options?.signal);
  }
}

/**
 * The persistent terminals of one SVM, kept by the guest `terminal` program.
 *
 * @example
 * const terminal = await vm.terminals.create({ name: "dev", command: "npm run dev" });
 * await terminal.send("echo ready");
 */
export class Terminals {
  readonly #exec: Exec;
  readonly #connect: (name: string, signal?: AbortSignal) => Promise<TerminalStream>;

  /**
   * @internal
   */
  constructor(
    exec: Exec,
    connect: (name: string, signal?: AbortSignal) => Promise<TerminalStream>,
  ) {
    this.#exec = exec;
    this.#connect = connect;
  }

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
  async create(options: TerminalCreateOptions = {}): Promise<Terminal> {
    const argv = [PROGRAM_PATHS.terminal, "new"];
    if (options.name !== undefined) {
      argv.push("--name", options.name);
    }
    if (options.cwd !== undefined) {
      argv.push("--cwd", options.cwd);
    }
    if (options.labels !== undefined) {
      for (const [key, value] of Object.entries(options.labels)) {
        argv.push("--label", `${key}=${value}`);
      }
    }
    if (options.command !== undefined) {
      argv.push("--", ...serviceCommand(options.command, "terminals.create"));
    }
    const result = await runProgram(this.#exec, "terminal", argv, options.signal);
    const name = parseCreatedName(result.stdout);
    return this.get(name, options.signal === undefined ? {} : { signal: options.signal });
  }

  /**
   * List the persistent terminals, optionally only those carrying a label.
   *
   * @example
   * for (const terminal of await vm.terminals.list({ label: { team: "core" } })) {
   *   console.log(terminal.name, terminal.state);
   * }
   */
  async list(options?: {
    label?: Record<string, string>;
    signal?: AbortSignal;
  }): Promise<TerminalInfo[]> {
    const argv = [PROGRAM_PATHS.terminal, "ls"];
    if (options?.label !== undefined) {
      for (const [key, value] of Object.entries(options.label)) {
        argv.push("--label", `${key}=${value}`);
      }
    }
    argv.push("--json");
    const result = await runProgram(this.#exec, "terminal", argv, options?.signal);
    return parseTerminalList(result.stdout);
  }

  /**
   * Get one terminal by name as a handle.
   *
   * @example
   * const terminal = await vm.terminals.get("dev");
   * console.log(await terminal.read());
   */
  async get(name: string, options?: { signal?: AbortSignal }): Promise<Terminal> {
    const result = await runProgram(
      this.#exec,
      "terminal",
      [PROGRAM_PATHS.terminal, "get", name, "--json"],
      options?.signal,
    );
    return new Terminal(this.#exec, this.#connect, parseTerminalInfoText(result.stdout));
  }

  /**
   * Attach to a terminal by name as a byte stream; a missing name creates it with a login shell.
   *
   * @example
   * const stream = await vm.terminals.attach("dev");
   * stream.write("ls\r");
   * stream.close();
   */
  async attach(name: string, options?: { signal?: AbortSignal }): Promise<TerminalStream> {
    return this.#connect(name, options?.signal);
  }
}

function parseCreatedName(text: string): string {
  const record = parseRecord(
    text,
    "TerminalCreated",
    "terminal new did not return JSON.",
    "terminal new returned no name.",
  );
  return field<string>(record, "name");
}

function parseTerminalInfoText(text: string): TerminalInfo {
  const record = parseRecord(
    text,
    "Terminal",
    "terminal get did not return JSON.",
    "terminal returned an invalid terminal.",
  );
  return toTerminalInfo(record);
}

function parseTerminalList(text: string): TerminalInfo[] {
  return parseRecords(
    text,
    "Terminal",
    "terminal ls did not return JSON.",
    "terminal ls returned an invalid list.",
    "terminal returned an invalid terminal.",
  ).map(toTerminalInfo);
}

function toTerminalInfo(record: Record<string, unknown>): TerminalInfo {
  return {
    name: field<string>(record, "name"),
    command: field<string[]>(record, "command"),
    state: field<TerminalState>(record, "state"),
    exitCode: field<number | null>(record, "exit_code"),
    labels: field<Record<string, string>>(record, "labels"),
    createdMs: field<number>(record, "created_ms"),
  };
}

/**
 * The state of a persistent terminal: `running`, or `exited` when its program ended.
 *
 * @example
 * const terminal = await vm.terminals.get("dev");
 * if (terminal.info.state === "running") console.log(terminal.info.command);
 */
export type TerminalState = "running" | "exited";

/**
 * One persistent terminal, as the guest `terminal` program reports it.
 *
 * @example
 * const terminals = await vm.terminals.list();
 * console.log(terminals[0]?.name, terminals[0]?.command);
 */
export interface TerminalInfo {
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
export interface TerminalCreateOptions {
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
export interface TerminalWaitOptions {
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
export interface TerminalStream extends AsyncIterable<Uint8Array> {
  /** Send input bytes, or text encoded as UTF-8. Input before open is queued. */
  write(data: string | Uint8Array): void;
  /** Resize the pseudo-terminal. */
  resize(cols: number, rows: number): void;
  /** Detach; the terminal keeps running. */
  close(): void;
}
