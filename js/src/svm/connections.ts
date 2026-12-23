import type { components } from "../generated/api.js";
import type { ApiCalls } from "./shared.js";

/**
 * The connections attached to one SVM.
 *
 * @example
 * const detail = await vm.connections.attach("github");
 * console.log(detail.connections);
 */
export class SvmConnections {
  readonly #api: ApiCalls;

  /**
   * @internal
   */
  constructor(api: ApiCalls) {
    this.#api = api;
  }

  /**
   * Attach one connection to the SVM, by id or name.
   *
   * @example
   * await vm.connections.attach("github");
   */
  attach(name: string, options?: { signal?: AbortSignal }): Promise<SvmDetail> {
    return this.#api.call<SvmDetail>(
      "PUT",
      `/svms/${encodeURIComponent(this.#api.ref())}/connections/${encodeURIComponent(name)}`,
      options,
    );
  }

  /**
   * Detach one connection from the SVM, by id or name.
   *
   * @example
   * await vm.connections.detach("github");
   */
  detach(name: string, options?: { signal?: AbortSignal }): Promise<SvmDetail> {
    return this.#api.call<SvmDetail>(
      "DELETE",
      `/svms/${encodeURIComponent(this.#api.ref())}/connections/${encodeURIComponent(name)}`,
      options,
    );
  }

  /**
   * Older name of {@link attach}: attach one connection to the SVM by id or name.
   *
   * @example
   * await vm.connections.add("github");
   */
  add(name: string, options?: { signal?: AbortSignal }): Promise<SvmDetail> {
    return this.attach(name, options);
  }

  /**
   * Older name of {@link detach}: detach one connection from the SVM by id or name.
   *
   * @example
   * await vm.connections.remove("github");
   */
  remove(name: string, options?: { signal?: AbortSignal }): Promise<SvmDetail> {
    return this.detach(name, options);
  }
}

/**
 * One SVM with its inbox, ports, connections and the permissions of its own identity.
 *
 * @example
 * const detail = await vm.connections.add("github");
 * console.log(detail.connections);
 */
export type SvmDetail = components["schemas"]["SvmDetail"];
