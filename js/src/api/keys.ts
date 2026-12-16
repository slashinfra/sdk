import type { HttpClient } from "../http.js";
import type { Permission } from "../permissions.js";
import { withSignal } from "./shared.js";

/**
 * The API key of this client and its identity.
 *
 * @example
 * const whoami = await si.keys.whoami();
 * if ("org" in whoami) console.log(whoami.org);
 */
export class Keys {
  readonly #client: HttpClient;

  /**
   * @internal
   */
  constructor(client: HttpClient) {
    this.#client = client;
  }

  /**
   * Return the organization and key of this client's API key.
   *
   * @example
   * const whoami = await si.keys.whoami();
   * if ("org" in whoami) console.log(whoami.org);
   */
  whoami(options?: { signal?: AbortSignal }): Promise<Whoami> {
    return this.#client.call<Whoami>("GET", "/whoami", { ...withSignal(options?.signal) });
  }
}

/**
 * The identity of an API-key token.
 *
 * @example
 * const whoami = await si.keys.whoami();
 * if ("permissions" in whoami) console.log(whoami.permissions);
 */
export interface KeyWhoami {
  /** The key itself. */
  key: { id: string; name: string; expires_at: string | null };
  /** The id of the organization of the key. */
  org: string;
  /** The permissions of the key, in canonical order. */
  permissions: Permission[];
}

/**
 * The identity of a signed-in person.
 *
 * @example
 * const whoami = await si.keys.whoami();
 * if ("email" in whoami) console.log(whoami.email);
 */
export interface PersonWhoami {
  /** The email address of the signed-in person. */
  email: string;
  /** The id of the active organization. */
  org: string;
  /** The display name of the active organization. */
  org_name: string;
  /** The role of the person. */
  role: "viewer" | "member" | "admin" | "owner";
}

/**
 * The identity of the calling SVM.
 *
 * @example
 * const whoami = await si.keys.whoami();
 * if ("svm" in whoami) console.log(whoami.svm.id);
 */
export interface SvmWhoami {
  /** The calling SVM. */
  svm: { id: string; labels: Record<string, string>; name: string; project: string };
}

/**
 * The identity of the request key, the calling SVM or the signed-in person.
 *
 * @example
 * const whoami = await new Slashinfra({ apiKey: "si_key_..." }).whoami();
 * if ("org" in whoami) console.log(whoami.org);
 */
export type Whoami = KeyWhoami | PersonWhoami | SvmWhoami;
