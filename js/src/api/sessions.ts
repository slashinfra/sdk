import type { HttpClient } from "../http.js";
import type { components } from "../generated/api.js";
import { withSignal } from "./shared.js";

/**
 * The console sessions and CLI and agent logins of the signed-in person.
 *
 * @example
 * const sessions = await si.sessions.list();
 * console.log(sessions[0]?.kind);
 */
export class Sessions {
  readonly #client: HttpClient;

  /**
   * @internal
   */
  constructor(client: HttpClient) {
    this.#client = client;
  }

  /**
   * Return the person's unexpired sessions and logins, newest first.
   *
   * @example
   * const sessions = await si.sessions.list();
   * console.log(sessions[0]?.id);
   */
  list(options?: { signal?: AbortSignal }): Promise<Session[]> {
    return this.#client.call<Session[]>("GET", "/sessions", {
      ...withSignal(options?.signal),
    });
  }

  /**
   * Sign out one session or login of the person.
   *
   * @example
   * await si.sessions.delete("grt_6f1c0f0e8a");
   */
  async delete(id: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#client.call<void>("DELETE", `/sessions/${encodeURIComponent(id)}`, {
      ...withSignal(options?.signal),
    });
  }
}

/**
 * One console session, CLI login or agent login of the person.
 *
 * @example
 * const sessions = await si.sessions.list();
 * console.log(sessions[0]?.current);
 */
export type Session = components["schemas"]["Session"];
