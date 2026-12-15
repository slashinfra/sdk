import { ConnectionFailedError, SlashinfraError, errorFromResponse } from "./errors.js";

export type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export type QueryValue =
  | string
  | number
  | boolean
  | null
  | undefined
  | readonly (string | number | boolean)[];

export type Query = Record<string, QueryValue>;

export interface SendOptions {
  retry: boolean;
  signal: AbortSignal | undefined;
  timeoutMs?: number | undefined;
}

export interface SvmTransport {
  origin: string;
  headers: Record<string, string>;
  authorize?: (() => Promise<Record<string, string>>) | undefined;
  fetch: typeof fetch;
  maxRetries: number;
}

export class SvmClient {
  readonly origin: string;
  readonly headers: Record<string, string>;
  readonly maxRetries: number;
  readonly transport: typeof fetch;
  readonly authorize: (() => Promise<Record<string, string>>) | undefined;

  constructor(options: SvmTransport) {
    this.origin = options.origin;
    this.headers = options.headers;
    this.authorize = options.authorize;
    this.maxRetries = options.maxRetries;
    this.transport = options.fetch;
  }

  url(path: string, query?: Query): string {
    return appendQuery(`${this.origin}${encodePath(path)}`, query);
  }

  async send(url: string, init: RequestInit, options: SendOptions): Promise<Response> {
    const auth = this.authorize === undefined ? this.headers : await this.authorize();
    const headers = new Headers(init.headers);
    for (const [name, value] of Object.entries(auth)) {
      headers.set(name, value);
    }
    return sendWithRetries(this.transport, this.maxRetries, url, { ...init, headers }, options);
  }
}

export async function sendWithRetries(
  transport: typeof fetch,
  maxRetries: number,
  url: string,
  init: RequestInit,
  options: SendOptions,
): Promise<Response> {
  const attempts = options.retry ? maxRetries : 0;
  for (let attempt = 0; attempt <= attempts; attempt += 1) {
    const deadline = requestSignal(options.signal, options.timeoutMs);
    try {
      const request: RequestInit = { ...init, redirect: "manual" };
      if (deadline.signal !== undefined) {
        request.signal = deadline.signal;
      }
      const response = await transport(url, request);
      if (response.ok) {
        return response;
      }
      if (attempt < attempts && isRetryStatus(response.status)) {
        const wait = retryDelay(response, attempt);
        await response.body?.cancel();
        await sleep(wait, options.signal);
        continue;
      }
      throw await errorFromResponse(response, url);
    } catch (error) {
      if (error instanceof SlashinfraError) {
        throw error;
      }
      if (options.signal?.aborted === true) {
        throw error;
      }
      if (attempt < attempts) {
        await sleep(backoff(attempt), options.signal);
        continue;
      }
      throw new ConnectionFailedError({
        status: 0,
        code: "network_error",
        summary: `The API could not be reached: ${connectionMessage(error)}.`,
      });
    } finally {
      deadline.cleanup();
    }
  }
  throw new ConnectionFailedError({
    status: 0,
    code: "network_error",
    summary: "The request failed.",
  });
}

export function appendQuery(url: string, query: Query | undefined): string {
  if (query === undefined) {
    return url;
  }
  const parsed = new URL(url);
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null) {
      continue;
    }
    if (Array.isArray(value)) {
      for (const item of value) {
        parsed.searchParams.append(key, String(item));
      }
    } else {
      parsed.searchParams.append(key, String(value));
    }
  }
  return parsed.toString();
}

export function encodePath(path: string): string {
  return path
    .split("/")
    .map((segment) => encodeURIComponent(segment))
    .join("/");
}

function isRetryStatus(status: number): boolean {
  return status === 429 || status === 503;
}

function retryDelay(response: Response, attempt: number): number {
  const header = response.headers.get("retry-after");
  if (header !== null) {
    const seconds = Number(header);
    if (Number.isFinite(seconds) && seconds >= 0) {
      return Math.min(seconds * 1000, 60_000);
    }
    const date = Date.parse(header);
    if (Number.isFinite(date)) {
      return Math.min(Math.max(date - Date.now(), 0), 60_000);
    }
  }
  return backoff(attempt);
}

function backoff(attempt: number): number {
  const base = Math.min(500 * 2 ** attempt, 8000);
  return base * (0.5 + Math.random() * 0.5);
}

function connectionMessage(error: unknown): string {
  return error instanceof Error ? error.message : "The request failed.";
}

interface RequestSignal {
  signal: AbortSignal | undefined;
  cleanup: () => void;
}

function requestSignal(
  signal: AbortSignal | undefined,
  timeoutMs: number | undefined,
): RequestSignal {
  if (timeoutMs === undefined) {
    return { signal, cleanup: () => {} };
  }
  const controller = new AbortController();
  const timer = setTimeout(() => {
    controller.abort(new Error("The request timed out."));
  }, timeoutMs);
  const onAbort = () => {
    controller.abort(signal?.reason);
  };
  if (signal !== undefined) {
    if (signal.aborted) {
      controller.abort(signal.reason);
    } else {
      signal.addEventListener("abort", onAbort, { once: true });
    }
  }
  return {
    signal: controller.signal,
    cleanup: () => {
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
    },
  };
}

function sleep(ms: number, signal: AbortSignal | undefined): Promise<void> {
  if (ms <= 0) {
    return Promise.resolve();
  }
  return new Promise((resolve, reject) => {
    let timer: ReturnType<typeof setTimeout>;
    const cleanup = () => {
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
    };
    const onAbort = () => {
      cleanup();
      // eslint-disable-next-line typescript/prefer-promise-reject-errors -- AbortSignal.reason is unknown by design
      reject(signal?.reason ?? new Error("Aborted"));
    };
    timer = setTimeout(() => {
      cleanup();
      resolve();
    }, ms);
    if (signal?.aborted === true) {
      onAbort();
      return;
    }
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}
