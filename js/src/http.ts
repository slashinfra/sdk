import { version } from "../package.json";
import { nodeLocalDirectories } from "./svm/local.js";
import { Auth } from "./auth.js";
import { SlashinfraError } from "./errors.js";
import {
  type HttpMethod,
  type Query,
  type SendOptions,
  SvmClient,
  appendQuery,
  sendWithRetries,
} from "./transport.js";

export type { HttpMethod, Query } from "./transport.js";

/** The dated API version that every request names. */
export const API_VERSION = "2026-12-10";

/** The SDK version in the `User-Agent` header, read from `package.json` at build time. */
export const SDK_VERSION = version;

export interface HttpClientOptions {
  apiKey: string | undefined;
  baseUrl: string;
  project: string | undefined;
  fetch: typeof fetch;
  timeoutMs: number;
  maxRetries: number;
}

export interface ApiRequestOptions {
  query?: Query;
  body?: unknown;
  headers?: Record<string, string>;
  retry?: boolean;
  signal?: AbortSignal;
}

export class HttpClient {
  readonly apiKey: string | undefined;
  readonly baseUrl: string;
  readonly project: string | undefined;
  readonly timeoutMs: number;
  readonly maxRetries: number;
  readonly transport: typeof fetch;
  readonly auth: Auth;

  constructor(options: HttpClientOptions) {
    this.apiKey = options.apiKey;
    this.baseUrl = options.baseUrl;
    this.project = options.project;
    this.timeoutMs = options.timeoutMs;
    this.maxRetries = options.maxRetries;
    this.transport = options.fetch;
    this.auth = new Auth({
      apiKey: options.apiKey,
      baseUrl: options.baseUrl,
      fetch: options.fetch,
    });
  }

  async call<T>(method: HttpMethod, path: string, options: ApiRequestOptions = {}): Promise<T> {
    const response = await this.request(method, path, options);
    return parseBody<T>(response);
  }

  async callBytes(
    method: HttpMethod,
    path: string,
    options: ApiRequestOptions = {},
  ): Promise<Uint8Array> {
    const response = await this.request(method, path, options);
    return new Uint8Array(await response.arrayBuffer());
  }

  private async request(
    method: HttpMethod,
    path: string,
    options: ApiRequestOptions = {},
  ): Promise<Response> {
    const buildHeaders = async (): Promise<Record<string, string>> => {
      const headers: Record<string, string> = {
        Authorization: await this.auth.authorization(),
        "si-api-version": API_VERSION,
        "User-Agent": `slashinfra-js/${SDK_VERSION}`,
        ...options.headers,
      };
      if (options.body !== undefined) {
        headers["Content-Type"] = "application/json";
      }
      return headers;
    };
    const init: RequestInit = { method, headers: await buildHeaders() };
    if (options.body !== undefined) {
      init.body = JSON.stringify(options.body);
    }
    return this.send(appendQuery(`${this.baseUrl}${path}`, options.query), init, {
      retry: options.retry ?? isIdempotent(method),
      signal: options.signal,
      timeoutMs: this.timeoutMs,
      reauthorize: async () => {
        this.auth.invalidateApi();
        return { ...init, headers: await buildHeaders() };
      },
      invalidateAuth: () => {
        this.auth.invalidateApi();
      },
    });
  }

  svm(origin: string): SvmClient {
    return new SvmClient({
      origin,
      headers: {},
      authorize: async () => ({
        Authorization: `Bearer ${await this.auth.hostToken(origin)}`,
      }),
      invalidate: () => {
        this.auth.invalidateHost(origin);
      },
      fetch: this.transport,
      maxRetries: this.maxRetries,
      local: nodeLocalDirectories,
    });
  }

  send(url: string, init: RequestInit, options: SendOptions): Promise<Response> {
    return sendWithRetries(this.transport, this.maxRetries, url, init, options);
  }
}

export function wholeSeconds(seconds: number): number {
  if (!Number.isFinite(seconds) || seconds <= 0) {
    throw new RangeError("ttl must be a positive number of seconds.");
  }
  return Math.ceil(seconds);
}

function parseBody<T>(response: Response): Promise<T> {
  if (response.status === 204) {
    return Promise.resolve(undefined as T);
  }
  return response.text().then((text) => {
    if (!text) {
      return undefined as T;
    }
    try {
      return JSON.parse(text) as T;
    } catch {
      const contentType = response.headers.get("content-type") ?? "no content type";
      throw new SlashinfraError({
        status: 0,
        code: "invalid_response",
        summary: `The API answered HTTP ${response.status} with a body that is not JSON (${contentType}).`,
      });
    }
  });
}

function isIdempotent(method: HttpMethod): boolean {
  return method === "GET" || method === "PUT" || method === "DELETE";
}
