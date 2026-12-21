import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";

import { SnapshotFailedError, TimeoutError, errorFromResponse } from "../errors.js";
import type { HttpClient } from "../http.js";
import type { components } from "../generated/api.js";
import type { Snapshot, SnapshotCreated } from "../svm/snapshots.js";
import { projectQuery, withSignal } from "./shared.js";

type UploadCreated = components["schemas"]["UploadCreated"];

/** The input of `snapshots.create`'s `archive`: a local path or binary file object. */
export type ArchiveInput = string | Blob | Uint8Array | ArrayBuffer;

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
   * Create a snapshot from a registry image or an uploaded archive.
   *
   * Exactly one of `image` and `archive` is required. A failed snapshot
   * rejects with `SnapshotFailedError`; the timeout rejects with `TimeoutError`
   * and leaves the snapshot running.
   *
   * @example
   * const snapshot = await si.snapshots.create({ image: "postgres:17" });
   * console.log(snapshot.state, snapshot.reused);
   */
  async create(options: SnapshotCreateFromSourceOptions): Promise<SnapshotCreated> {
    const hasImage = options.image !== undefined;
    const hasArchive = options.archive !== undefined;
    if (hasImage === hasArchive) {
      throw new TypeError("snapshots.create takes exactly one of image or archive.");
    }
    let upload: UploadCreated | undefined;
    if (options.archive !== undefined) {
      const bytes = await readArchive(options.archive);
      upload = await this.#upload(bytes, options.signal);
      await this.#put(upload, bytes, options.signal);
    }
    let source: Record<string, string>;
    if (options.image === undefined) {
      source = { kind: "archive", upload: upload?.id ?? "" };
    } else {
      source = { kind: "registry", ref: options.image };
      if (options.platform !== undefined) {
        source.platform = options.platform;
      }
      if (options.registry !== undefined) {
        source.connection = options.registry;
      }
    }
    const body: Record<string, unknown> = { source };
    if (options.name !== undefined) {
      body.name = options.name;
    }
    const initial = await this.#client.call<SnapshotCreated>("POST", "/snapshots", {
      body,
      query: projectQuery(this.#client, this.#project),
      ...withSignal(options.signal),
    });
    if (options.wait === false) {
      return initial;
    }
    return this.#wait(initial, options);
  }

  async #upload(bytes: Uint8Array, signal: AbortSignal | undefined): Promise<UploadCreated> {
    const sha256 = createHash("sha256").update(bytes).digest("hex");
    const upload = await this.#client.call<UploadCreated>("POST", "/uploads", {
      body: { size_bytes: bytes.byteLength, sha256 },
      query: projectQuery(this.#client, this.#project),
      ...withSignal(signal),
    });
    return upload;
  }

  async #put(
    upload: UploadCreated,
    bytes: Uint8Array,
    signal: AbortSignal | undefined,
  ): Promise<void> {
    const response = await this.#client.transport(upload.url, {
      method: upload.method,
      headers: upload.headers,
      body: toBody(bytes),
      ...(signal === undefined ? {} : { signal }),
    });
    if (!response.ok) {
      throw await errorFromResponse(response, upload.url);
    }
  }

  async #wait(
    initial: SnapshotCreated,
    options: SnapshotCreateFromSourceOptions,
  ): Promise<SnapshotCreated> {
    if (initial.state === "ready") {
      return initial;
    }
    if (initial.state === "failed") {
      throw new SnapshotFailedError({ snapshot: initial });
    }
    const timeout = options.timeout ?? 1800;
    const deadline = Date.now() + timeout * 1000;
    if (timeout <= 0) {
      throw new TimeoutError(`snapshot ${initial.name} is not ready after ${timeout} s.`);
    }
    while (true) {
      const record = await this.#client.call<Snapshot>(
        "GET",
        `/snapshots/${encodeURIComponent(initial.id)}`,
        { query: projectQuery(this.#client, this.#project), ...withSignal(options.signal) },
      );
      if (options.onProgress !== undefined) {
        await options.onProgress(record);
      }
      const result: SnapshotCreated = { ...record, reused: initial.reused };
      if (record.state === "ready") {
        return result;
      }
      if (record.state === "failed") {
        throw new SnapshotFailedError({ snapshot: result });
      }
      const remaining = deadline - Date.now();
      if (remaining <= 0) {
        throw new TimeoutError(`snapshot ${result.name} is not ready after ${timeout} s.`);
      }
      await new Promise<void>((resolve) => {
        setTimeout(resolve, Math.min(1000, remaining));
      });
    }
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

/** The options of `snapshots.create`. */
export interface SnapshotCreateFromSourceOptions {
  /** A registry image reference, such as `postgres:17`; give `image` or `archive`, not both. */
  image?: string;
  /** A local path or binary file object of a docker save or OCI layout tar. */
  archive?: ArchiveInput;
  /** The snapshot name; the server chooses one when omitted. */
  name?: string;
  /** The image platform; only `linux/amd64` is supported. */
  platform?: string;
  /** The registry connection id or host. */
  registry?: string;
  /** Wait until the snapshot is ready; true by default. */
  wait?: boolean;
  /** How long to wait, in seconds; 1800 by default. */
  timeout?: number;
  /** Called with each polled snapshot record. */
  onProgress?: (snapshot: Snapshot) => void | Promise<void>;
  /** Cancels the request or wait. */
  signal?: AbortSignal;
}

async function readArchive(archive: ArchiveInput): Promise<Uint8Array> {
  if (typeof archive === "string") {
    return new Uint8Array(await readFile(archive));
  }
  if (archive instanceof Uint8Array) {
    return archive;
  }
  if (archive instanceof ArrayBuffer) {
    return new Uint8Array(archive);
  }
  return new Uint8Array(await archive.arrayBuffer());
}

function toBody(bytes: Uint8Array): ArrayBuffer {
  const copy = new Uint8Array(bytes.byteLength);
  copy.set(bytes);
  return copy.buffer;
}
