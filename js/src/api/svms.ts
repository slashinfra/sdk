import { type HttpClient, type Query, wholeSeconds } from "../http.js";
import {
  Svm,
  type SvmCreateOptions,
  type SvmData,
  type SvmGetOrCreateOptions,
  type SvmListOptions,
} from "../svm/index.js";
import type { components } from "../generated/api.js";
import { projectQuery, withSignal } from "./shared.js";
import { Snapshots, type ArchiveInput } from "./snapshots.js";

type SvmCreated = components["schemas"]["SvmCreated"];
type SvmPage = components["schemas"]["SvmPage"];

/**
 * The SVMs of the client's project.
 *
 * @example
 * const vm = await si.svms.create({ name: "build-1" });
 */
export class Svms {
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
   * Create an SVM.
   *
   * A taken name answers `409 name_taken` and the request is never retried;
   * use {@link Svms.getOrCreate} to get the existing SVM instead. The answer
   * is read once from the API as a full handle. `ttl` is in seconds.
   *
   * @example
   * const vm = await si.svms.create({ name: "build-1", memory_mib: 4096, ttl: 86_400 });
   */
  async create(settings: SvmCreateOptions = {}, options?: { signal?: AbortSignal }): Promise<Svm> {
    return this.#createSvm(settings, false, options);
  }

  /**
   * Get the SVM with that name, or create it.
   *
   * The request may be retried safely: it creates the named SVM at most once.
   * `ttl` is in seconds.
   *
   * @example
   * const vm = await si.svms.getOrCreate({ name: "build-1", profile: "worker" });
   */
  async getOrCreate(
    settings: SvmGetOrCreateOptions,
    options?: { signal?: AbortSignal },
  ): Promise<Svm> {
    return this.#createSvm(settings, true, options);
  }

  async #createSvm(
    settings: SvmCreateOptions,
    getOrCreate: boolean,
    options?: { signal?: AbortSignal },
  ): Promise<Svm> {
    const { profile, ttl, image, archive, ...rest } = settings as SvmCreateOptions & {
      image?: string;
      archive?: ArchiveInput;
    };
    if ("github" in rest) {
      throw new TypeError("svms.create takes connections, not github.");
    }
    if (image !== undefined && archive !== undefined) {
      throw new TypeError("svms.create takes image or archive, not both.");
    }
    if (
      (image !== undefined || archive !== undefined) &&
      ("snapshot" in rest || "fork_of" in rest)
    ) {
      throw new TypeError("svms.create takes image or archive, not snapshot or fork_of.");
    }
    const body: Record<string, unknown> = { ...rest };
    delete body.get_or_create;
    if (image !== undefined || archive !== undefined) {
      const snapshot = await new Snapshots(this.#client, this.#project).create({
        ...(image === undefined ? {} : { image }),
        ...(archive === undefined ? {} : { archive }),
        wait: true,
        timeout: 1800,
        ...withSignal(options?.signal),
      });
      body.snapshot = snapshot.name;
    }
    if (profile !== undefined && body.profile_id === undefined) {
      body.profile_id = profile;
    }
    if (ttl !== undefined) {
      body.ttl_s = wholeSeconds(ttl);
    }
    if (getOrCreate) {
      body.get_or_create = true;
    }
    if (this.#project !== undefined) {
      body.project = this.#project;
    } else if (body.project === undefined && this.#client.project !== undefined) {
      body.project = this.#client.project;
    }
    const created = await this.#client.call<SvmCreated>("POST", "/svms", {
      body,
      retry: getOrCreate,
      ...withSignal(options?.signal),
    });
    const project = typeof body.project === "string" ? body.project : undefined;
    return this.#get(created.id, options?.signal, project);
  }

  /**
   * Get an SVM by its id, name or host.
   *
   * @example
   * const vm = await si.svms.get("build-1");
   */
  get(ref: string, options?: { project?: string; signal?: AbortSignal }): Promise<Svm> {
    return this.#get(ref, options?.signal, options?.project);
  }

  /**
   * Mark an SVM for deletion.
   *
   * @example
   * await si.svms.delete("6f1c0f0e8a");
   */
  async delete(id: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#client.call<void>("DELETE", `/svms/${encodeURIComponent(id)}`, {
      query: projectQuery(this.#client, this.#project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * List the SVMs, a page at a time.
   *
   * @example
   * for await (const vm of si.svms.list({ label: { team: "core" } })) {
   *   console.log(vm.name);
   * }
   */
  list(options: SvmListOptions = {}): AsyncIterable<Svm> {
    return this.#list(options);
  }

  async #get(ref: string, signal: AbortSignal | undefined, project?: string): Promise<Svm> {
    const data = await this.#client.call<SvmData>("GET", `/svms/${encodeURIComponent(ref)}`, {
      query: projectQuery(this.#client, this.#project ?? project),
      ...withSignal(signal),
    });
    return new Svm(this.#client, data, (settings, forkOptions) =>
      this.create({ ...settings, fork_of: data.id }, forkOptions),
    );
  }

  async *#list(options: SvmListOptions): AsyncGenerator<Svm> {
    const query: Query = projectQuery(this.#client, this.#project ?? options.project);
    if (options.limit !== undefined) {
      query.limit = options.limit;
    }
    if (options.label !== undefined) {
      for (const [key, value] of Object.entries(options.label)) {
        query[`label.${key}`] = value;
      }
    }
    let cursor: string | undefined;
    do {
      if (cursor !== undefined) {
        query.cursor = cursor;
      }
      const page = await this.#client.call<SvmPage>("GET", "/svms", {
        query,
        ...withSignal(options.signal),
      });
      for (const data of page.svms) {
        yield new Svm(this.#client, data, (settings, forkOptions) =>
          this.create({ ...settings, fork_of: data.id }, forkOptions),
        );
      }
      cursor = page.next_cursor ?? undefined;
    } while (cursor !== undefined);
  }
}
