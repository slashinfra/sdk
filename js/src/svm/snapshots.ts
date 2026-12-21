import { wholeSeconds } from "../http.js";
import type { components } from "../generated/api.js";
import type { ApiCalls } from "./shared.js";

/**
 * The snapshots of one SVM.
 *
 * @example
 * const snapshot = await vm.snapshots.create({ name: "before-upgrade" });
 * console.log(snapshot.state);
 */
export class SvmSnapshots {
  readonly #api: ApiCalls;

  /**
   * @internal
   */
  constructor(api: ApiCalls) {
    this.#api = api;
  }

  /**
   * Capture the disk of the SVM.
   *
   * `ttl` is in seconds.
   *
   * @example
   * const snapshot = await vm.snapshots.create({ name: "before-upgrade", ttl: 604_800 });
   */
  async create(
    options?: SnapshotCreateOptions,
    request?: { signal?: AbortSignal },
  ): Promise<Snapshot> {
    const body: SnapshotCreate = {};
    if (options?.name !== undefined) {
      body.name = options.name;
    }
    if (options?.ttl !== undefined) {
      body.ttl_s = wholeSeconds(options.ttl);
    }
    return this.#api.call<Snapshot>("POST", `/svms/${encodeURIComponent(this.#ref())}/snapshots`, {
      body,
      ...request,
    });
  }

  #ref(): string {
    return this.#api.ref();
  }
}

/**
 * A disk-only snapshot.
 *
 * @example
 * const snapshot = await vm.snapshots.create({ name: "before-upgrade" });
 */
export type Snapshot = components["schemas"]["Snapshot"];

/**
 * The snapshot returned by `snapshots.create`, with whether it reused an existing snapshot.
 *
 * @example
 * const snapshot = await si.snapshots.create({ image: "postgres:17" });
 * console.log(snapshot.reused);
 */
export type SnapshotCreated = components["schemas"]["SnapshotCreated"];

/**
 * The API model of the settings of `vm.snapshots.create`.
 *
 * @example
 * const body: SnapshotCreate = { name: "before-upgrade", ttl_s: 604800 };
 */
export type SnapshotCreate = components["schemas"]["SnapshotCreate"];

/**
 * The options of `vm.snapshots.create`.
 *
 * `ttl` is in seconds and the SDK sends the API's whole seconds.
 *
 * @example
 * await vm.snapshots.create({ name: "before-upgrade", ttl: 604_800 });
 */
export interface SnapshotCreateOptions {
  /** The name of the snapshot; `<SVM name or id>-YYYYMMDD-HHMMSS-<4 hex>` by default. */
  name?: string;
  /** The lifetime in seconds, rounded up to whole seconds; the snapshot lives until deleted without one. */
  ttl?: number;
}
