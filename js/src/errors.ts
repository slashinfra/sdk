import type { Snapshot } from "./svm/snapshots.js";

const STATUS_CODES: Record<number, string> = {
  400: "bad_request",
  401: "unauthorized",
  403: "forbidden",
  404: "not_found",
  405: "method_not_allowed",
  408: "timeout",
  409: "conflict",
  412: "precondition_failed",
  413: "payload_too_large",
  416: "range_not_satisfiable",
  421: "wrong_host",
  429: "too_many_requests",
  500: "internal",
  503: "unavailable",
  507: "insufficient_storage",
};

interface ClientErrorInfo {
  fix: string | undefined;
  prevent: string | undefined;
  docs: string;
}

const CLIENT_ERRORS: Record<string, ClientErrorInfo> = {
  api_key_missing: {
    fix: "Set SI_API_KEY to a key from https://console.slashinfra.com/keys, or pass apiKey.",
    prevent: "Keep the key in a secret store or SI_API_KEY, never in code.",
    docs: "https://slashinfra.com/docs/platform/api-keys",
  },
  old_api_key: {
    fix: "Create a new key at https://console.slashinfra.com/keys and set SI_API_KEY to it.",
    prevent: "Create keys in the console; a key is shown once.",
    docs: "https://slashinfra.com/docs/platform/api-keys",
  },
  network_error: {
    fix: "Check the network and any proxy, then retry.",
    prevent: "Raise maxRetries for unstable networks.",
    docs: "https://slashinfra.com/docs/reference/sdks#retries-and-timeouts",
  },
  invalid_response: {
    fix: "Retry; if it repeats, update the SDK.",
    prevent: "Keep the SDK up to date.",
    docs: "https://slashinfra.com/docs/reference/sdks",
  },
  stream_ended: {
    fix: "Stream the session again: it resumes from the last event.",
    prevent: undefined,
    docs: "https://slashinfra.com/docs/platform/agent-sessions",
  },
  agent_failed: {
    fix: "Read the agent's terminal output for the cause.",
    prevent: undefined,
    docs: "https://slashinfra.com/docs/platform/agent-sessions",
  },
  agent_session: {
    fix: "Read the agent's terminal output for the cause.",
    prevent: undefined,
    docs: "https://slashinfra.com/docs/platform/agent-sessions",
  },
  aborted: {
    fix: undefined,
    prevent: undefined,
    docs: "https://slashinfra.com/docs/reference/sdks",
  },
  invalid_signature: {
    fix: "Verify with the secret returned when the webhook was set or last rotated, and the raw request body.",
    prevent:
      "Store the webhook secret when you set the webhook; rotate it with vm.inbox.webhook.rotate() if it leaks.",
    docs: "https://slashinfra.com/docs/platform/email",
  },
  unexpected_redirect: {
    fix: "Check SI_BASE_URL: an access gate or another server answered instead of the SlashInfra API.",
    prevent: undefined,
    docs: "https://slashinfra.com/docs/reference/sdks",
  },
};

const BODY_LIMIT = 200;

const FIX_OVERRIDES: Record<string, string> = {
  unauthorized: "Set SI_API_KEY to a valid key from https://console.slashinfra.com/keys.",
};

/** The fields of a {@link SlashinfraError}. */
export interface SlashinfraErrorOptions {
  /** The HTTP status, or 0 for a client-side error. */
  status: number;

  /** The stable code of the error, from the error catalog when known. */
  code: string;

  /** The one-sentence description of what happened. */
  summary: string;

  /** The immediate fix, when one is known. */
  fix?: string | undefined;

  /** The permanent fix, when there is one. */
  prevent?: string | undefined;

  /** A docs page for the error. */
  docs?: string | undefined;

  /** The request field the error is about, when the API sent one. */
  field?: string | undefined;

  /** The API's reference id for the request, when it sent one. */
  requestId?: string | undefined;

  /** The `Retry-After` delay in seconds, when the API sent one. */
  retryAfter?: number | undefined;
}

function renderError(options: {
  summary: string;
  code: string;
  fix: string | undefined;
  prevent: string | undefined;
  docs: string;
  field: string | undefined;
  requestId: string | undefined;
}): string {
  const first =
    options.field === undefined
      ? `${options.summary} (${options.code})`
      : `${options.summary} (${options.code}) [field: ${options.field}]`;
  const lines = [first];
  if (options.fix !== undefined) {
    lines.push(`  fix: ${options.fix}`);
  }
  if (options.prevent !== undefined) {
    lines.push(`  prevent: ${options.prevent}`);
  }
  lines.push(`  docs: ${options.docs}`);
  if (options.requestId !== undefined) {
    lines.push(`  ref: ${options.requestId}`);
  }
  return lines.join("\n");
}

/**
 * An error returned by SlashInfra, or raised before a request when the client
 * has no API key.
 *
 * @example
 * try {
 *   await new Slashinfra({ apiKey: "si_key_..." }).whoami();
 * } catch (error) {
 *   if (error instanceof SlashinfraError) console.log(error.status, error.code, error.fix);
 * }
 */
export class SlashinfraError extends Error {
  /** The HTTP status, or 0 for a client-side error. */
  readonly status: number;

  /** The stable code of the error, from the error catalog when known. */
  readonly code: string;

  /** The one-sentence description of what happened. */
  readonly summary: string;

  /** The immediate fix, when one is known. */
  readonly fix: string | undefined;

  /** The permanent fix, when there is one. */
  readonly prevent: string | undefined;

  /** A docs page for the error; always set. */
  readonly docs: string;

  /** The request field the error is about, when the API sent one. */
  readonly field: string | undefined;

  /** The API's reference id for the request, when it sent one. */
  readonly requestId: string | undefined;

  /** The `Retry-After` delay in seconds, when the API sent one. */
  readonly retryAfter: number | undefined;

  /**
   * Create an error.
   *
   * @example
   * throw new SlashinfraError({ status: 404, code: "not_found", summary: "The SVM does not exist." });
   */
  constructor(options: SlashinfraErrorOptions) {
    const client = CLIENT_ERRORS[options.code];
    const fix = options.fix ?? client?.fix;
    const prevent = options.prevent ?? client?.prevent;
    const docs =
      options.docs ??
      client?.docs ??
      `https://slashinfra.com/docs/reference/errors#${options.code}`;
    super(
      renderError({
        summary: options.summary,
        code: options.code,
        fix,
        prevent,
        docs,
        field: options.field,
        requestId: options.requestId,
      }),
    );
    this.name = new.target.name;
    this.status = options.status;
    this.code = options.code;
    this.summary = options.summary;
    this.fix = fix;
    this.prevent = prevent;
    this.docs = docs;
    this.field = options.field;
    this.requestId = options.requestId;
    this.retryAfter = options.retryAfter;
  }
}

/**
 * A 401 answer: the key is missing, invalid, expired, or revoked.
 *
 * @example
 * catch (error) {
 *   if (error instanceof AuthenticationError) console.log("check SI_API_KEY");
 * }
 */
export class AuthenticationError extends SlashinfraError {}

/**
 * A 403 answer: the key or grant does not admit this request.
 *
 * @example
 * catch (error) {
 *   if (error instanceof PermissionDeniedError) console.log("narrow the grant");
 * }
 */
export class PermissionDeniedError extends SlashinfraError {}

/**
 * A 404 answer: the SVM, file, job or other resource does not exist.
 *
 * @example
 * catch (error) {
 *   if (error instanceof NotFoundError) console.log(error.code);
 * }
 */
export class NotFoundError extends SlashinfraError {}

/**
 * A 409 answer: the resource is in a state that refuses the change.
 *
 * @example
 * catch (error) {
 *   if (error instanceof ConflictError) console.log(error.summary);
 * }
 */
export class ConflictError extends SlashinfraError {}

/**
 * A 412 answer: an `If-Match` or `If-None-Match` condition did not hold.
 *
 * @example
 * catch (error) {
 *   if (error instanceof PreconditionFailedError) {
 *     const file = await vm.files.get("/home/user/notes.txt");
 *     if (file.etag !== null) await vm.files.write("/home/user/notes.txt", "new", { ifMatch: file.etag });
 *   }
 * }
 */
export class PreconditionFailedError extends SlashinfraError {}

/**
 * A 429 answer: the request was rate limited.
 *
 * @example
 * catch (error) {
 *   if (error instanceof RateLimitError) console.log("retry later");
 * }
 */
export class RateLimitError extends SlashinfraError {}

/**
 * A network failure that stayed after the configured retries.
 *
 * @example
 * catch (error) {
 *   if (error instanceof ConnectionFailedError) console.log(error.summary);
 * }
 */
export class ConnectionFailedError extends SlashinfraError {}

/**
 * Map an HTTP status and error code to the error class a caller branches on.
 *
 * @example
 * const error = errorForStatus({ status: 404, code: "not_found", summary: "missing" });
 * console.log(error instanceof NotFoundError);
 */
export function errorForStatus(options: SlashinfraErrorOptions): SlashinfraError {
  const override = FIX_OVERRIDES[options.code];
  const fields: SlashinfraErrorOptions =
    override === undefined ? options : { ...options, fix: override };
  switch (options.status) {
    case 401:
      return new AuthenticationError(fields);
    case 403:
      return new PermissionDeniedError(fields);
    case 404:
      return new NotFoundError(fields);
    case 409:
      return new ConflictError(fields);
    case 412:
      return new PreconditionFailedError(fields);
    case 429:
      return new RateLimitError(fields);
    default:
      return new SlashinfraError(fields);
  }
}

/**
 * Read an error answer of the API or of an SVM host.
 *
 * @example
 * const error = await errorFromResponse(response);
 * console.log(error.code);
 */
export async function errorFromResponse(
  response: Response,
  requestUrl?: string,
): Promise<SlashinfraError> {
  if (response.status >= 300 && response.status < 400) {
    await response.body?.cancel();
    return errorForStatus({
      status: response.status,
      code: "unexpected_redirect",
      summary: redirectSummary(response, requestUrl),
    });
  }
  const text = await response.text().catch(() => "");
  const body = tryJson(text);
  const record = isRecord(body) ? body : undefined;
  const headerCode = response.headers.get("x-si-error");
  const bodyCode = textField(record, "code");
  const code = bodyCode ?? headerCode ?? STATUS_CODES[response.status] ?? "http_error";
  const bodyMessage = textField(record, "error");
  let message = bodyMessage ?? text.trim();
  if (!message) {
    message = `HTTP ${response.status}`;
  }
  const suffix = ` (${code})`;
  if (message.endsWith(suffix)) {
    message = message.slice(0, -suffix.length).trim();
  }
  return errorForStatus({
    status: response.status,
    code,
    summary: message.slice(0, BODY_LIMIT),
    fix: textField(record, "fix"),
    prevent: textField(record, "prevent"),
    docs: textField(record, "docs"),
    field: textField(record, "field"),
    requestId: textField(record, "ref"),
    retryAfter: retryAfterSeconds(response),
  });
}

function redirectSummary(response: Response, requestUrl: string | undefined): string {
  const location = response.headers.get("location");
  const target = redirectTarget(location, requestUrl ?? response.url);
  return target === undefined
    ? `The API answered with a redirect (HTTP ${response.status}) to no valid address.`
    : `The API answered with a redirect to ${target}.`;
}

function redirectTarget(location: string | null, requestUrl: string): string | undefined {
  if (location === null || location === "") {
    return undefined;
  }
  try {
    const url = new URL(location, requestUrl);
    return `${url.protocol}//${url.host}`;
  } catch {
    return undefined;
  }
}

function textField(record: Record<string, unknown> | undefined, key: string): string | undefined {
  const value = record?.[key];
  return typeof value === "string" && value.length > 0 ? value : undefined;
}

function retryAfterSeconds(response: Response): number | undefined {
  const header = response.headers.get("retry-after");
  if (header === null) {
    return undefined;
  }
  const seconds = Number(header);
  return Number.isFinite(seconds) && seconds >= 0 ? seconds : undefined;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function tryJson(text: string): unknown {
  if (!text) {
    return undefined;
  }
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

/**
 * The wait for a snapshot ran past its timeout; the snapshot keeps running.
 *
 * @example
 * try {
 *   await si.snapshots.create({ image: "postgres:17", timeout: 1 });
 * } catch (error) {
 *   if (error instanceof TimeoutError) console.log(error.message);
 * }
 */
export class TimeoutError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "TimeoutError";
  }
}

/**
 * A snapshot import or capture failed.
 *
 * @example
 * try {
 *   await si.snapshots.create({ image: "postgres:17" });
 * } catch (error) {
 *   if (error instanceof SnapshotFailedError) {
 *     console.log(error.code, error.detail, error.snapshot.state);
 *   }
 * }
 */
export class SnapshotFailedError extends SlashinfraError {
  /** The last lines of the import log, from the snapshot's `error_detail`. */
  readonly detail: string | null;

  /** The failed snapshot record. */
  readonly snapshot: Snapshot;

  /**
   * Create a failed snapshot error.
   *
   * @example
   * const error = new SnapshotFailedError({ snapshot });
   */
  constructor(options: { snapshot: Snapshot; summary?: string }) {
    const code = options.snapshot.error ?? "snapshot_failed";
    super({
      status: 0,
      code,
      summary: options.summary ?? "The snapshot failed.",
    });
    this.detail = options.snapshot.error_detail;
    this.snapshot = options.snapshot;
  }
}
