import type { HttpClient } from "../http.js";
import type { components } from "../generated/api.js";
import { projectQuery, withSignal } from "./shared.js";

/**
 * Archive uploads for image snapshots.
 *
 * @example
 * const upload = await si.uploads.create({ size_bytes: 5, sha256: "a".repeat(64) });
 * console.log(upload.method);
 */
export class Uploads {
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
   * Create an upload for a docker save or OCI layout tar.
   *
   * @example
   * const upload = await si.uploads.create({ size_bytes: 5, sha256: "a".repeat(64) });
   */
  create(body: UploadCreate, options?: { signal?: AbortSignal }): Promise<UploadCreated> {
    return this.#client.call<UploadCreated>("POST", "/uploads", {
      body,
      query: projectQuery(this.#client, this.#project),
      ...withSignal(options?.signal),
    });
  }
}

/**
 * The settings of `uploads.create`.
 *
 * @example
 * const body: UploadCreate = { size_bytes: 5, sha256: "a".repeat(64) };
 */
export type UploadCreate = components["schemas"]["UploadCreate"];

/**
 * One archive upload with its presigned PUT.
 *
 * @example
 * const upload = await si.uploads.create({ size_bytes: 5, sha256: "a".repeat(64) });
 * console.log(upload.id, upload.url);
 */
export type UploadCreated = components["schemas"]["UploadCreated"];
