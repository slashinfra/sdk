import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import {
  AuthenticationError,
  ConnectionFailedError,
  SlashinfraError,
  errorForStatus,
} from "./errors.js";
import { SVM_IDENTITY_PATH } from "./generated/guest.js";

const TOKEN_EXCHANGE_GRANT_TYPE = "urn:ietf:params:oauth:grant-type:token-exchange";
const JWT_BEARER_GRANT_TYPE = "urn:ietf:params:oauth:grant-type:jwt-bearer";
const ACCESS_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:access_token";
const EXPIRY_MARGIN_MS = 60_000;

export interface OAuthToken {
  accessToken: string;
  expiresAtMs: number;
}

interface Discovery {
  issuer: string;
  tokenEndpoint: string;
  revocationEndpoint: string | undefined;
}

type Credential =
  | { kind: "key"; clientId: string; secret: string }
  | { kind: "workload"; identityPath: string }
  | { kind: "none" };

interface AuthOptions {
  apiKey: string | undefined;
  baseUrl: string;
  fetch: typeof fetch;
}

function missingApiKeyError(): SlashinfraError {
  return new SlashinfraError({
    status: 0,
    code: "api_key_missing",
    summary: "No API key was found.",
  });
}

function oldApiKeyError(): AuthenticationError {
  return new AuthenticationError({
    status: 0,
    code: "old_api_key",
    summary: "SI_API_KEY holds an old key; create a new key in the console.",
  });
}

function grantNeedsApiKeyError(): AuthenticationError {
  return new AuthenticationError({
    status: 0,
    code: "grant_needs_api_key",
    summary:
      "A grant needs an API key: an SVM's own identity cannot narrow a token. Set SI_API_KEY.",
  });
}

function invalidResponseError(summary: string): SlashinfraError {
  return new SlashinfraError({ status: 0, code: "invalid_response", summary });
}

function basicAuthorization(clientId: string, secret: string): string {
  return `Basic ${btoa(`${clientId}:${secret}`)}`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function textField(record: Record<string, unknown> | undefined, key: string): string | undefined {
  const value = record?.[key];
  return typeof value === "string" && value.length > 0 ? value : undefined;
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "The request failed.";
}

function decodeJwtExpiry(token: string): number | undefined {
  const parts = token.split(".");
  const payload = parts[1];
  if (payload === undefined) {
    return undefined;
  }
  try {
    const normalized = payload.replaceAll("-", "+").replaceAll("_", "/");
    const padded = normalized.padEnd(Math.ceil(normalized.length / 4) * 4, "=");
    const decoded: unknown = JSON.parse(atob(padded));
    if (!isRecord(decoded) || typeof decoded.exp !== "number") {
      return undefined;
    }
    return decoded.exp * 1000;
  } catch {
    return undefined;
  }
}

function expiresAtOf(body: Record<string, unknown>, now: number): number {
  if (
    typeof body.expires_in === "number" &&
    Number.isFinite(body.expires_in) &&
    body.expires_in > 0
  ) {
    return now + Math.round(body.expires_in * 1000);
  }
  const accessToken = textField(body, "access_token");
  const decoded = accessToken === undefined ? undefined : decodeJwtExpiry(accessToken);
  if (decoded !== undefined) {
    return decoded;
  }
  throw invalidResponseError("The authorization server returned no token expiry.");
}

function parseKey(key: string): Credential {
  if (!key.includes(".")) {
    throw oldApiKeyError();
  }
  const raw = key.startsWith("si_") ? key.slice(3) : key;
  const dot = raw.indexOf(".");
  const clientId = dot < 0 ? "" : raw.slice(0, dot);
  const secret = dot < 0 ? "" : raw.slice(dot + 1);
  if (clientId === "" || secret === "") {
    throw oldApiKeyError();
  }
  return { kind: "key", clientId, secret };
}

function identityProgramPath(): string {
  const override =
    typeof process === "undefined" ? undefined : process.env.SI_TEST_SVM_IDENTITY_PATH;
  return override !== undefined && override !== "" ? override : SVM_IDENTITY_PATH;
}

function resolveCredential(apiKey: string | undefined): Credential {
  if (apiKey !== undefined && apiKey !== "") {
    return parseKey(apiKey);
  }
  const path = identityProgramPath();
  if (existsSync(path)) {
    return { kind: "workload", identityPath: path };
  }
  return { kind: "none" };
}

function runIdentityProgram(path: string, audience: string): string {
  let output: string;
  try {
    output = execFileSync(path, ["--audience", audience], { encoding: "utf8" }).trim();
  } catch (error) {
    throw new SlashinfraError({
      status: 0,
      code: "identity_unavailable",
      summary: `The SVM identity program ${path} failed: ${messageOf(error)}.`,
    });
  }
  if (output === "") {
    throw new SlashinfraError({
      status: 0,
      code: "identity_unavailable",
      summary: `The SVM identity program ${path} printed no token.`,
    });
  }
  return output;
}

/** The machines resource of an SVM host: its origin without the first host label; undefined for a preview port host. */
export function machinesResource(origin: string): string | undefined {
  const url = new URL(origin);
  const [label, ...rest] = url.hostname.split(".");
  if (label === undefined || rest.length === 0) {
    return undefined;
  }
  if (/^\d{1,5}-/u.test(label)) {
    return undefined;
  }
  return `https://${rest.join(".")}`;
}

export class Auth {
  readonly #apiKey: string | undefined;
  readonly #apiOrigin: string;
  readonly #transport: typeof fetch;
  readonly #tokens = new Map<string, OAuthToken>();
  readonly #renewals = new Map<string, Promise<OAuthToken>>();
  #discovery: Promise<Discovery> | undefined;
  #credential: Credential | undefined;

  constructor(options: AuthOptions) {
    this.#apiKey = options.apiKey;
    this.#apiOrigin = new URL(options.baseUrl).origin;
    this.#transport = options.fetch;
  }

  async authorization(): Promise<string> {
    return `Bearer ${await this.apiToken()}`;
  }

  apiToken(): Promise<string> {
    return this.#tokenForResource(this.#apiOrigin, "control");
  }

  hostToken(origin: string): Promise<string> {
    const machines = machinesResource(origin);
    if (machines !== undefined) {
      return this.#tokenForResource(machines, "machines");
    }
    return this.#tokenForResource(origin, "host");
  }

  invalidateApi(): void {
    this.#tokens.delete(this.#apiOrigin);
  }

  invalidateHost(origin: string): void {
    const machines = machinesResource(origin);
    this.#tokens.delete(machines ?? origin);
  }

  async exchange(
    resource: string,
    authorizationDetails: readonly unknown[] | undefined,
    signal?: AbortSignal,
  ): Promise<OAuthToken> {
    const credential = this.#resolveCredential();
    if (credential.kind === "none") {
      throw missingApiKeyError();
    }
    if (credential.kind === "workload" && authorizationDetails !== undefined) {
      // The JWT bearer grant cannot narrow a token: a grant asked for here must never come back as full control.
      throw grantNeedsApiKeyError();
    }
    const discovery = await this.#discover(signal);
    if (credential.kind === "workload") {
      return this.#workloadGrant(credential, resource, discovery, signal);
    }
    const apiToken = await this.#tokenForResource(this.#apiOrigin, "control");
    return this.#exchangeToken(
      credential,
      apiToken,
      resource,
      authorizationDetails,
      discovery,
      signal,
    );
  }

  async revoke(token: string, signal?: AbortSignal): Promise<void> {
    const credential = this.#resolveCredential();
    if (credential.kind === "none") {
      throw missingApiKeyError();
    }
    const discovery = await this.#discover(signal);
    if (discovery.revocationEndpoint === undefined) {
      throw invalidResponseError("The authorization server publishes no revocation endpoint.");
    }
    const form: [string, string][] = [
      ["token", token],
      ["token_type_hint", "access_token"],
    ];
    let authorization: string | undefined;
    if (credential.kind === "key") {
      authorization = basicAuthorization(credential.clientId, credential.secret);
    } else {
      form.push(["client_id", "svm"]);
    }
    const response = await this.#request(
      discovery.revocationEndpoint,
      new URLSearchParams(form).toString(),
      authorization,
      signal,
    );
    if (!response.ok) {
      throw await this.#oauthError(response);
    }
    await response.body?.cancel();
  }

  #resolveCredential(): Credential {
    if (this.#credential === undefined) {
      this.#credential = resolveCredential(this.#apiKey);
      if (this.#credential.kind === "none") {
        throw missingApiKeyError();
      }
    }
    return this.#credential;
  }

  #tokenForResource(resource: string, kind: "control" | "machines" | "host"): Promise<string> {
    const cached = this.#tokens.get(resource);
    if (cached !== undefined && cached.expiresAtMs - Date.now() > EXPIRY_MARGIN_MS) {
      return Promise.resolve(cached.accessToken);
    }
    const existing = this.#renewals.get(resource);
    if (existing !== undefined) {
      return existing.then((token) => token.accessToken);
    }
    const renewal = this.#obtainForResource(resource, kind)
      .then((token) => {
        this.#tokens.set(resource, token);
        return token;
      })
      .finally(() => {
        this.#renewals.delete(resource);
      });
    this.#renewals.set(resource, renewal);
    return renewal.then((token) => token.accessToken);
  }

  async #obtainForResource(
    resource: string,
    kind: "control" | "machines" | "host",
    signal?: AbortSignal,
  ): Promise<OAuthToken> {
    const credential = this.#resolveCredential();
    if (credential.kind === "none") {
      throw missingApiKeyError();
    }
    const discovery = await this.#discover(signal);
    if (credential.kind === "workload") {
      return this.#workloadGrant(credential, resource, discovery, signal);
    }
    if (kind === "control") {
      return this.#clientCredentials(credential, discovery, this.#apiOrigin, signal);
    }
    if (kind === "machines") {
      return this.#clientCredentials(credential, discovery, resource, signal);
    }
    const apiToken = await this.#tokenForResource(this.#apiOrigin, "control");
    return this.#exchangeToken(credential, apiToken, resource, undefined, discovery, signal);
  }

  async #clientCredentials(
    credential: Extract<Credential, { kind: "key" }>,
    discovery: Discovery,
    resource: string,
    signal: AbortSignal | undefined,
  ): Promise<OAuthToken> {
    const form: [string, string][] = [
      ["grant_type", "client_credentials"],
      ["resource", resource],
    ];
    return this.#tokenRequest(
      discovery.tokenEndpoint,
      form,
      basicAuthorization(credential.clientId, credential.secret),
      signal,
    );
  }

  async #exchangeToken(
    credential: Extract<Credential, { kind: "key" }>,
    subjectToken: string,
    resource: string,
    authorizationDetails: readonly unknown[] | undefined,
    discovery: Discovery,
    signal: AbortSignal | undefined,
  ): Promise<OAuthToken> {
    const form: [string, string][] = [
      ["grant_type", TOKEN_EXCHANGE_GRANT_TYPE],
      ["subject_token", subjectToken],
      ["subject_token_type", ACCESS_TOKEN_TYPE],
      ["resource", resource],
    ];
    if (authorizationDetails !== undefined) {
      form.push(["authorization_details", JSON.stringify(authorizationDetails)]);
    }
    return this.#tokenRequest(
      discovery.tokenEndpoint,
      form,
      basicAuthorization(credential.clientId, credential.secret),
      signal,
    );
  }

  async #workloadGrant(
    credential: Extract<Credential, { kind: "workload" }>,
    resource: string,
    discovery: Discovery,
    signal: AbortSignal | undefined,
  ): Promise<OAuthToken> {
    const audience = `${discovery.issuer.replace(/\/+$/u, "")}/oauth2/token`;
    const assertion = runIdentityProgram(credential.identityPath, audience);
    const form: [string, string][] = [
      ["grant_type", JWT_BEARER_GRANT_TYPE],
      ["client_id", "svm"],
      ["assertion", assertion],
      ["resource", resource],
    ];
    return this.#tokenRequest(discovery.tokenEndpoint, form, undefined, signal);
  }

  async #tokenRequest(
    endpoint: string,
    form: [string, string][],
    authorization: string | undefined,
    signal: AbortSignal | undefined,
  ): Promise<OAuthToken> {
    const response = await this.#request(
      endpoint,
      new URLSearchParams(form).toString(),
      authorization,
      signal,
    );
    if (!response.ok) {
      throw await this.#oauthError(response);
    }
    const body: unknown = await response.json().catch(() => null);
    if (!isRecord(body)) {
      throw invalidResponseError("The authorization server returned a token that is not JSON.");
    }
    const accessToken = textField(body, "access_token");
    if (accessToken === undefined) {
      throw invalidResponseError("The authorization server returned no access token.");
    }
    return { accessToken, expiresAtMs: expiresAtOf(body, Date.now()) };
  }

  async #request(
    url: string,
    body: string,
    authorization: string | undefined,
    signal: AbortSignal | undefined,
  ): Promise<Response> {
    const headers: Record<string, string> = {
      accept: "application/json",
      "content-type": "application/x-www-form-urlencoded",
    };
    if (authorization !== undefined) {
      headers.authorization = authorization;
    }
    const init: RequestInit = { method: "POST", headers, body, redirect: "manual" };
    if (signal !== undefined) {
      init.signal = signal;
    }
    try {
      return await this.#transport(url, init);
    } catch (error) {
      throw new ConnectionFailedError({
        status: 0,
        code: "network_error",
        summary: `The API could not be reached: ${messageOf(error)}.`,
      });
    }
  }

  async #getJson(url: string, signal: AbortSignal | undefined): Promise<Record<string, unknown>> {
    const init: RequestInit = {
      method: "GET",
      headers: { accept: "application/json" },
      redirect: "manual",
    };
    if (signal !== undefined) {
      init.signal = signal;
    }
    let response: Response;
    try {
      response = await this.#transport(url, init);
    } catch (error) {
      throw new ConnectionFailedError({
        status: 0,
        code: "network_error",
        summary: `The API could not be reached: ${messageOf(error)}.`,
      });
    }
    if (!response.ok) {
      throw await this.#oauthError(response);
    }
    const body: unknown = await response.json().catch(() => null);
    if (!isRecord(body)) {
      throw invalidResponseError("The discovery document is not JSON.");
    }
    return body;
  }

  #discover(signal?: AbortSignal): Promise<Discovery> {
    const existing = this.#discovery;
    if (existing !== undefined) {
      return existing;
    }
    const discovery = this.#loadDiscovery(signal).catch((error: unknown) => {
      this.#discovery = undefined;
      throw error;
    });
    this.#discovery = discovery;
    return discovery;
  }

  async #loadDiscovery(signal: AbortSignal | undefined): Promise<Discovery> {
    const resourceDocument = await this.#getJson(
      `${this.#apiOrigin}/.well-known/oauth-protected-resource`,
      signal,
    );
    const servers = resourceDocument.authorization_servers;
    const issuer =
      Array.isArray(servers) && typeof servers[0] === "string" && servers[0] !== ""
        ? servers[0].replace(/\/+$/u, "")
        : undefined;
    if (issuer === undefined) {
      throw invalidResponseError("The protected-resource metadata names no authorization server.");
    }
    const metadata = await this.#getJson(
      `${issuer}/.well-known/oauth-authorization-server`,
      signal,
    );
    const tokenEndpoint = textField(metadata, "token_endpoint");
    if (tokenEndpoint === undefined) {
      throw invalidResponseError("The authorization server metadata names no token endpoint.");
    }
    const metadataIssuer = textField(metadata, "issuer");
    return {
      issuer: (metadataIssuer ?? issuer).replace(/\/+$/u, ""),
      tokenEndpoint,
      revocationEndpoint: textField(metadata, "revocation_endpoint"),
    };
  }

  async #oauthError(response: Response): Promise<SlashinfraError> {
    const text = await response.text().catch(() => "");
    let body: Record<string, unknown> | undefined;
    try {
      const parsed: unknown = JSON.parse(text);
      if (isRecord(parsed)) {
        body = parsed;
      }
    } catch {
      body = undefined;
    }
    const code = textField(body, "error") ?? "http_error";
    const summary =
      textField(body, "error_description") ?? textField(body, "error") ?? `HTTP ${response.status}`;
    return errorForStatus({ status: response.status, code, summary });
  }
}
