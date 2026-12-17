import type { HttpClient } from "../http.js";
import type { components } from "../generated/api.js";
import { withSignal } from "./shared.js";

/**
 * The MCP connections of the signed-in person.
 *
 * @example
 * const connections = await si.mcpConnections.list();
 * console.log(connections[0]?.client_name);
 */
export class McpConnections {
  readonly #client: HttpClient;

  /**
   * @internal
   */
  constructor(client: HttpClient) {
    this.#client = client;
  }

  /**
   * Return the MCP connections of the signed-in person, newest first.
   *
   * @example
   * const connections = await si.mcpConnections.list();
   * console.log(connections[0]?.id);
   */
  list(options?: { signal?: AbortSignal }): Promise<McpConnection[]> {
    return this.#client.call<McpConnection[]>("GET", "/mcp-connections", {
      ...withSignal(options?.signal),
    });
  }

  /**
   * Create or update the person's connection to a discovered OAuth client.
   *
   * @example
   * const connection = await si.mcpConnections.save({
   *   client_id: "https://claude.ai/oauth/claude-code-client-metadata",
   *   access: "read",
   *   projects: ["proj_6f1c0f0e8a"],
   * });
   * console.log(connection.id);
   */
  save(options: McpConnectionSaveOptions): Promise<McpConnection> {
    const { signal, ...body } = options;
    return this.#client.call<McpConnection>("PUT", "/mcp-connections", {
      body,
      ...withSignal(signal),
    });
  }

  /**
   * Delete one of the person's MCP connections.
   *
   * @example
   * await si.mcpConnections.delete("mcp_6f1c0f0e8a");
   */
  async delete(id: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#client.call<void>("DELETE", `/mcp-connections/${encodeURIComponent(id)}`, {
      ...withSignal(options?.signal),
    });
  }
}

/**
 * One MCP connection of the person to a discovered OAuth client.
 *
 * @example
 * const connections = await si.mcpConnections.list();
 * console.log(connections[0]?.client_name);
 */
export type McpConnection = components["schemas"]["McpConnection"];

/**
 * The settings of `mcpConnections.save`.
 *
 * @example
 * await si.mcpConnections.save({
 *   client_id: "https://claude.ai/oauth/claude-code-client-metadata",
 *   access: "read",
 *   projects: ["proj_6f1c0f0e8a"],
 * });
 */
export type McpConnectionSave = components["schemas"]["McpConnectionSave"];

/**
 * The options of `mcpConnections.save`.
 *
 * @example
 * await si.mcpConnections.save({
 *   client_id: "https://claude.ai/oauth/claude-code-client-metadata",
 *   access: "read",
 *   projects: ["proj_6f1c0f0e8a"],
 * });
 */
export interface McpConnectionSaveOptions extends McpConnectionSave {
  /** Cancels the request. */
  signal?: AbortSignal;
}
