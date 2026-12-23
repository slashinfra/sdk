import type { HttpClient } from "../http.js";
import type { components } from "../generated/api.js";
import { projectQuery, withSignal } from "./shared.js";

/**
 * The profiles of the client's project.
 *
 * @example
 * const profile = await si.profiles.create({ name: "dev", memory_mib: 4096 });
 */
export class Profiles {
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
   * List the profiles.
   *
   * @example
   * for (const profile of await si.profiles.list()) console.log(profile.name);
   */
  list(options?: { signal?: AbortSignal }): Promise<Profile[]> {
    return this.#client.call<Profile[]>("GET", "/profiles", {
      query: projectQuery(this.#client, this.#project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * Get a profile by its id or name.
   *
   * @example
   * const profile = await si.profiles.get("dev");
   */
  get(ref: string, options?: { signal?: AbortSignal }): Promise<Profile> {
    return this.#client.call<Profile>("GET", `/profiles/${encodeURIComponent(ref)}`, {
      query: projectQuery(this.#client, this.#project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * Create a profile.
   *
   * @example
   * const profile = await si.profiles.create({ name: "dev", memory_mib: 4096 });
   */
  create(body: ProfileCreate, options?: { signal?: AbortSignal }): Promise<Profile> {
    if ("github" in body) {
      throw new TypeError("profiles.create takes connections, not github.");
    }
    const next: ProfileCreate = { ...body };
    if (this.#project !== undefined) {
      next.project = this.#project;
    } else if (next.project === undefined && this.#client.project !== undefined) {
      next.project = this.#client.project;
    }
    return this.#client.call<Profile>("POST", "/profiles", {
      body: next,
      ...withSignal(options?.signal),
    });
  }

  /**
   * Change a profile.
   *
   * @example
   * await si.profiles.update("dev", { concurrency: 32 });
   */
  update(ref: string, body: ProfileUpdate, options?: { signal?: AbortSignal }): Promise<Profile> {
    if ("github" in body) {
      throw new TypeError("profiles.update takes connections, not github.");
    }
    return this.#client.call<Profile>("PUT", `/profiles/${encodeURIComponent(ref)}`, {
      body,
      query: projectQuery(this.#client, this.#project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * Delete a profile.
   *
   * @example
   * await si.profiles.delete("dev");
   */
  async delete(ref: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#client.call<void>("DELETE", `/profiles/${encodeURIComponent(ref)}`, {
      query: projectQuery(this.#client, this.#project),
      ...withSignal(options?.signal),
    });
  }
}

/**
 * A reusable SVM profile.
 *
 * @example
 * const profile = await si.profiles.get("dev");
 */
export type Profile = components["schemas"]["Profile"];

/**
 * The settings of `profiles.create`.
 *
 * @example
 * await si.profiles.create({ name: "dev", memory_mib: 4096 });
 */
export type ProfileCreate = Omit<components["schemas"]["ProfileCreate"], "github">;

/**
 * The settings of `profiles.update`.
 *
 * @example
 * await si.profiles.update("dev", { concurrency: 32 });
 */
export type ProfileUpdate = Omit<components["schemas"]["ProfileUpdate"], "github">;
