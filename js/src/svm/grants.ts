import type { Auth, OAuthToken } from "../auth.js";
import { SlashinfraError } from "../errors.js";
import { wholeSeconds } from "../http.js";

const MAX_GRANT_TTL_S = 900;

function invalidTtlError(): SlashinfraError {
  return new SlashinfraError({
    status: 0,
    code: "invalid_ttl",
    summary: "A grant lives at most 15 minutes.",
  });
}

/**
 * The grants of one SVM.
 *
 * A grant is an access token the authorization server exchanges for this SVM
 * host, narrowed by `authorization_details` to the methods, paths and arguments
 * it admits. It lives for its `ttl`, or for up to one hour without one.
 *
 * @example
 * const grant = await vm.grants.create({ methods: ["GET"], paths: ["/home/user/**"] });
 * console.log(grant.url);
 */
export class Grants {
  readonly #auth: Auth;
  readonly #origin: string;

  /**
   * @internal
   */
  constructor(auth: Auth, origin: string) {
    this.#auth = auth;
    this.#origin = origin;
  }

  /**
   * Mint a grant for a scope. Without `ttl` it lives for up to one hour.
   *
   * `ttl` is in seconds; a value above 900 throws an error with code
   * `invalid_ttl` before any request.
   *
   * @example
   * const grant = await vm.grants.create({
   *   methods: ["GET", "POST"],
   *   paths: ["/home/user/**"],
   *   ttl: 900,
   * });
   */
  async create(options: GrantOptions): Promise<Grant> {
    const ttlS = options.ttl === undefined ? undefined : wholeSeconds(options.ttl);
    if (ttlS !== undefined && ttlS > MAX_GRANT_TTL_S) {
      throw invalidTtlError();
    }
    const detail: Record<string, unknown> = {
      type: "si_svm",
      locations: [this.#origin],
      actions: options.methods,
      paths: options.paths,
    };
    if (options.args !== undefined) {
      detail.args = options.args;
    }
    const token = await this.#auth.exchange(this.#origin, [detail], ttlS, options.signal);
    return grantOf(this.#origin, token);
  }

  /**
   * Mint a grant for attach (`GET /bin/terminal`) only, for an embedded end-user terminal.
   *
   * `ttl` is in seconds and at most 900. The gate pins a grant's `arg` values, not the `name` query of
   * `/bin/terminal`, so this grant admits attach to any terminal of this SVM; it still
   * cannot run `exec` or read files.
   *
   * @example
   * const grant = await vm.grants.terminal({ ttl: 900 });
   * console.log(grant.url);
   */
  async terminal(options?: { ttl?: number; signal?: AbortSignal }): Promise<Grant> {
    return this.create({
      methods: ["GET"],
      paths: ["/bin/terminal"],
      ...(options?.ttl === undefined ? {} : { ttl: options.ttl }),
      ...(options?.signal === undefined ? {} : { signal: options.signal }),
    });
  }

  /**
   * Revoke a grant's token at the authorization server (RFC 7009).
   *
   * Revoking a grant leaves every other grant of the SVM working; its token
   * answers 401 at its next request.
   *
   * @example
   * const grant = await vm.grants.create({ methods: ["GET"], paths: ["/home/user/**"] });
   * await vm.grants.revoke(grant);
   */
  async revoke(grant: Grant, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#auth.revoke(grant.token, options?.signal);
  }
}

function grantOf(origin: string, token: OAuthToken): Grant {
  return {
    url: `${origin}/?si_access=${token.accessToken}`,
    token: token.accessToken,
    expires_at: token.expiresAtMs,
  };
}

/**
 * An SVM API grant: its browser link, its exchanged token and its expiry.
 *
 * @example
 * const grant = await vm.grants.create({ methods: ["GET"], paths: ["/home/user/**"] });
 * console.log(grant.url, grant.expires_at);
 */
export interface Grant {
  /** The link `https://<host>/?si_access=<token>`, which opens in a browser. */
  url: string;
  /** The exchanged access token, which a client sends in `Authorization` or `X-Si-Authorization`. */
  token: string;
  /** The expiry of the grant in milliseconds since the Unix epoch. */
  expires_at: number;
}

/**
 * The model of a grant as the API stores it.
 *
 * `GrantOptions` is the shape that `vm.grants.create` accepts.
 *
 * @example
 * const model: GrantCreate = { methods: ["GET"], paths: ["/home/user/**"] };
 */
export interface GrantCreate {
  /** The exact `arg` values that a request must carry, in order. */
  args?: string[];
  /** The HTTP methods that the grant admits. */
  methods: string[];
  /** The path globs in the SVM. */
  paths: string[];
  /** The life of the grant in seconds; at most 900. */
  ttl_s?: number;
}

/**
 * The options of `vm.grants.create`.
 *
 * `ttl` is in seconds, at most 900.
 *
 * @example
 * await vm.grants.create({ methods: ["GET"], paths: ["/home/user/**"], ttl: 900 });
 */
export interface GrantOptions {
  /** The HTTP methods that the grant admits. */
  methods: GrantCreate["methods"];
  /** The path globs that the grant admits. */
  paths: GrantCreate["paths"];
  /** The exact `arg` values that a request must carry, in order. */
  args?: GrantCreate["args"];
  /** The lifetime in seconds, at most 900; the authorization server's lifetime without one. */
  ttl?: number;
  /** Cancels the create request. */
  signal?: AbortSignal;
}
