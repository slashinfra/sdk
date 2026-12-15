import type { HttpClient } from "../http.js";
import type { components } from "../generated/api.js";
import { withSignal } from "./shared.js";

/**
 * The toolset catalog.
 *
 * @example
 * const toolsets = await si.toolsets.list();
 * console.log(toolsets.items[0]?.name);
 */
export class Toolsets {
  readonly #client: HttpClient;

  /**
   * @internal
   */
  constructor(client: HttpClient) {
    this.#client = client;
  }

  /**
   * List the toolsets with what each includes, needs and provides.
   *
   * @example
   * for (const toolset of (await si.toolsets.list()).items) console.log(toolset.name);
   */
  list(options?: { signal?: AbortSignal }): Promise<ToolsetList> {
    return this.#client.call<ToolsetList>("GET", "/toolsets", {
      ...withSignal(options?.signal),
    });
  }
}

/**
 * One toolset of the catalog.
 *
 * @example
 * const toolsets = await si.toolsets.list();
 * console.log(toolsets.items[0]?.name);
 */
export type Toolset = components["schemas"]["Toolset"];

/**
 * The toolset catalog returned by `toolsets.list`.
 *
 * @example
 * const toolsets = await si.toolsets.list();
 * console.log(toolsets.items.length);
 */
export type ToolsetList = components["schemas"]["ToolsetList"];
