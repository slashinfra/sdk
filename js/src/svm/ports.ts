import { wholeSeconds } from "../http.js";
import type { components } from "../generated/api.js";
import type { ApiCalls } from "./shared.js";

/**
 * The ports of one SVM.
 *
 * @example
 * const preview = await vm.ports.open(3000, { access: "public" });
 * console.log(preview.url);
 */
export class Ports {
  readonly #api: ApiCalls;

  /**
   * @internal
   */
  constructor(api: ApiCalls) {
    this.#api = api;
  }

  /**
   * Open a port and get its preview.
   *
   * @example
   * const preview: Preview = await vm.ports.open(8080);
   */
  async open(port: number, options?: PortOpenOptions): Promise<Preview> {
    return this.#api.call<Port>("PUT", `/svms/${encodeURIComponent(this.#ref())}/ports/${port}`, {
      body: { access: options?.access ?? "authenticated" },
      ...(options?.signal === undefined ? {} : { signal: options.signal }),
    });
  }

  /**
   * Close a port.
   *
   * @example
   * await vm.ports.close(8080);
   */
  async close(port: number, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#api.call<void>("DELETE", `/svms/${encodeURIComponent(this.#ref())}/ports/${port}`, {
      ...options,
    });
  }

  /**
   * List the open ports.
   *
   * @example
   * for (const port of await vm.ports.list()) console.log(port.port);
   */
  async list(options?: { signal?: AbortSignal }): Promise<Port[]> {
    return this.#api.call<Port[]>("GET", `/svms/${encodeURIComponent(this.#ref())}/ports`, {
      ...options,
    });
  }

  /**
   * Mint a presigned link for a port.
   *
   * `ttl` is in seconds.
   *
   * @example
   * const link: PortLink = await vm.ports.presign(8080, { ttl: 3600 });
   */
  async presign(port: number, options?: PortPresignOptions): Promise<PortLink> {
    const body: { ttl_s?: number } = {};
    if (options?.ttl !== undefined) {
      body.ttl_s = wholeSeconds(options.ttl);
    }
    return this.#api.call<PortLink>(
      "POST",
      `/svms/${encodeURIComponent(this.#ref())}/ports/${port}/url`,
      {
        body,
        ...(options?.signal === undefined ? {} : { signal: options.signal }),
      },
    );
  }

  /**
   * Open a port and mint its presigned link in one call.
   *
   * A public port answers its plain address with no expiry.
   *
   * @example
   * const share = await vm.ports.share(3000, { ttl: 3600 });
   * console.log(share.url, share.expiresAt);
   */
  async share(port: number, options?: PortShareOptions): Promise<PortShare> {
    const access = options?.access ?? "authenticated";
    const signal = options?.signal === undefined ? {} : { signal: options.signal };
    const opened = await this.open(port, { access, ...signal });
    if (access === "public") {
      return { url: opened.url, expiresAt: null };
    }
    const link = await this.presign(port, {
      ...(options?.ttl === undefined ? {} : { ttl: options.ttl }),
      ...signal,
    });
    return { url: link.url, expiresAt: link.expires_at };
  }

  /**
   * Rotate the presigned link of an open port, ending every old link.
   *
   * @example
   * const preview = await vm.ports.rotate(3000);
   * console.log(preview.url);
   */
  async rotate(port: number, options?: { signal?: AbortSignal }): Promise<Preview> {
    return this.#api.call<Port>(
      "POST",
      `/svms/${encodeURIComponent(this.#ref())}/ports/${port}/rotate`,
      { ...options },
    );
  }

  #ref(): string {
    return this.#api.ref();
  }
}

/**
 * One open port of an SVM.
 *
 * @example
 * const ports = await vm.ports.list();
 * console.log(ports[0]?.port);
 */
export type Port = components["schemas"]["Port"];

/**
 * A preview of one open port.
 *
 * `url` is a fresh presigned link for an authenticated port and the plain
 * address of a public one.
 *
 * @example
 * const preview = await vm.ports.open(3000, { access: "public" });
 * console.log(preview.url);
 */
export type Preview = components["schemas"]["Port"];

/**
 * A presigned link of one port and its expiry.
 *
 * @example
 * const link = await vm.ports.presign(3000);
 * console.log(link.url, link.expires_at);
 */
export type PortLink = components["schemas"]["PortLink"];

/**
 * A shared preview: the open port and its link.
 *
 * @example
 * const share = await vm.ports.share(3000);
 * console.log(share.url, share.expiresAt);
 */
export interface PortShare {
  /** The address of the port: a fresh presigned link for an authenticated port, the plain address of a public one. */
  url: string;
  /** When the link expires, as Unix epoch milliseconds, or `null` for a public port. */
  expiresAt: number | null;
}

/**
 * The options of `vm.ports.share`: open and presign in one call.
 *
 * `ttl` is in seconds.
 *
 * @example
 * const share = await vm.ports.share(3000, { ttl: 3600 });
 */
export interface PortShareOptions {
  /** `authenticated` accepts members and link holders; `public` accepts anyone. */
  access?: PortAccess;
  /** The lifetime of the link in seconds, rounded up to whole seconds; one hour by default. */
  ttl?: number;
  /** Cancels the share request. */
  signal?: AbortSignal;
}

/**
 * Who may reach an open port: `authenticated` or `public`, from the spec.
 *
 * @example
 * const access: PortAccess = "authenticated";
 */
export type PortAccess = components["schemas"]["PortOpen"]["access"];

/**
 * The options of `vm.ports.open`.
 *
 * @example
 * const preview = await vm.ports.open(3000, { access: "public" });
 */
export interface PortOpenOptions {
  /** `authenticated` accepts members and link holders; `public` accepts anyone. */
  access?: PortAccess;
  /** Cancels the open request. */
  signal?: AbortSignal;
}

/**
 * The options of `vm.ports.presign`.
 *
 * @example
 * const link = await vm.ports.presign(3000, { ttl: 3600 });
 */
export interface PortPresignOptions {
  /** The lifetime of the link in seconds, rounded up to whole seconds; one hour by default. */
  ttl?: number;
  /** Cancels the request. */
  signal?: AbortSignal;
}
