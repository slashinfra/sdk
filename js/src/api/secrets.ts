import type { HttpClient } from "../http.js";
import type { components } from "../generated/api.js";
import { projectQuery, withSignal } from "./shared.js";

/**
 * The secrets of the client's project.
 *
 * @example
 * const secret = await si.secrets.create({ name: "openai", value: "sk-..." });
 */
export class Secrets {
  /** The shared catalog of secret injection presets. */
  declare readonly presets: SecretsPresets;

  readonly #client: HttpClient;
  readonly #project: string | undefined;

  /**
   * @internal
   */
  constructor(client: HttpClient, project?: string) {
    this.#client = client;
    this.#project = project;
    if (project === undefined) {
      this.presets = new SecretsPresets(client);
    }
  }

  /**
   * List the secrets. Their values are never returned.
   *
   * @example
   * for (const secret of await si.secrets.list()) console.log(secret.name);
   */
  list(options?: { signal?: AbortSignal }): Promise<Secret[]> {
    return this.#client.call<Secret[]>("GET", "/secrets", {
      query: projectQuery(this.#client, this.#project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * Create a secret.
   *
   * @example
   * const secret = await si.secrets.create({ name: "openai", value: "sk-..." });
   */
  create(body: SecretCreate, options?: { signal?: AbortSignal }): Promise<Secret> {
    const next: SecretCreate = { ...body };
    if (this.#project !== undefined) {
      next.project = this.#project;
    } else if (next.project === undefined && this.#client.project !== undefined) {
      next.project = this.#client.project;
    }
    return this.#client.call<Secret>("POST", "/secrets", {
      body: next,
      ...withSignal(options?.signal),
    });
  }

  /**
   * Change the description of a secret.
   *
   * @example
   * await si.secrets.update("openai", { description: "production key" });
   */
  update(ref: string, body: SecretUpdate, options?: { signal?: AbortSignal }): Promise<Secret> {
    return this.#client.call<Secret>("PATCH", `/secrets/${encodeURIComponent(ref)}`, {
      body,
      query: projectQuery(this.#client, this.#project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * Replace the value of a secret.
   *
   * @example
   * await si.secrets.replace("openai", { value: "sk-..." });
   */
  replace(ref: string, body: SecretReplace, options?: { signal?: AbortSignal }): Promise<Secret> {
    return this.#client.call<Secret>("PUT", `/secrets/${encodeURIComponent(ref)}`, {
      body,
      query: projectQuery(this.#client, this.#project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * Delete a secret.
   *
   * @example
   * await si.secrets.delete("openai");
   */
  async delete(ref: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#client.call<void>("DELETE", `/secrets/${encodeURIComponent(ref)}`, {
      query: projectQuery(this.#client, this.#project),
      ...withSignal(options?.signal),
    });
  }
}

/**
 * The shared catalog of secret injection presets.
 *
 * @example
 * const presets = await si.secrets.presets.list();
 * console.log(presets[0]?.service);
 */
export class SecretsPresets {
  readonly #client: HttpClient;

  /**
   * @internal
   */
  constructor(client: HttpClient) {
    this.#client = client;
  }

  /**
   * List the secret injection presets, in display order.
   *
   * @example
   * for (const preset of await si.secrets.presets.list()) console.log(preset.service);
   */
  list(options?: { signal?: AbortSignal }): Promise<SecretPreset[]> {
    return this.#client.call<SecretPreset[]>("GET", "/secret-injection-presets", {
      ...withSignal(options?.signal),
    });
  }
}

/**
 * The secrets of a {@link ProjectClient}'s project; the preset catalog is not
 * part of the view.
 *
 * @example
 * const secret = await acme.secrets.create({ name: "openai", value: "sk-..." });
 */
export type BoundSecrets = Omit<Secrets, "presets" | "create"> & {
  /** Create a secret in the view's project. */
  create(body: Omit<SecretCreate, "project">, options?: { signal?: AbortSignal }): Promise<Secret>;
};

/**
 * A secret of the organization. Its value is never returned.
 *
 * @example
 * const secret = await si.secrets.create({ name: "openai", value: "sk-..." });
 */
export type Secret = components["schemas"]["Secret"];

/**
 * The settings of `secrets.create`.
 *
 * @example
 * await si.secrets.create({ name: "openai", value: "sk-..." });
 */
export type SecretCreate = components["schemas"]["SecretCreate"];

/**
 * The settings of `secrets.update`.
 *
 * @example
 * await si.secrets.update("openai", { description: "production key" });
 */
export type SecretUpdate = components["schemas"]["SecretUpdate"];

/**
 * The settings of `secrets.replace`.
 *
 * @example
 * await si.secrets.replace("openai", { value: "sk-..." });
 */
export type SecretReplace = components["schemas"]["SecretReplace"];

/**
 * One prepared secret injection of the preset catalog.
 *
 * @example
 * const presets = await si.secrets.presets.list();
 * console.log(presets[0]?.service);
 */
export type SecretPreset = components["schemas"]["SecretPreset"];

/**
 * One rule of a secret injection preset.
 *
 * @example
 * const presets = await si.secrets.presets.list();
 * console.log(presets[0]?.rules[0]?.domain);
 */
export type SecretPresetRule = components["schemas"]["SecretPresetRule"];
