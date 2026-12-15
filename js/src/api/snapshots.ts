import type { HttpClient } from "../http.js";
import type { components } from "../generated/api.js";
import type { Snapshot } from "../svm/snapshots.js";
import { projectQuery, withSignal } from "./shared.js";

/**
 * The snapshots of the client's project.
 *
 * @example
 * const snapshot = await vm.snapshots.create({ name: "before-upgrade" });
 * console.log(await si.snapshots.get(snapshot.id));
 */
export class Snapshots {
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
   * List the snapshots.
   *
   * @example
   * for (const snapshot of await si.snapshots.list()) console.log(snapshot.name);
   */
  list(options?: { signal?: AbortSignal }): Promise<Snapshot[]> {
    return this.#client.call<Snapshot[]>("GET", "/snapshots", {
      query: projectQuery(this.#client, this.#project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * Get a snapshot by its id or name.
   *
   * @example
   * const snapshot = await si.snapshots.get("before-upgrade");
   */
  get(ref: string, options?: { signal?: AbortSignal }): Promise<Snapshot> {
    return this.#client.call<Snapshot>("GET", `/snapshots/${encodeURIComponent(ref)}`, {
      query: projectQuery(this.#client, this.#project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * Rename a snapshot.
   *
   * @example
   * await si.snapshots.update("before-upgrade", { name: "before-v2" });
   */
  update(ref: string, body: SnapshotUpdate, options?: { signal?: AbortSignal }): Promise<Snapshot> {
    return this.#client.call<Snapshot>("PATCH", `/snapshots/${encodeURIComponent(ref)}`, {
      body,
      query: projectQuery(this.#client, this.#project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * Delete a snapshot.
   *
   * @example
   * await si.snapshots.delete("before-upgrade");
   */
  async delete(ref: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#client.call<void>("DELETE", `/snapshots/${encodeURIComponent(ref)}`, {
      query: projectQuery(this.#client, this.#project),
      ...withSignal(options?.signal),
    });
  }
}

/**
 * The settings of `snapshots.update`.
 *
 * @example
 * await si.snapshots.update("before-upgrade", { name: "before-v2" });
 */
export type SnapshotUpdate = components["schemas"]["SnapshotUpdate"];
