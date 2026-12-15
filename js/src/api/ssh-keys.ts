import type { HttpClient } from "../http.js";
import type { components } from "../generated/api.js";
import { withSignal } from "./shared.js";

/**
 * The SSH keys of the organization.
 *
 * @example
 * const key = await si.sshKeys.create({ public_key: "ssh-ed25519 AAAA..." });
 */
export class SshKeys {
  readonly #client: HttpClient;

  /**
   * @internal
   */
  constructor(client: HttpClient) {
    this.#client = client;
  }

  /**
   * List the SSH keys.
   *
   * @example
   * for (const key of await si.sshKeys.list()) console.log(key.fingerprint);
   */
  list(options?: { signal?: AbortSignal }): Promise<SshKey[]> {
    return this.#client.call<SshKey[]>("GET", "/ssh-keys", {
      ...withSignal(options?.signal),
    });
  }

  /**
   * Add an SSH public key.
   *
   * @example
   * const key = await si.sshKeys.create({ public_key: "ssh-ed25519 AAAA..." });
   */
  create(body: SshKeyCreate, options?: { signal?: AbortSignal }): Promise<SshKey> {
    return this.#client.call<SshKey>("POST", "/ssh-keys", {
      body,
      ...withSignal(options?.signal),
    });
  }

  /**
   * Delete an SSH key.
   *
   * @example
   * await si.sshKeys.delete("k5x2m8q1z0");
   */
  async delete(id: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#client.call<void>("DELETE", `/ssh-keys/${encodeURIComponent(id)}`, {
      ...withSignal(options?.signal),
    });
  }
}

/**
 * An SSH public key of the organization.
 *
 * @example
 * const keys = await si.sshKeys.list();
 */
export type SshKey = components["schemas"]["SshKey"];

/**
 * The settings of `sshKeys.create`.
 *
 * @example
 * await si.sshKeys.create({ public_key: "ssh-ed25519 AAAA..." });
 */
export type SshKeyCreate = components["schemas"]["SshKeyCreate"];
