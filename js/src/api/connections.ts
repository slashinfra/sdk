import { NotFoundError, TimeoutError } from "../errors.js";
import type { HttpClient } from "../http.js";
import type { components } from "../generated/api.js";
import { sleep } from "../transport.js";
import { projectQuery, withSignal } from "./shared.js";

/**
 * The connections of the organization, such as GitHub.
 *
 * @example
 * const pending = await si.connections.create({ provider: "github" });
 * console.log(pending.authorize_url);
 */
export class Connections {
  readonly #client: HttpClient;
  readonly #project: string | undefined;

  /**
   * @internal
   */
  constructor(client: HttpClient, project?: string) {
    this.#client = client;
    this.#project = project;
  }

  /**
   * List the connections of a project, newest first.
   *
   * @example
   * for (const connection of await si.connections.list({ provider: "github" })) {
   *   console.log(connection.name, connection.status);
   * }
   */
  list(options?: {
    project?: string;
    provider?: string;
    signal?: AbortSignal;
  }): Promise<Connection[]> {
    const query = projectQuery(this.#client, this.#project ?? options?.project);
    if (options?.provider !== undefined) {
      query.provider = options.provider;
    }
    return this.#client.call<Connection[]>("GET", "/connections", {
      query,
      ...withSignal(options?.signal),
    });
  }

  /**
   * List the providers that this deployment offers.
   *
   * @example
   * for (const provider of await si.connections.providers()) console.log(provider.id);
   */
  providers(options?: { signal?: AbortSignal }): Promise<ConnectionProvider[]> {
    return this.#client.call<ConnectionProvider[]>("GET", "/connection-providers", {
      ...withSignal(options?.signal),
    });
  }

  /**
   * Start connecting an account of a provider.
   *
   * @example
   * const pending = await si.connections.create({ provider: "github" });
   * console.log(pending.authorize_url);
   */
  create(
    body: ConnectionCreate,
    options?: { signal?: AbortSignal },
  ): Promise<ConnectionCreateAnswer | Connection> {
    const next: Record<string, unknown> = { ...body };
    if (this.#project !== undefined) {
      next.project = this.#project;
    } else if (next.project === undefined && this.#client.project !== undefined) {
      next.project = this.#client.project;
    }
    return this.#client.call<ConnectionCreateAnswer | Connection>("POST", "/connections", {
      body: next,
      ...withSignal(options?.signal),
    });
  }

  /**
   * Get one connection with the rules that attach it to an SVM.
   *
   * @example
   * const detail = await si.connections.get("conn_6f1c0f0e8a");
   * console.log(detail.secret_injections.length);
   */
  get(
    ref: string,
    options?: { project?: string; signal?: AbortSignal },
  ): Promise<ConnectionDetail> {
    return this.#client.call<ConnectionDetail>("GET", `/connections/${encodeURIComponent(ref)}`, {
      query: projectQuery(this.#client, this.#project ?? options?.project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * Rename a connection.
   *
   * @example
   * await si.connections.update("github", { name: "work-github" });
   */
  update(
    ref: string,
    body: ConnectionUpdate,
    options?: { project?: string; signal?: AbortSignal },
  ): Promise<Connection> {
    return this.#client.call<Connection>("PATCH", `/connections/${encodeURIComponent(ref)}`, {
      body,
      query: projectQuery(this.#client, this.#project ?? options?.project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * Attach one connection to up to 100 SVMs, named or selected by labels.
   *
   * Each SVM is changed on its own: check failed.
   *
   * @example
   * const page = await si.connections.attach("sentry", { labels: { role: "agent" } });
   * console.log(page.attached.length, page.failed.length);
   */
  attach(
    ref: string,
    body: ConnectionAttachmentBody,
    options?: { project?: string; signal?: AbortSignal },
  ): Promise<ConnectionAttachAnswer> {
    return this.#client.call<ConnectionAttachAnswer>(
      "POST",
      `/connections/${encodeURIComponent(ref)}/attach`,
      {
        body,
        query: projectQuery(this.#client, this.#project ?? options?.project),
        ...withSignal(options?.signal),
      },
    );
  }

  /**
   * Detach one connection from up to 100 SVMs, named or selected by labels.
   *
   * Each SVM is changed on its own: check failed.
   *
   * @example
   * const page = await si.connections.detach("sentry", { svms: ["api"] });
   * console.log(page.detached.length, page.failed.length);
   */
  detach(
    ref: string,
    body: ConnectionAttachmentBody,
    options?: { project?: string; signal?: AbortSignal },
  ): Promise<ConnectionDetachAnswer> {
    return this.#client.call<ConnectionDetachAnswer>(
      "POST",
      `/connections/${encodeURIComponent(ref)}/detach`,
      {
        body,
        query: projectQuery(this.#client, this.#project ?? options?.project),
        ...withSignal(options?.signal),
      },
    );
  }

  /**
   * Finish a redirect flow the callback held for the signed-in person.
   *
   * @example
   * await si.connections.finish("conn_6f1c0f0e8a", { code: "..." });
   */
  finish(
    id: string,
    body: ConnectionFinishBody,
    options?: { signal?: AbortSignal },
  ): Promise<ConnectionFinishAnswer> {
    return this.#client.call<ConnectionFinishAnswer>(
      "POST",
      `/connections/${encodeURIComponent(id)}/finish`,
      {
        body,
        ...withSignal(options?.signal),
      },
    );
  }

  /**
   * Delete a connection.
   *
   * @example
   * await si.connections.delete("conn_6f1c0f0e8a");
   */
  async delete(ref: string, options?: { project?: string; signal?: AbortSignal }): Promise<void> {
    await this.#client.call<void>("DELETE", `/connections/${encodeURIComponent(ref)}`, {
      query: projectQuery(this.#client, this.#project ?? options?.project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * Start the provider flow again for the same connection id.
   *
   * @example
   * const pending = await si.connections.reconnect("github");
   * console.log(pending.authorize_url);
   */
  reconnect(
    ref: string,
    options?: { project?: string; signal?: AbortSignal },
  ): Promise<ConnectionReconnected> {
    return this.#client.call<ConnectionReconnected>(
      "POST",
      `/connections/${encodeURIComponent(ref)}/reconnect`,
      {
        query: projectQuery(this.#client, this.#project ?? options?.project),
        ...withSignal(options?.signal),
      },
    );
  }

  /**
   * List every repository that a GitHub connection reaches, the last pushed first.
   *
   * @example
   * const { repositories } = await si.connections.repositories("github");
   * console.log(repositories.join(", "));
   */
  repositories(
    ref: string,
    options?: { project?: string; signal?: AbortSignal },
  ): Promise<ConnectionRepositoryList> {
    return this.#client.call<ConnectionRepositoryList>(
      "GET",
      `/connections/${encodeURIComponent(ref)}/repositories`,
      {
        query: projectQuery(this.#client, this.#project ?? options?.project),
        ...withSignal(options?.signal),
      },
    );
  }

  /**
   * List one page of the SVMs and profiles that use a connection.
   *
   * @example
   * const page = await si.connections.uses("github");
   * console.log(page.uses.length);
   */
  uses(
    ref: string,
    options?: { project?: string; cursor?: string; signal?: AbortSignal },
  ): Promise<ConnectionUses> {
    const query = projectQuery(this.#client, this.#project ?? options?.project);
    if (options?.cursor !== undefined) {
      query.cursor = options.cursor;
    }
    return this.#client.call<ConnectionUses>(
      "GET",
      `/connections/${encodeURIComponent(ref)}/uses`,
      {
        query,
        ...withSignal(options?.signal),
      },
    );
  }

  /**
   * Wait until the redirect flow of a connection finishes.
   *
   * @example
   * const connection = await si.connections.wait("conn_6f1c0f0e8a", 120);
   * console.log(connection.account);
   */
  async wait(id: string, timeout: number): Promise<ConnectionDetail> {
    if (!(timeout > 0)) {
      throw new TimeoutError(`connection ${id} did not finish within ${timeout} s.`);
    }
    const deadline = Date.now() + timeout * 1_000;
    while (true) {
      try {
        return await this.get(id);
      } catch (error) {
        if (!(error instanceof NotFoundError)) {
          throw error;
        }
        const remaining = deadline - Date.now();
        if (remaining <= 0) {
          throw new TimeoutError(`connection ${id} did not finish within ${timeout} s.`);
        }
        await sleep(Math.min(1_000, remaining));
      }
    }
  }
}

/**
 * One connection of the organization, without any token.
 *
 * @example
 * const connections = await si.connections.list();
 * console.log(connections[0]?.provider);
 */
export type Connection = components["schemas"]["Connection"];

/**
 * The answer of `connections.attach`: the SVMs that changed and the failures.
 *
 * @example
 * const page = await si.connections.attach("sentry", { svms: ["api"] });
 * console.log(page.attached.length);
 */
export type ConnectionAttachAnswer = components["schemas"]["ConnectionAttachAnswer"];

/**
 * The answer of `connections.detach`: the SVMs that changed and the failures.
 *
 * @example
 * const page = await si.connections.detach("sentry", { svms: ["api"] });
 * console.log(page.detached.length);
 */
export type ConnectionDetachAnswer = components["schemas"]["ConnectionDetachAnswer"];

/**
 * The SVMs to change: by name or id, or by labels and a cursor.
 *
 * @example
 * await si.connections.attach("sentry", { labels: { role: "agent" }, cursor: page.next_cursor });
 */
export type ConnectionAttachmentBody = components["schemas"]["ConnectionAttachmentBody"];

/**
 * One SVM that an attach or detach could not change, and why.
 *
 * @example
 * console.log(page.failed[0]?.code);
 */
export type ConnectionAttachmentFailure = components["schemas"]["ConnectionAttachmentFailure"];

/**
 * One SVM that an attach or detach changed.
 *
 * @example
 * console.log(page.attached[0]?.name);
 */
export type ConnectionAttachmentTarget = components["schemas"]["ConnectionAttachmentTarget"];

/**
 * How an `api_key` connection sends its key: bearer, basic with a username, or one header.
 *
 * @example
 * await si.connections.create({ provider: "api_key", name: "billing", hosts: ["api.example.com"], key, send_as: { header: "x-api-key" } });
 */
export type ConnectionApiKeySendAs = components["schemas"]["ConnectionApiKeySendAs"];

/**
 * The answer of `connections.create`: the id and the authorization URL.
 *
 * @example
 * const pending = await si.connections.create({ provider: "github" });
 * console.log(pending.authorize_url);
 */
export type ConnectionAuthorization = components["schemas"]["ConnectionAuthorization"];

/**
 * The answer of a create for a Tailscale setup.
 *
 * @example
 * const pending = await si.connections.create({ provider: "tailscale" });
 * console.log(pending.setup.url);
 */
export type ConnectionTailscaleAuthorization =
  components["schemas"]["ConnectionTailscaleAuthorization"];

/**
 * The answer of `connections.create` for a redirect flow or a Tailscale setup.
 *
 * @example
 * const pending = await si.connections.create({ provider: "github" });
 * console.log(pending.authorize_url);
 */
export type ConnectionCreateAnswer = components["schemas"]["ConnectionCreateAnswer"];

/**
 * The settings of `connections.create`.
 *
 * @example
 * await si.connections.create({ provider: "github" });
 */
export type ConnectionCreate = components["schemas"]["ConnectionCreate"];

/**
 * The settings of `connections.update`.
 *
 * @example
 * await si.connections.update("github", { name: "work-github" });
 */
export type ConnectionUpdate = components["schemas"]["ConnectionUpdate"];

/**
 * The answer of `connections.reconnect`: an authorization answer or the connection.
 *
 * @example
 * const pending = await si.connections.reconnect("github");
 * console.log(pending);
 */
export type ConnectionReconnected = components["schemas"]["ConnectionReconnected"];

/**
 * The options of `connections.finish`.
 *
 * @example
 * await si.connections.finish("conn_6f1c0f0e8a", { code: "...", name: "work" });
 */
export type ConnectionFinish = components["schemas"]["ConnectionFinish"];

/**
 * The body of `connections.finish`: a redirect code or a Tailscale setup check.
 *
 * @example
 * await si.connections.finish("conn_6f1c0f0e8a", { code: "..." });
 */
export type ConnectionFinishBody = components["schemas"]["ConnectionFinishBody"];

/**
 * The answer of `connections.finish`: the new connection or its preview.
 *
 * @example
 * const finished = await si.connections.finish("conn_6f1c0f0e8a", { code: "..." });
 * console.log(finished);
 */
export type ConnectionFinishAnswer = components["schemas"]["ConnectionFinishAnswer"];

/**
 * One held redirect result before the person finishes it.
 *
 * @example
 * const preview = await si.connections.finish("conn_6f1c0f0e8a", { code: "...", preview: true });
 * console.log(preview);
 */
export type ConnectionFinishPreview = components["schemas"]["ConnectionFinishPreview"];

/**
 * One page of the SVMs and profiles that use a connection.
 *
 * @example
 * const page = await si.connections.uses("github");
 * console.log(page.next_cursor);
 */
export type ConnectionUses = components["schemas"]["ConnectionUses"];

/**
 * The repositories of a GitHub connection, and the page at GitHub that changes them.
 *
 * @example
 * const { manage_url } = await si.connections.repositories("github");
 * console.log(manage_url);
 */
export type ConnectionRepositoryList = components["schemas"]["ConnectionRepositoryList"];

/**
 * One connection with the rules that attach it to an SVM.
 *
 * @example
 * const detail = await si.connections.get("conn_6f1c0f0e8a");
 * console.log(detail.secret_injections.length);
 */
export type ConnectionDetail = components["schemas"]["ConnectionDetail"];

/**
 * One provider that the deployment offers.
 *
 * @example
 * const providers = await si.connections.providers();
 * console.log(providers[0]?.id);
 */
export type ConnectionProvider = components["schemas"]["ConnectionProvider"];

/**
 * One connection attached to an SVM or a profile: a connection id or name, or
 * `{ connection }`.
 *
 * @example
 * await si.svms.create({ name: "api", connections: ["github", { connection: "linear" }] });
 */
export type ConnectionAttachment = components["schemas"]["ConnectionAttachment"];
