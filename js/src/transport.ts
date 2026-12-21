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
  reauthorize?: (() => Promise<RequestInit>) | undefined;
  invalidateAuth?: (() => void) | undefined;
}

export interface LocalDirectories {
  tar(path: string): Promise<Uint8Array>;
  extract(path: string, data: Uint8Array): Promise<void>;
}

export interface SvmTransport {
  origin: string;
  headers: Record<string, string>;
  authorize?: (() => Promise<Record<string, string>>) | undefined;
  invalidate?: (() => void) | undefined;
  fetch: typeof fetch;
  maxRetries: number;
  local?: LocalDirectories | undefined;
}

export class SvmClient {
  readonly origin: string;
  readonly headers: Record<string, string>;
  readonly maxRetries: number;
  readonly transport: typeof fetch;
  readonly authorize: (() => Promise<Record<string, string>>) | undefined;
  readonly invalidate: (() => void) | undefined;
  readonly local: LocalDirectories | undefined;

  constructor(options: SvmTransport) {
    this.origin = options.origin;
    this.headers = options.headers;
    this.authorize = options.authorize;
    this.invalidate = options.invalidate;
    this.maxRetries = options.maxRetries;
    this.transport = options.fetch;
    this.local = options.local;
  }

  url(path: string, query?: Query): string {
    return appendQuery(`${this.origin}${encodePath(path)}`, query);
  }

  async send(url: string, init: RequestInit, options: SendOptions): Promise<Response> {
    const buildInit = async (): Promise<RequestInit> => {
      const auth = this.authorize === undefined ? this.headers : await this.authorize();
      const headers = new Headers(init.headers);
      for (const [name, value] of Object.entries(auth)) {
        headers.set(name, value);
      }
      return { ...init, headers };
    };
    const reauthorize =
      options.reauthorize ??
      (this.invalidate === undefined
        ? undefined
        : async (): Promise<RequestInit> => {
            this.invalidate?.();
            return buildInit();
          });
    return sendWithRetries(this.transport, this.maxRetries, url, await buildInit(), {
      ...options,
      ...(reauthorize === undefined ? {} : { reauthorize }),
      ...(this.invalidate === undefined ? {} : { invalidateAuth: this.invalidate }),
    });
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
  const statusAttempts = Math.min(maxRetries, 4);
  let retries = 0;
  let currentInit = init;
  let authRetried = false;
  while (true) {
    const deadline = requestSignal(options.signal, options.timeoutMs);
    try {
      const request: RequestInit = { ...currentInit, redirect: "manual" };
      if (deadline.signal !== undefined) {
        request.signal = deadline.signal;
      }
      const response = await transport(url, request);
      if (response.ok) {
        return response;
      }
      if (!authRetried && isInvalidTokenResponse(response) && options.reauthorize !== undefined) {
        authRetried = true;
        if (isReadableStream(currentInit.body)) {
          options.invalidateAuth?.();
          throw await errorFromResponse(response, url);
        }
        await response.body?.cancel();
        currentInit = await options.reauthorize();
        continue;
      }
      if (
        retries < statusAttempts &&
        isRetryStatus(response.status, options.retry) &&
        !isReadableStream(currentInit.body)
      ) {
        const wait = retryDelay(response, retries);
        await response.body?.cancel();
        await sleep(wait, options.signal);
        retries += 1;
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
      if (retries < attempts) {
        await sleep(backoff(retries), options.signal);
        retries += 1;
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
}

function isReadableStream(body: BodyInit | null | undefined): boolean {
  return (
    body !== null &&
    typeof body === "object" &&
    "getReader" in body &&
    typeof body.getReader === "function"
  );
}

function isInvalidTokenResponse(response: Response): boolean {
  return (
    response.status === 401 &&
    (response.headers.get("www-authenticate") ?? "").toLowerCase().includes("invalid_token")
  );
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

function isRetryStatus(status: number, idempotent: boolean): boolean {
  return status === 429 || (idempotent && status === 503);
}

function retryDelay(response: Response, attempt: number): number {
  const header = response.headers.get("retry-after");
  if (header !== null) {
    const seconds = Number(header);
    if (Number.isFinite(seconds) && seconds >= 0) {
      return Math.min(seconds * 1000, 30_000);
    }
    const date = Date.parse(header);
    if (Number.isFinite(date)) {
      return Math.min(Math.max(date - Date.now(), 0), 30_000);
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
