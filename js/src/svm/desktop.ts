import { SlashinfraError, errorFromResponse } from "../errors.js";
import type { Browser as PlaywrightBrowser } from "playwright-core";
import { isRecord, serviceCommand } from "./shared.js";
import type { PortLink, PortPresignOptions, PortShare } from "./ports.js";
import type { Exec, ExecResult } from "./types.js";

/**
 * The desktop of one SVM, driven by the guest `desktop` program.
 *
 * The view link is full control of the SVM, like the desktop itself.
 *
 * @example
 * await vm.desktop.start({ width: 1280, height: 800 });
 * const view = await vm.desktop.link({ ttl: 900 });
 * console.log(view.url);
 */
export class Desktop {
  readonly #exec: Exec;
  readonly #presign: (options?: PortPresignOptions) => Promise<PortLink>;
  readonly #readBytes: (path: string, signal?: AbortSignal) => Promise<Uint8Array>;

  /**
   * @internal
   */
  constructor(
    exec: Exec,
    presign: (options?: PortPresignOptions) => Promise<PortLink>,
    readBytes: (path: string, signal?: AbortSignal) => Promise<Uint8Array>,
  ) {
    this.#exec = exec;
    this.#presign = presign;
    this.#readBytes = readBytes;
  }

  /**
   * Start the desktop display and its web view.
   *
   * @example
   * await vm.desktop.start({ width: 1280, height: 800 });
   */
  async start(options?: DesktopStartOptions): Promise<void> {
    const argv = ["/usr/bin/desktop", "start"];
    if (options?.width !== undefined || options?.height !== undefined) {
      if (
        options?.width === undefined ||
        options?.height === undefined ||
        !Number.isInteger(options.width) ||
        !Number.isInteger(options.height) ||
        options.width <= 0 ||
        options.height <= 0
      ) {
        throw new RangeError("desktop.start needs a positive width and height together.");
      }
      argv.push(`${options.width}x${options.height}`);
    }
    await runProgram(this.#exec, argv, options?.signal, "desktop_failed");
  }

  /**
   * Stop the desktop display and its web view.
   *
   * @example
   * await vm.desktop.stop();
   */
  async stop(options?: { signal?: AbortSignal }): Promise<void> {
    await runProgram(this.#exec, ["/usr/bin/desktop", "stop"], options?.signal, "desktop_failed");
  }

  /**
   * Mint a view link for the desktop web view.
   *
   * The link is full control of the SVM, like the desktop itself. `ttl` is in seconds.
   *
   * @example
   * const view = await vm.desktop.link({ ttl: 900 });
   * console.log(view.url);
   */
  async link(options?: { ttl?: number; signal?: AbortSignal }): Promise<PortShare> {
    const presigned = await this.#presign({
      ...(options?.ttl === undefined ? {} : { ttl: options.ttl }),
      ...(options?.signal === undefined ? {} : { signal: options.signal }),
    });
    const url = new URL(presigned.url);
    url.pathname = "/vnc.html";
    url.searchParams.set("autoconnect", "1");
    url.searchParams.set("resize", "remote");
    return { url: url.toString(), expiresAt: presigned.expires_at };
  }

  /**
   * Take a screenshot of the desktop as PNG bytes.
   *
   * @example
   * const png = await vm.desktop.screenshot();
   * console.log(png.length);
   */
  async screenshot(options?: { signal?: AbortSignal }): Promise<Uint8Array> {
    const path = `/tmp/si-screenshot-${globalThis.crypto.randomUUID()}.png`;
    const signal = options?.signal === undefined ? {} : { signal: options.signal };
    try {
      await runProgram(
        this.#exec,
        ["/usr/bin/desktop", "screenshot", path],
        options?.signal,
        "desktop_failed",
      );
      return await this.#readBytes(path, options?.signal);
    } finally {
      await this.#exec(["rm", "-f", path], signal).catch(() => {});
    }
  }

  /**
   * Click at a pixel.
   *
   * @example
   * await vm.desktop.click(500, 300, { button: "right", double: true });
   */
  async click(x: number, y: number, options?: DesktopClickOptions): Promise<void> {
    const argv = ["/usr/bin/desktop", "click", String(x), String(y)];
    if (options?.button !== undefined) {
      argv.push("--button", options.button);
    }
    if (options?.double === true) {
      argv.push("--double");
    }
    await runProgram(this.#exec, argv, options?.signal, "desktop_failed");
  }

  /**
   * Move the pointer to a pixel.
   *
   * @example
   * await vm.desktop.move(500, 300);
   */
  async move(x: number, y: number, options?: { signal?: AbortSignal }): Promise<void> {
    await runProgram(
      this.#exec,
      ["/usr/bin/desktop", "move", String(x), String(y)],
      options?.signal,
      "desktop_failed",
    );
  }

  /**
   * Drag from one pixel to another.
   *
   * @example
   * await vm.desktop.drag([100, 100], [400, 300]);
   */
  async drag(
    from: [number, number],
    to: [number, number],
    options?: { signal?: AbortSignal },
  ): Promise<void> {
    await runProgram(
      this.#exec,
      ["/usr/bin/desktop", "drag", String(from[0]), String(from[1]), String(to[0]), String(to[1])],
      options?.signal,
      "desktop_failed",
    );
  }

  /**
   * Scroll by whole steps.
   *
   * @example
   * await vm.desktop.scroll({ dy: 3 });
   */
  async scroll(options?: DesktopScrollOptions): Promise<void> {
    if (options?.dx === undefined && options?.dy === undefined) {
      throw new RangeError("desktop.scroll needs dx or dy.");
    }
    const argv = ["/usr/bin/desktop", "scroll"];
    if (options?.dx !== undefined) {
      argv.push("--dx", String(options.dx));
    }
    if (options?.dy !== undefined) {
      argv.push("--dy", String(options.dy));
    }
    await runProgram(this.#exec, argv, options?.signal, "desktop_failed");
  }

  /**
   * Type text into the focused window.
   *
   * @example
   * await vm.desktop.type("Hello");
   */
  async type(text: string, options?: { signal?: AbortSignal }): Promise<void> {
    await runProgram(
      this.#exec,
      ["/usr/bin/desktop", "type", text],
      options?.signal,
      "desktop_failed",
    );
  }

  /**
   * Press one key chord, such as `ctrl` then `l`.
   *
   * @example
   * await vm.desktop.press(["ctrl", "l"]);
   */
  async press(keys: string[], options?: { signal?: AbortSignal }): Promise<void> {
    if (keys.length === 0) {
      throw new RangeError("desktop.press needs at least one key.");
    }
    await runProgram(
      this.#exec,
      ["/usr/bin/desktop", "key", ...keys],
      options?.signal,
      "desktop_failed",
    );
  }

  /**
   * Read the pointer position.
   *
   * @example
   * const { x, y } = await vm.desktop.cursor();
   * console.log(x, y);
   */
  async cursor(options?: { signal?: AbortSignal }): Promise<CursorPosition> {
    const result = await runProgram(
      this.#exec,
      ["/usr/bin/desktop", "cursor"],
      options?.signal,
      "desktop_failed",
    );
    let parsed: unknown;
    try {
      parsed = JSON.parse(result.stdout);
    } catch {
      throw new SlashinfraError({
        status: 0,
        code: "invalid_response",
        summary: "desktop cursor did not return JSON.",
      });
    }
    if (!isRecord(parsed) || typeof parsed.x !== "number" || typeof parsed.y !== "number") {
      throw new SlashinfraError({
        status: 0,
        code: "invalid_response",
        summary: "desktop cursor returned an invalid position.",
      });
    }
    return { x: parsed.x, y: parsed.y };
  }

  /**
   * Launch a GUI program on the desktop and return its pid.
   *
   * @example
   * const pid = await vm.desktop.launch(["xterm"]);
   * console.log(pid);
   */
  async launch(command: string | string[], options?: { signal?: AbortSignal }): Promise<number> {
    const argv = ["/usr/bin/desktop", "launch", "--", ...serviceCommand(command, "desktop.launch")];
    const result = await runProgram(this.#exec, argv, options?.signal, "desktop_failed");
    const pid = Number(result.stdout.trim());
    if (!Number.isInteger(pid) || pid <= 0) {
      throw new SlashinfraError({
        status: 0,
        code: "invalid_response",
        summary: "desktop launch did not return a pid.",
      });
    }
    return pid;
  }
}

interface BrowserHost {
  exec: Exec;
  fetch: typeof fetch;
  token: (origin: string) => Promise<string>;
}

interface PlaywrightChromiumLike {
  connectOverCDP(url: string, options?: { headers?: Record<string, string> }): Promise<unknown>;
}

interface PlaywrightCoreLike {
  chromium: PlaywrightChromiumLike;
}

function isPlaywrightBrowser(value: unknown): value is PlaywrightBrowser {
  return typeof value === "object" && value !== null;
}

/**
 * The browser of one SVM, driven by the guest `browser` program.
 *
 * @example
 * const cdp = await vm.browser.cdp();
 * console.log(cdp.url);
 */
export class Browser {
  readonly #host: BrowserHost;
  readonly #loadPlaywright: () => Promise<PlaywrightCoreLike>;

  /**
   * @internal
   */
  constructor(
    host: BrowserHost,
    loadPlaywright: () => Promise<PlaywrightCoreLike> = () => import("playwright-core"),
  ) {
    this.#host = host;
    this.#loadPlaywright = loadPlaywright;
  }

  /**
   * Start (or reuse) Chromium with the DevTools protocol and return its address.
   *
   * `headed` shows the same Chromium on the desktop, starting it first.
   *
   * @example
   * const cdp = await vm.browser.cdp({ headed: true });
   * console.log(cdp.url);
   */
  async cdp(options?: { headed?: boolean; signal?: AbortSignal }): Promise<{ url: string }> {
    const argv = ["/usr/bin/browser", "cdp"];
    if (options?.headed === true) {
      argv.push("--headed");
    }
    const result = await runProgram(this.#host.exec, argv, options?.signal, "browser_failed");
    return { url: parsePrintedUrl(result.stdout, "browser cdp") };
  }

  /**
   * Start (or reuse) the Playwright MCP server over streamable HTTP and return its address.
   *
   * @example
   * const mcp = await vm.browser.mcp();
   * console.log(mcp.url);
   */
  async mcp(options?: { signal?: AbortSignal }): Promise<{ url: string }> {
    const result = await runProgram(
      this.#host.exec,
      ["/usr/bin/browser", "mcp"],
      options?.signal,
      "browser_failed",
    );
    return { url: parsePrintedUrl(result.stdout, "browser mcp") };
  }

  /**
   * Stop the Chromium and the MCP server.
   *
   * @example
   * await vm.browser.stop();
   */
  async stop(options?: { signal?: AbortSignal }): Promise<void> {
    await runProgram(
      this.#host.exec,
      ["/usr/bin/browser", "stop"],
      options?.signal,
      "browser_failed",
    );
  }

  /**
   * Connect Playwright to the Chromium of this SVM over CDP.
   *
   * `playwright-core` is an optional peer dependency; install it to use this method.
   * The DevTools address is read from `GET /json/version` and rewritten to the preview
   * host (`wss://9222-<id>.<domain>/devtools/browser/<id>`), with a token exchanged for
   * the preview host in the `Authorization` and `X-Si-Authorization` headers, so the
   * connection works from outside the SVM.
   *
   * @example
   * const browser = await vm.browser.connect({ headed: true });
   * const page = await browser.newPage();
   * await page.goto("https://example.com");
   */
  async connect(options?: BrowserConnectOptions): Promise<PlaywrightBrowser> {
    const { url } = await this.cdp({
      ...(options?.headed === undefined ? {} : { headed: options.headed }),
      ...(options?.signal === undefined ? {} : { signal: options.signal }),
    });
    const token = await this.#host.token(new URL(url).origin);
    const headers = {
      Authorization: `Bearer ${token}`,
      "X-Si-Authorization": `Bearer ${token}`,
    };
    const response = await this.#host.fetch(`${url.replace(/\/+$/u, "")}/json/version`, {
      headers,
      ...(options?.signal === undefined ? {} : { signal: options.signal }),
    });
    if (!response.ok) {
      throw await errorFromResponse(response);
    }
    const version: unknown = await response.json().catch(() => {});
    if (!isRecord(version) || typeof version.webSocketDebuggerUrl !== "string") {
      throw new SlashinfraError({
        status: 0,
        code: "invalid_response",
        summary: "GET /json/version returned no webSocketDebuggerUrl.",
      });
    }
    let wsUrl: string;
    try {
      const parsed = new URL(version.webSocketDebuggerUrl);
      let id: string | undefined;
      for (const part of parsed.pathname.split("/")) {
        if (part.length > 0) {
          id = part;
        }
      }
      const preview = new URL(url);
      preview.protocol = preview.protocol === "https:" ? "wss:" : "ws:";
      preview.search = "";
      preview.hash = "";
      preview.pathname = id === undefined ? parsed.pathname : `/devtools/browser/${id}`;
      wsUrl = preview.toString();
    } catch {
      throw new SlashinfraError({
        status: 0,
        code: "invalid_response",
        summary: "GET /json/version returned an invalid webSocketDebuggerUrl.",
      });
    }
    let playwright: PlaywrightCoreLike;
    try {
      playwright = await this.#loadPlaywright();
    } catch (error) {
      throw new Error(
        "browser.connect needs playwright-core; install it: npm install playwright-core",
        {
          cause: error,
        },
      );
    }
    const connected: unknown = await playwright.chromium.connectOverCDP(wsUrl, { headers });
    if (!isPlaywrightBrowser(connected)) {
      throw new SlashinfraError({
        status: 0,
        code: "invalid_response",
        summary: "playwright-core did not return a browser.",
      });
    }
    return connected;
  }
}

async function runProgram(
  exec: Exec,
  argv: string[],
  signal: AbortSignal | undefined,
  code: string,
): Promise<ExecResult> {
  const result = await exec(argv, signal === undefined ? {} : { signal });
  if (result.exitCode === 0) {
    return result;
  }
  const message =
    result.stderr.trim() || result.stdout.trim() || `program exited with ${result.exitCode}.`;
  throw new SlashinfraError({ status: 200, code: code, summary: message });
}

function parsePrintedUrl(text: string, what: string): string {
  const match = /https?:\/\/[^\s'"]+/u.exec(text);
  if (match === null) {
    throw new SlashinfraError({
      status: 0,
      code: "invalid_response",
      summary: `${what} printed no URL.`,
    });
  }
  return match[0];
}

/**
 * The pointer position on the desktop.
 *
 * @example
 * const { x, y } = await vm.desktop.cursor();
 * console.log(x, y);
 */
export interface CursorPosition {
  /** The horizontal pixel. */
  x: number;
  /** The vertical pixel. */
  y: number;
}

/**
 * The options of `vm.desktop.start`.
 *
 * @example
 * await vm.desktop.start({ width: 1280, height: 800 });
 */
export interface DesktopStartOptions {
  /** The width in pixels; 1280 by default. */
  width?: number;
  /** The height in pixels; 800 by default. */
  height?: number;
  /** Cancels the start request. */
  signal?: AbortSignal;
}

/**
 * The options of `vm.desktop.click`.
 *
 * @example
 * await vm.desktop.click(500, 300, { button: "right", double: true });
 */
export interface DesktopClickOptions {
  /** The mouse button; `left` by default. */
  button?: "left" | "middle" | "right";
  /** Click twice. */
  double?: boolean;
  /** Cancels the click request. */
  signal?: AbortSignal;
}

/**
 * The options of `vm.desktop.scroll`.
 *
 * @example
 * await vm.desktop.scroll({ dy: 3 });
 */
export interface DesktopScrollOptions {
  /** The horizontal steps; positive is right. */
  dx?: number;
  /** The vertical steps; positive is down. */
  dy?: number;
  /** Cancels the scroll request. */
  signal?: AbortSignal;
}

/**
 * The options of `vm.browser.connect`.
 *
 * @example
 * const browser = await vm.browser.connect({ headed: true });
 * const page = await browser.newPage();
 */
export interface BrowserConnectOptions {
  /** Show the browser on the desktop (starting it first). */
  headed?: boolean;
  /** Cancels the connect requests. */
  signal?: AbortSignal;
}
