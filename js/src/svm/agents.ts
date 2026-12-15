import { NotFoundError, SlashinfraError } from "../errors.js";
import type { Exec, ExecEvent, ExecResult } from "./types.js";

const AGENT = "/usr/local/bin/agent";
const SESSION_TIMEOUT_MS = 10_000;
const SESSION_POLL_MS = 100;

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
export class Agents {
  readonly #exec: Exec;

  /**
   * @internal
   */
  constructor(exec: Exec) {
    this.#exec = exec;
  }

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
  async run(options: AgentRunOptions): Promise<AgentRun> {
    const name = `agent-${randomSuffix()}`;
    const argv = [AGENT, "run", "--agent", options.agent, "--name", name];
    if (options.cwd !== undefined) {
      argv.push("--cwd", options.cwd);
    }
    if (options.session !== undefined) {
      argv.push("--session", options.session);
    }
    argv.push("--json", "--", options.prompt);
    const stream = this.#exec.stream(
      argv,
      options.signal === undefined ? {} : { signal: options.signal },
    );
    const source = new AgentSource(this.#exec, name, stream, options.signal);
    await source.started();
    const session = options.session ?? (await this.#waitForSession(name, options.signal));
    return new AgentRun(this.#exec, name, session, source);
  }

  /**
   * Send the next prompt of a session; the run keeps the session's terminal.
   *
   * @example
   * const run = await vm.agents.send("s-1", "Add a reset button");
   * await run.wait();
   */
  async send(
    session: string,
    prompt: string,
    options?: { signal?: AbortSignal },
  ): Promise<AgentRun> {
    const stream = this.#exec.stream(
      [AGENT, "send", session, "--json", "--", prompt],
      options?.signal === undefined ? {} : { signal: options.signal },
    );
    const source = new AgentSource(this.#exec, "", stream, options?.signal);
    await source.started();
    const found = (await this.sessions(options)).find((row) => row.session === session);
    if (found === undefined) {
      throw new SlashinfraError({
        status: 0,
        code: "invalid_response",
        summary: `The agent session ${session} has no run.`,
      });
    }
    source.name = found.name;
    return new AgentRun(this.#exec, found.name, session, source);
  }

  /**
   * List the agent sessions of the SVM, newest change first.
   *
   * @example
   * for (const session of await vm.agents.sessions()) {
   *   console.log(session.name, session.agent, session.state);
   * }
   */
  async sessions(options?: { signal?: AbortSignal }): Promise<AgentSessionInfo[]> {
    const result = await runAgent(this.#exec, [AGENT, "sessions", "--json"], options?.signal);
    return parseAgentSessions(result.stdout);
  }

  async #waitForSession(name: string, signal: AbortSignal | undefined): Promise<string> {
    const deadline = Date.now() + SESSION_TIMEOUT_MS;
    for (;;) {
      const found = (await this.sessions(signal === undefined ? {} : { signal })).find(
        (row) => row.name === name,
      );
      if (found !== undefined) {
        return found.session;
      }
      if (signal?.aborted === true) {
        throw new SlashinfraError({
          status: 0,
          code: "aborted",
          summary: "The request was aborted.",
        });
      }
      if (Date.now() >= deadline) {
        throw new SlashinfraError({
          status: 0,
          code: "agent_session",
          summary: `The agent run ${name} did not report a session.`,
        });
      }
      await new Promise((resolve) => {
        setTimeout(resolve, SESSION_POLL_MS);
      });
    }
  }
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
export class AgentRun {
  /** The terminal that holds the run. */
  readonly name: string;

  /** The agent's session, for `vm.agents.send`. */
  readonly session: string;

  readonly #exec: Exec;
  readonly #source: AgentSource;

  /**
   * @internal
   */
  constructor(exec: Exec, name: string, session: string, source: AgentSource) {
    this.#exec = exec;
    this.name = name;
    this.session = session;
    this.#source = source;
  }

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
  events(): AsyncIterable<AgentEvent> {
    return this.#source.events();
  }

  /**
   * Wait for the run to end.
   *
   * @example
   * const { exitCode, session } = await run.wait();
   * console.log(exitCode, session);
   */
  async wait(): Promise<AgentRunResult> {
    return this.#source.wait();
  }

  /**
   * Stop the running turn; the session stays for `vm.agents.send`.
   *
   * @example
   * await run.interrupt();
   */
  async interrupt(options?: { signal?: AbortSignal }): Promise<void> {
    await runAgent(this.#exec, [AGENT, "interrupt", this.name], options?.signal);
  }
}

class AgentSource {
  readonly #exec: Exec;
  readonly #signal: AbortSignal | undefined;
  readonly #walker: AsyncGenerator<AgentEvent>;
  #name: string;
  #first: AgentEvent | undefined;
  #done: AgentRunResult | undefined;
  #received = 0;
  #stderr = "";
  #buffer = "";
  #begun = false;

  constructor(
    exec: Exec,
    name: string,
    initial: AsyncIterable<ExecEvent>,
    signal: AbortSignal | undefined,
  ) {
    this.#exec = exec;
    this.#name = name;
    this.#signal = signal;
    this.#walker = this.#walk(initial);
  }

  // eslint-disable-next-line accessor-pairs -- write-only by design
  set name(name: string) {
    this.#name = name;
  }

  async started(): Promise<void> {
    const next = await this.#walker.next();
    if (next.done === true) {
      throw new SlashinfraError({
        status: 0,
        code: "agent_failed",
        summary: this.#message("The agent run ended before it started."),
      });
    }
    this.#first = next.value;
  }

  events(): AsyncIterable<AgentEvent> {
    return this.#iterate();
  }

  async *#iterate(): AsyncGenerator<AgentEvent> {
    if (this.#first !== undefined) {
      const first = this.#first;
      this.#first = undefined;
      yield first;
    }
    for (;;) {
      const next = await this.#walker.next();
      if (next.done === true) {
        return;
      }
      yield next.value;
    }
  }

  async wait(): Promise<AgentRunResult> {
    for await (const event of this.#iterate()) {
      if (event.type === "done") {
        return { exitCode: event.exitCode, session: event.session };
      }
    }
    if (this.#done === undefined) {
      throw new SlashinfraError({
        status: 0,
        code: "stream_ended",
        summary: "The agent stream ended before its done event.",
      });
    }
    return this.#done;
  }

  async *#walk(stream: AsyncIterable<ExecEvent>): AsyncGenerator<AgentEvent> {
    let current = stream;
    let exited: ExecEvent | undefined;
    for (;;) {
      exited = undefined;
      try {
        // eslint-disable-next-line max-depth -- one level per parsed event kind
        for await (const chunk of current) {
          // eslint-disable-next-line max-depth -- one level per parsed event kind
          if (chunk.type === "stdout") {
            // eslint-disable-next-line max-depth -- one level per parsed event kind
            for (const event of this.#lines(chunk.data)) {
              this.#begun = true;
              // eslint-disable-next-line max-depth -- one level per parsed event kind
              if (event.type === "done") {
                this.#done = { exitCode: event.exitCode, session: event.session };
                yield event;
                return;
              }
              yield event;
            }
          } else if (chunk.type === "stderr") {
            this.#stderr += chunk.data;
          } else {
            exited = chunk;
          }
        }
      } catch (error) {
        if (!this.#begun || this.#signal?.aborted === true) {
          throw error;
        }
        // A dropped stream resumes from the last complete line; a partial line is sent again by the follow.
        this.#buffer = "";
      }
      if (
        exited !== undefined &&
        exited.type === "exit" &&
        exited.exitCode !== 0 &&
        !exited.timedOut
      ) {
        const message = this.#message(`agent exited with ${exited.exitCode}.`);
        if (exited.exitCode === 3) {
          throw new NotFoundError({ status: 404, code: "not_found", summary: message });
        }
        throw new SlashinfraError({ status: 0, code: "agent_failed", summary: message });
      }
      current = this.#exec.stream(
        [AGENT, "follow", this.#name, "--from", String(this.#received), "--json"],
        this.#signal === undefined ? {} : { signal: this.#signal },
      );
    }
  }

  *#lines(data: string): Generator<AgentEvent> {
    this.#buffer += data;
    let index = this.#buffer.indexOf("\n");
    while (index >= 0) {
      const line = this.#buffer.slice(0, index).trim();
      this.#buffer = this.#buffer.slice(index + 1);
      index = this.#buffer.indexOf("\n");
      if (line.length === 0) {
        continue;
      }
      const event = parseAgentEvent(line);
      this.#received += 1;
      yield event;
    }
  }

  #message(fallback: string): string {
    return this.#stderr.trim() || fallback;
  }
}

async function runAgent(
  exec: Exec,
  argv: string[],
  signal: AbortSignal | undefined,
): Promise<ExecResult> {
  const result = await exec(argv, signal === undefined ? {} : { signal });
  if (result.exitCode === 0) {
    return result;
  }
  const message =
    result.stderr.trim() || result.stdout.trim() || `agent exited with ${result.exitCode}.`;
  if (result.exitCode === 3) {
    throw new NotFoundError({ status: 404, code: "not_found", summary: message });
  }
  throw new SlashinfraError({ status: 0, code: "agent_failed", summary: message });
}

function parseAgentEvent(line: string): AgentEvent {
  let parsed: unknown;
  try {
    parsed = JSON.parse(line);
  } catch {
    throw new SlashinfraError({
      status: 0,
      code: "invalid_response",
      summary: "The agent stream carried invalid JSON.",
    });
  }
  if (isRecord(parsed) && parsed.type === "text" && typeof parsed.text === "string") {
    return { type: "text", text: parsed.text };
  }
  if (isRecord(parsed) && parsed.type === "tool" && typeof parsed.name === "string") {
    return { type: "tool", name: parsed.name, input: parsed.input };
  }
  if (isRecord(parsed) && parsed.type === "status" && isAgentState(parsed.state)) {
    return { type: "status", state: parsed.state };
  }
  if (
    isRecord(parsed) &&
    parsed.type === "done" &&
    typeof parsed.session === "string" &&
    typeof parsed.exit_code === "number"
  ) {
    return { type: "done", session: parsed.session, exitCode: parsed.exit_code };
  }
  throw new SlashinfraError({
    status: 0,
    code: "invalid_response",
    summary: "The agent stream carried an invalid event.",
  });
}

function parseAgentSessions(text: string): AgentSessionInfo[] {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    throw new SlashinfraError({
      status: 0,
      code: "invalid_response",
      summary: "agent sessions did not return JSON.",
    });
  }
  if (!Array.isArray(parsed)) {
    throw new SlashinfraError({
      status: 0,
      code: "invalid_response",
      summary: "agent sessions returned an invalid list.",
    });
  }
  return parsed.map(toAgentSessionInfo);
}

function toAgentSessionInfo(value: unknown): AgentSessionInfo {
  if (!isRecord(value)) {
    throw new SlashinfraError({
      status: 0,
      code: "invalid_response",
      summary: "agent sessions returned an invalid session.",
    });
  }
  const { session, agent, state, name, cwd, updated_ms } = value;
  if (
    typeof session !== "string" ||
    !isAgentName(agent) ||
    !isAgentState(state) ||
    typeof name !== "string" ||
    typeof cwd !== "string" ||
    typeof updated_ms !== "number"
  ) {
    throw new SlashinfraError({
      status: 0,
      code: "invalid_response",
      summary: "agent sessions returned an invalid session.",
    });
  }
  return { session, agent, state, name, cwd, updatedMs: updated_ms };
}

function isAgentName(value: unknown): value is AgentName {
  return value === "claude" || value === "codex" || value === "opencode";
}

function isAgentState(value: unknown): value is AgentState {
  return value === "working" || value === "blocked" || value === "done" || value === "error";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function randomSuffix(): string {
  const alphabet = "abcdefghijklmnopqrstuvwxyz0123456789";
  const bytes = new Uint8Array(4);
  globalThis.crypto.getRandomValues(bytes);
  let suffix = "";
  for (const byte of bytes) {
    suffix += alphabet[byte % alphabet.length];
  }
  return suffix;
}
/**
 * A coding agent that `vm.agents` runs headless in a kept terminal.
 *
 * @example
 * const run = await vm.agents.run({ agent: "claude", prompt: "Build a counter page" });
 */
export type AgentName = "claude" | "codex" | "opencode";

/**
 * The state of an agent run, as the guest `agent` program reports it.
 *
 * @example
 * for await (const event of run.events()) {
 *   if (event.type === "status") console.log(event.state);
 * }
 */
export type AgentState = "working" | "blocked" | "done" | "error";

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
export type AgentEvent =
  | { type: "text"; text: string }
  | { type: "tool"; name: string; input: unknown }
  | { type: "status"; state: AgentState }
  | { type: "done"; session: string; exitCode: number };

/**
 * The options of `vm.agents.run`.
 *
 * @example
 * const run = await vm.agents.run({ agent: "codex", prompt: "Add tests", cwd: "/home/user/app" });
 */
export interface AgentRunOptions {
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
export interface AgentSessionInfo {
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
export interface AgentRunResult {
  /** The exit code of the agent. */
  exitCode: number;
  /** The agent's session. */
  session: string;
}
