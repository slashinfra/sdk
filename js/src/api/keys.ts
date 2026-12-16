import type { HttpClient } from "../http.js";
import type { components } from "../generated/api.js";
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

type WhoamiSchema = components["schemas"]["Whoami"];

/**
 * The identity of an API-key token.
 *
 * @example
 * const whoami = await si.keys.whoami();
 * if ("permissions" in whoami) console.log(whoami.permissions);
 */
export type KeyWhoami = Extract<WhoamiSchema, { key: unknown }>;

/**
 * The identity of a signed-in person.
 *
 * @example
 * const whoami = await si.keys.whoami();
 * if ("email" in whoami) console.log(whoami.email);
 */
export type PersonWhoami = Extract<WhoamiSchema, { email: string }>;

/**
 * The identity of the calling SVM.
 *
 * @example
 * const whoami = await si.keys.whoami();
 * if ("svm" in whoami) console.log(whoami.svm.id);
 */
export type SvmWhoami = Extract<WhoamiSchema, { svm: unknown }>;

/**
 * The identity of the request key, the calling SVM or the signed-in person.
 *
 * @example
 * const whoami = await new Slashinfra({ apiKey: "si_key_..." }).whoami();
 * if ("org" in whoami) console.log(whoami.org);
 */
export type Whoami = WhoamiSchema;
