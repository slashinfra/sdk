import type { HttpClient, Query } from "../http.js";
import type { components } from "../generated/api.js";
import { projectQuery, withSignal } from "./shared.js";

/**
 * The usage of the organization.
 *
 * @example
 * const usage = await si.usage.get();
 * console.log(usage.plan.id);
 */
export class UsageResource {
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
   * Sum the usage between two times.
   *
   * A `label` filter narrows the result to the usage rows whose SVM held
   * those labels at the end of their hour, deleted SVMs included; retained
   * object storage stays organization-wide.
   *
   * @example
   * const usage = await si.usage.get({ from: "1767225600000", label: { tenant: "acme" } });
   * console.log(usage.svms);
   */
  get(options?: {
    from?: string;
    to?: string;
    project?: string;
    label?: Record<string, string>;
    signal?: AbortSignal;
  }): Promise<Usage> {
    const query: Query = projectQuery(this.#client, this.#project ?? options?.project);
    if (options?.from !== undefined) {
      query.from = options.from;
    }
    if (options?.to !== undefined) {
      query.to = options.to;
    }
    if (options?.label !== undefined) {
      for (const [key, value] of Object.entries(options.label)) {
        query[`label.${key}`] = value;
      }
    }
    return this.#client.call<Usage>("GET", "/usage", {
      query,
      ...withSignal(options?.signal),
    });
  }
}

/**
 * The usage of the organization and of each SVM between two times.
 *
 * @example
 * const usage = await si.usage.get();
 * console.log(usage.plan.id);
 */
export type Usage = components["schemas"]["Usage"];
