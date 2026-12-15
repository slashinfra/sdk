import type { components } from "../generated/api.js";
import type { ApiCalls } from "./shared.js";

/**
 * The sleep policy of one SVM.
 *
 * @example
 * const sleep = await vm.sleep.set({ mode: "off" });
 * console.log(sleep.mode);
 */
export class SvmSleep {
  readonly #api: ApiCalls;

  /**
   * @internal
   */
  constructor(api: ApiCalls) {
    this.#api = api;
  }

  /**
   * Set the sleep policy of the SVM.
   *
   * @example
   * const sleep = await vm.sleep.set({ mode: "timer", after_s: 1800 });
   * console.log(sleep.mode);
   */
  async set(body: SleepSet, options?: { signal?: AbortSignal }): Promise<Sleep> {
    return this.#api.call<Sleep>("PUT", `/svms/${encodeURIComponent(this.#ref())}/sleep`, {
      body,
      ...options,
    });
  }

  #ref(): string {
    return this.#api.ref();
  }
}

/**
 * The sleep policy of an SVM: `auto`, `timer` with `after_s`, or `off`.
 *
 * @example
 * const sleep = await vm.sleep.set({ mode: "off" });
 * console.log(sleep.mode);
 */
export type Sleep = components["schemas"]["Sleep"];

/**
 * The settings of `svms.sleep.set`.
 *
 * @example
 * await vm.sleep.set({ mode: "timer", after_s: 1800 });
 */
export type SleepSet = components["schemas"]["SleepSet"];
