import type { HttpClient, Query } from "../http.js";
import type { components } from "../generated/api.js";
import { withSignal } from "./shared.js";

/**
 * The audit log of the organization.
 *
 * @example
 * const page = await si.audit.list({ action: "svm.create" });
 * console.log(page.entries.length);
 */
export class Audit {
  readonly #client: HttpClient;

  /**
   * @internal
   */
  constructor(client: HttpClient) {
    this.#client = client;
  }

  /**
   * Return one page of the audit log, newest first.
   *
   * @example
   * const page = await si.audit.list({ limit: 50 });
   * console.log(page.next_cursor);
   */
  list(options?: {
    limit?: number;
    cursor?: string;
    action?: string;
    resource?: string;
    actor?: string;
    from?: number;
    to?: number;
    signal?: AbortSignal;
  }): Promise<AuditPage> {
    const query: Query = {};
    if (options?.limit !== undefined) {
      query.limit = options.limit;
    }
    if (options?.cursor !== undefined) {
      query.cursor = options.cursor;
    }
    if (options?.action !== undefined) {
      query.action = options.action;
    }
    if (options?.resource !== undefined) {
      query.resource = options.resource;
    }
    if (options?.actor !== undefined) {
      query.actor = options.actor;
    }
    if (options?.from !== undefined) {
      query.from = options.from;
    }
    if (options?.to !== undefined) {
      query.to = options.to;
    }
    return this.#client.call<AuditPage>("GET", "/audit", {
      query,
      ...withSignal(options?.signal),
    });
  }

  /**
   * Return every actor of the organization's audit rows.
   *
   * @example
   * const { actors } = await si.audit.actors();
   * console.log(actors[0]?.name);
   */
  actors(options?: { signal?: AbortSignal }): Promise<AuditActors> {
    return this.#client.call<AuditActors>("GET", "/audit/actors", {
      ...withSignal(options?.signal),
    });
  }
}

/**
 * One actor of the audit log, with its kind and display name.
 *
 * @example
 * const { actors } = await si.audit.actors();
 * console.log(actors[0]?.actor);
 */
export type AuditActor = components["schemas"]["AuditActor"];

/**
 * The actors of the audit log of the organization.
 *
 * @example
 * const { actors } = await si.audit.actors();
 * console.log(actors.length);
 */
export type AuditActors = components["schemas"]["AuditActors"];

/**
 * One entry of the audit log.
 *
 * @example
 * const page = await si.audit.list();
 * console.log(page.entries[0]?.action);
 */
export type AuditEntry = components["schemas"]["AuditEntry"];

/**
 * One page of the audit log and its next cursor.
 *
 * @example
 * const page = await si.audit.list({ limit: 50 });
 * console.log(page.next_cursor);
 */
export type AuditPage = components["schemas"]["AuditPage"];
