import { createExec } from "./svm/exec.js";
import { Files } from "./svm/files.js";
import { Jobs } from "./svm/jobs.js";
import { SvmClient, encodePath } from "./transport.js";
import type { Exec } from "./svm/types.js";
import type { Terminal } from "@xterm/xterm";
import type * as FitAddonModule from "@xterm/addon-fit";
import type * as Xterm from "@xterm/xterm";

export {
  AuthenticationError,
  ConflictError,
  ConnectionFailedError,
  NotFoundError,
  PermissionDeniedError,
  PreconditionFailedError,
  RateLimitError,
  SlashinfraError,
  TimeoutError,
  type SlashinfraErrorOptions,
} from "./errors.js";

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
export class Svm {
  /** Run a program, or stream its output. */
  readonly exec: Exec;

  /** Read, write, list and watch files. */
  readonly files: Files;

  /** Start, list, wait on and read jobs. */
  readonly jobs: Jobs;

  readonly #client: SvmClient;
  readonly #token: string;
  readonly #WebSocket: typeof WebSocket | undefined;
  readonly #refresh: (() => Promise<string>) | undefined;

  private constructor(
    client: SvmClient,
    token: string,
    WebSocketImpl: typeof WebSocket | undefined,
    refresh: (() => Promise<string>) | undefined,
  ) {
    this.#client = client;
    this.#token = token;
    this.#WebSocket = WebSocketImpl;
    this.#refresh = refresh;
    this.exec = createExec(client);
    this.files = new Files(client);
    this.jobs = new Jobs(client);
  }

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
  static fromGrant(url: string, options?: SvmOptions): Svm {
    let parsed: URL;
    try {
      parsed = new URL(url);
    } catch {
      throw new TypeError(
        "Svm.fromGrant needs a grant URL, https://<id>.<domain>/?si_access=<jwt>.",
      );
    }
    const token = grantTokenOf(parsed);
    const client = new SvmClient({
      origin: parsed.origin,
      headers: { "X-Si-Authorization": `Bearer ${token}` },
      fetch: options?.fetch ?? fetch,
      maxRetries: 2,
    });
    const WebSocketImpl =
      options?.WebSocket ?? (typeof WebSocket === "undefined" ? undefined : WebSocket);
    return new Svm(client, token, WebSocketImpl, options?.refresh);
  }

  /** The origin of the SVM API that the grant names. */
  get url(): string {
    return this.#client.origin;
  }

  /**
   * The host name of the SVM that the grant names.
   *
   * @example
   * console.log(vm.host);
   */
  get host(): string {
    return new URL(this.#client.origin).hostname;
  }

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
  terminalSocket(options?: TerminalSocketOptions): TerminalSocket {
    const program =
      options?.name === undefined ? (options?.program ?? "/bin/bash") : "/bin/terminal";
    if (program.startsWith("/")) {
      return new Socket({
        url: this.#socketUrl(program, options?.name),
        token: this.#token,
        origin: this.#client.origin,
        refresh: this.#refresh,
        cols: options?.cols ?? 80,
        rows: options?.rows ?? 24,
        WebSocket: this.#WebSocket,
        reconnectOnSleep: program === "/bin/terminal",
      });
    }
    throw new RangeError("The terminal program must be an absolute path.");
  }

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
  async terminal(element: HTMLElement, options?: TerminalOptions): Promise<TerminalSession> {
    let TerminalCtor: typeof Xterm.Terminal;
    let FitAddonCtor: typeof FitAddonModule.FitAddon;
    try {
      const [xterm, fit] = await Promise.all([import("@xterm/xterm"), import("@xterm/addon-fit")]);
      TerminalCtor = xterm.Terminal;
      FitAddonCtor = fit.FitAddon;
    } catch (error) {
      throw new Error(
        "terminal needs @xterm/xterm and @xterm/addon-fit; install both: npm install @xterm/xterm @xterm/addon-fit",
        { cause: error },
      );
    }

    const terminal = new TerminalCtor();
    const fitAddon = new FitAddonCtor();
    terminal.loadAddon(fitAddon);
    terminal.open(element);
    fitAddon.fit();

    const socketOptions: TerminalSocketOptions = {
      cols: terminal.cols,
      rows: terminal.rows,
      name: options?.name ?? "shell",
    };
    const socket = this.terminalSocket(socketOptions);
    const dataSubscription = terminal.onData((data) => {
      socket.send(data);
    });
    const binarySubscription = terminal.onBinary((data) => {
      socket.send(binaryBytes(data));
    });
    const outputSubscription = socket.onData((bytes) => {
      terminal.write(bytes);
    });

    let observer: ResizeObserver | undefined;
    if (typeof ResizeObserver !== "undefined") {
      observer = new ResizeObserver(() => {
        fitAddon.fit();
        socket.resize(terminal.cols, terminal.rows);
      });
      observer.observe(element);
    }

    let closed = false;
    const close = (): void => {
      if (closed) {
        return;
      }
      closed = true;
      observer?.disconnect();
      dataSubscription.dispose();
      binarySubscription.dispose();
      outputSubscription();
      socket.close();
      terminal.dispose();
    };
    return { terminal, socket, close };
  }

  #socketUrl(program: string, name?: string): string {
    const url = new URL(this.#client.origin);
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    url.pathname = encodePath(program);
    url.search = "";
    if (name !== undefined) {
      url.searchParams.set("name", name);
    }
    return url.toString();
  }
}

interface SocketOptions {
  url: string;
  token: string;
  origin: string;
  refresh: (() => Promise<string>) | undefined;
  cols: number;
  rows: number;
  WebSocket: typeof WebSocket | undefined;
  reconnectOnSleep?: boolean;
}

class Socket implements TerminalSocket {
  readonly #url: string;
  readonly #origin: string;
  readonly #refresh: (() => Promise<string>) | undefined;
  readonly #WebSocket: typeof WebSocket | undefined;
  readonly #dataListeners: ((bytes: Uint8Array) => void)[] = [];
  readonly #closeListeners: ((reason: TerminalCloseReason) => void)[] = [];
  readonly #pending: Uint8Array[] = [];
  #token: string;
  #socket: WebSocket | undefined;
  #cols: number;
  #rows: number;
  readonly #reconnectOnSleep: boolean;
  #closed = false;
  #reconnectStarted: number | undefined;
  #attempt = 0;
  #timer: ReturnType<typeof setTimeout> | undefined;
  #presence: ReturnType<typeof setInterval> | undefined;

  constructor(options: SocketOptions) {
    this.#url = options.url;
    this.#token = options.token;
    this.#origin = options.origin;
    this.#refresh = options.refresh;
    this.#WebSocket = options.WebSocket;
    this.#cols = options.cols;
    this.#rows = options.rows;
    this.#reconnectOnSleep = options.reconnectOnSleep ?? false;
    this.#connect();
    this.#startPresence();
  }

  onData(listener: (bytes: Uint8Array) => void): () => void {
    this.#dataListeners.push(listener);
    return () => {
      const index = this.#dataListeners.indexOf(listener);
      if (index >= 0) {
        this.#dataListeners.splice(index, 1);
      }
    };
  }

  onClose(listener: (reason: TerminalCloseReason) => void): () => void {
    this.#closeListeners.push(listener);
    return () => {
      const index = this.#closeListeners.indexOf(listener);
      if (index >= 0) {
        this.#closeListeners.splice(index, 1);
      }
    };
  }

  send(data: string | Uint8Array): void {
    if (this.#closed) {
      return;
    }
    const bytes = typeof data === "string" ? new TextEncoder().encode(data) : data;
    const socket = this.#socket;
    if (socket !== undefined && socket.readyState === 1) {
      socket.send(new Uint8Array(bytes));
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
    this.#cols = cols;
    this.#rows = rows;
    this.#sendText({ cols, rows });
  }

  close(): void {
    this.#finish("closed");
  }

  #connect(): void {
    const WebSocketImpl = this.#WebSocket;
    if (WebSocketImpl === undefined) {
      this.#finish("closed");
      return;
    }
    const socket = new WebSocketImpl(this.#url, [grantProtocol(this.#token)]);
    socket.binaryType = "arraybuffer";
    this.#socket = socket;
    socket.addEventListener("open", () => {
      this.#reconnectStarted = undefined;
      this.#attempt = 0;
      this.#sendText({ cols: this.#cols, rows: this.#rows });
      const pending = this.#pending.splice(0);
      for (const bytes of pending) {
        socket.send(new Uint8Array(bytes));
      }
    });
    socket.addEventListener("message", (event) => {
      this.#receive(event.data);
    });
    socket.addEventListener("close", (event) => {
      this.#onClose(event.code);
    });
  }

  #receive(data: unknown): void {
    if (typeof data === "string") {
      this.#emitData(new TextEncoder().encode(data));
      this.#finish("closed");
      return;
    }
    if (data instanceof ArrayBuffer) {
      this.#emitData(new Uint8Array(data));
      return;
    }
    if (ArrayBuffer.isView(data)) {
      this.#emitData(new Uint8Array(data.buffer, data.byteOffset, data.byteLength));
    }
  }

  #onClose(code: number): void {
    this.#socket = undefined;
    if (this.#closed) {
      return;
    }
    if (code === 1000) {
      this.#finish("ended");
      return;
    }
    if (code === 4001) {
      // A persistent terminal survives the sleep: reconnecting reattaches (and wakes the SVM).
      if (this.#reconnectOnSleep) {
        this.#reconnect();
        return;
      }
      this.#finish("slept");
      return;
    }
    this.#reconnect();
  }

  #reconnect(): void {
    const now = Date.now();
    this.#reconnectStarted ??= now;
    const delay = [1000, 2000, 4000, 8000][Math.min(this.#attempt, 3)] ?? 8000;
    this.#attempt += 1;
    if (now - this.#reconnectStarted + delay > 60_000) {
      this.#finish("closed");
      return;
    }
    this.#timer = setTimeout(() => {
      this.#timer = undefined;
      void this.#reconnectWithFreshGrant();
    }, delay);
  }

  /** The next attempt: a caller's fresh grant URL when it gave `refresh`, else the token the socket started with. */
  async #reconnectWithFreshGrant(): Promise<void> {
    const refresh = this.#refresh;
    if (refresh !== undefined) {
      let url: string;
      try {
        url = await refresh();
      } catch {
        this.#finish("closed");
        return;
      }
      try {
        const parsed = new URL(url);
        if (parsed.origin !== this.#origin) {
          throw new TypeError("the grant is for another SVM");
        }
        this.#token = grantTokenOf(parsed);
      } catch {
        this.#finish("closed");
        return;
      }
    }
    this.#connect();
  }

  #finish(reason: TerminalCloseReason): void {
    if (this.#closed) {
      return;
    }
    this.#closed = true;
    if (this.#timer !== undefined) {
      clearTimeout(this.#timer);
      this.#timer = undefined;
    }
    if (this.#presence !== undefined) {
      clearInterval(this.#presence);
      this.#presence = undefined;
    }
    const socket = this.#socket;
    this.#socket = undefined;
    if (socket !== undefined && (socket.readyState === 0 || socket.readyState === 1)) {
      socket.close(1000);
    }
    this.#pending.length = 0;
    for (const listener of this.#closeListeners.slice()) {
      listener(reason);
    }
  }

  #emitData(bytes: Uint8Array): void {
    for (const listener of this.#dataListeners.slice()) {
      listener(bytes);
    }
  }

  #sendText(value: Record<string, number | boolean>): void {
    const socket = this.#socket;
    if (socket !== undefined && socket.readyState === 1) {
      socket.send(JSON.stringify(value));
    }
  }

  #startPresence(): void {
    if (this.#closed || typeof document === "undefined") {
      return;
    }
    this.#presence = setInterval(() => {
      if (document.visibilityState === "visible") {
        this.#sendText({ present: true });
      }
    }, 10_000);
  }
}

function grantProtocol(token: string): string {
  return `si.grant.${token}`;
}

function grantTokenOf(url: URL): string {
  const token = url.searchParams.get("si_access");
  if (token === null || token.length === 0) {
    throw new TypeError("The grant URL has no si_access token.");
  }
  if (token.startsWith("si_")) {
    throw new TypeError(
      "The browser entry takes a grant, not an si_ API key; pass the url of a Grant.",
    );
  }
  return token;
}

function binaryBytes(data: string): Uint8Array {
  const bytes = new Uint8Array(data.length);
  for (let index = 0; index < data.length; index += 1) {
    bytes[index] = (data.codePointAt(index) ?? 0) & 0xff;
  }
  return bytes;
}
