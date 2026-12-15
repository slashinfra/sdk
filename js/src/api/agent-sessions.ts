import type { HttpClient, Query } from "../http.js";
import type { components } from "../generated/api.js";
import { projectQuery, withSignal } from "./shared.js";

/**
 * The agent sessions of the organization.
 *
 * @example
 * const sessions = await si.agentSessions.list();
 * console.log(sessions.sessions[0]?.agent);
 */
export class AgentSessions {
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
   * List the agent sessions, newest change first.
   *
   * @example
   * const sessions = await si.agentSessions.list({ project: "staging" });
   * console.log(sessions.sessions.length);
   */
  list(options?: {
    project?: string;
    seen?: string;
    signal?: AbortSignal;
  }): Promise<AgentSessionList> {
    const query: Query = projectQuery(this.#client, this.#project ?? options?.project);
    if (options?.seen !== undefined) {
      query.seen = options.seen;
    }
    return this.#client.call<AgentSessionList>("GET", "/agent-sessions", {
      query,
      ...withSignal(options?.signal),
    });
  }

  /**
   * Delete one agent session record.
   *
   * @example
   * await si.agentSessions.delete("01JCK3AAAAAAAAAAAAAAAAAAAA");
   */
  async delete(id: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#client.call<void>("DELETE", `/agent-sessions/${encodeURIComponent(id)}`, {
      ...withSignal(options?.signal),
    });
  }
}

/**
 * One agent session record of an SVM.
 *
 * @example
 * const sessions = await si.agentSessions.list();
 * console.log(sessions.sessions[0]?.agent);
 */
export type AgentSession = components["schemas"]["AgentSession"];

/**
 * The agent sessions returned by `agentSessions.list`.
 *
 * @example
 * const sessions = await si.agentSessions.list();
 * console.log(sessions.sessions.length);
 */
export type AgentSessionList = components["schemas"]["AgentSessionList"];
