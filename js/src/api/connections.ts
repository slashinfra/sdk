import type { HttpClient } from "../http.js";
import type { components } from "../generated/api.js";
import { withSignal } from "./shared.js";

/**
 * The connections of the organization, such as GitHub.
 *
 * @example
 * const pending = await si.connections.create({ provider: "github" });
 * console.log(pending.authorize_url);
 */
export class Connections {
  readonly #client: HttpClient;

  /**
   * @internal
   */
  constructor(client: HttpClient) {
    this.#client = client;
  }

  /**
   * List the connections, newest first.
   *
   * @example
   * for (const connection of await si.connections.list()) console.log(connection.provider);
   */
  list(options?: { signal?: AbortSignal }): Promise<Connection[]> {
    return this.#client.call<Connection[]>("GET", "/connections", {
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
  ): Promise<ConnectionAuthorization | Connection> {
    return this.#client.call<ConnectionAuthorization | Connection>("POST", "/connections", {
      body,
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
  get(id: string, options?: { signal?: AbortSignal }): Promise<ConnectionDetail> {
    return this.#client.call<ConnectionDetail>("GET", `/connections/${encodeURIComponent(id)}`, {
      ...withSignal(options?.signal),
    });
  }

  /**
   * Delete a connection.
   *
   * @example
   * await si.connections.delete("conn_6f1c0f0e8a");
   */
  async delete(id: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#client.call<void>("DELETE", `/connections/${encodeURIComponent(id)}`, {
      ...withSignal(options?.signal),
    });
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
 * The answer of `connections.create`: the id and the authorization URL.
 *
 * @example
 * const pending = await si.connections.create({ provider: "github" });
 * console.log(pending.authorize_url);
 */
export type ConnectionAuthorization = components["schemas"]["ConnectionAuthorization"];

/**
 * The settings of `connections.create`.
 *
 * @example
 * await si.connections.create({ provider: "github" });
 */
export type ConnectionCreate = components["schemas"]["ConnectionCreate"];

/**
 * One connection with the rules that attach it to an SVM.
 *
 * @example
 * const detail = await si.connections.get("conn_6f1c0f0e8a");
 * console.log(detail.secret_injections.length);
 */
export type ConnectionDetail = components["schemas"]["ConnectionDetail"];
