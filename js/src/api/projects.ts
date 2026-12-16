import type { HttpClient } from "../http.js";
import type { components } from "../generated/api.js";
import type { Permission } from "../permissions.js";
import { withSignal } from "./shared.js";

/**
 * The projects of the organization.
 *
 * @example
 * const project = await si.projects.create({ name: "staging" });
 */
export class Projects {
  /** The access rules of each project. */
  readonly accessRules: ProjectAccessRules;

  readonly #client: HttpClient;

  /**
   * @internal
   */
  constructor(client: HttpClient) {
    this.#client = client;
    this.accessRules = new ProjectAccessRules(client);
  }

  /**
   * List the projects.
   *
   * @example
   * for (const project of await si.projects.list()) console.log(project.name);
   */
  list(options?: { signal?: AbortSignal }): Promise<Project[]> {
    return this.#client.call<Project[]>("GET", "/projects", { ...withSignal(options?.signal) });
  }

  /**
   * Get a project by its id or name.
   *
   * @example
   * const project = await si.projects.get("staging");
   */
  get(ref: string, options?: { signal?: AbortSignal }): Promise<Project> {
    return this.#client.call<Project>("GET", `/projects/${encodeURIComponent(ref)}`, {
      ...withSignal(options?.signal),
    });
  }

  /**
   * Create a project.
   *
   * @example
   * const project = await si.projects.create({ name: "staging" });
   */
  create(body: ProjectCreate, options?: { signal?: AbortSignal }): Promise<Project> {
    return this.#client.call<Project>("POST", "/projects", {
      body,
      ...withSignal(options?.signal),
    });
  }

  /**
   * Rename a project.
   *
   * @example
   * await si.projects.update("staging", { name: "production" });
   */
  update(ref: string, body: ProjectUpdate, options?: { signal?: AbortSignal }): Promise<Project> {
    return this.#client.call<Project>("PATCH", `/projects/${encodeURIComponent(ref)}`, {
      body,
      ...withSignal(options?.signal),
    });
  }

  /**
   * Delete a project.
   *
   * @example
   * await si.projects.delete("staging");
   */
  async delete(ref: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#client.call<void>("DELETE", `/projects/${encodeURIComponent(ref)}`, {
      ...withSignal(options?.signal),
    });
  }
}

/**
 * The access rules of one project.
 *
 * @example
 * const rules = await si.projects.accessRules.get("staging");
 * console.log(rules.rules.length);
 */
export class ProjectAccessRules {
  readonly #client: HttpClient;

  /**
   * @internal
   */
  constructor(client: HttpClient) {
    this.#client = client;
  }

  /**
   * Get the access rules of a project.
   *
   * @example
   * const rules = await si.projects.accessRules.get("staging");
   * console.log(rules.rules[0]?.permissions);
   */
  get(ref: string, options?: { signal?: AbortSignal }): Promise<AccessRules> {
    return this.#client.call<AccessRules>(
      "GET",
      `/projects/${encodeURIComponent(ref)}/access-rules`,
      { ...withSignal(options?.signal) },
    );
  }

  /**
   * Replace the access rules of a project whole.
   *
   * @example
   * await si.projects.accessRules.set("staging", {
   *   rules: [{ from: { role: "worker" }, to: {}, permissions: ["svms:read"] }],
   * });
   */
  set(ref: string, body: AccessRulesSet, options?: { signal?: AbortSignal }): Promise<AccessRules> {
    return this.#client.call<AccessRules>(
      "PUT",
      `/projects/${encodeURIComponent(ref)}/access-rules`,
      { body, ...withSignal(options?.signal) },
    );
  }
}

/**
 * The access rules of a {@link ProjectClient}'s project.
 *
 * @example
 * const rules = await acme.accessRules.get();
 * await acme.accessRules.set([{ from: { role: "worker" }, to: {}, permissions: ["svms:read"] }]);
 */
export class BoundAccessRules {
  readonly #client: HttpClient;
  readonly #project: string;

  /**
   * @internal
   */
  constructor(client: HttpClient, project: string) {
    this.#client = client;
    this.#project = project;
  }

  /**
   * Get the access rules of the view's project.
   *
   * @example
   * const rules = await acme.accessRules.get();
   * console.log(rules.rules.length);
   */
  get(options?: { signal?: AbortSignal }): Promise<AccessRules> {
    return this.#client.call<AccessRules>(
      "GET",
      `/projects/${encodeURIComponent(this.#project)}/access-rules`,
      { ...withSignal(options?.signal) },
    );
  }

  /**
   * Replace the access rules of the view's project whole.
   *
   * @example
   * await acme.accessRules.set([
   *   { from: { role: "orchestrator" }, to: { role: "worker" }, permissions: ["svms:read"] },
   * ]);
   */
  set(rules: AccessRulesSet["rules"], options?: { signal?: AbortSignal }): Promise<AccessRules> {
    return this.#client.call<AccessRules>(
      "PUT",
      `/projects/${encodeURIComponent(this.#project)}/access-rules`,
      { body: { rules }, ...withSignal(options?.signal) },
    );
  }
}

/**
 * A project of the organization.
 *
 * @example
 * const project = await si.projects.create({ name: "staging" });
 */
export type Project = components["schemas"]["Project"];

/**
 * The settings of `projects.create`.
 *
 * @example
 * await si.projects.create({ name: "staging" });
 */
export type ProjectCreate = components["schemas"]["ProjectCreate"];

/**
 * The settings of `projects.update`.
 *
 * @example
 * await si.projects.update("staging", { name: "production" });
 */
export type ProjectUpdate = components["schemas"]["ProjectUpdate"];

/**
 * One access rule of a project: callers that match `from` hold `permissions` on targets that match `to`.
 *
 * @example
 * const rule: AccessRule = { from: { role: "worker" }, to: {}, permissions: ["svms:read"] };
 */
export interface AccessRule {
  /** The labels of the calling SVM. */
  from: Record<string, string>;
  /** The labels of the target SVM; `{}` matches every SVM of the project. */
  to: Record<string, string>;
  /** The permissions granted, in canonical order. */
  permissions: Permission[];
}

/**
 * The access rules of a project.
 *
 * @example
 * const rules = await si.projects.accessRules.get("staging");
 * console.log(rules.rules.length);
 */
export interface AccessRules {
  /** The rules of the project. */
  rules: AccessRule[];
}

/**
 * The body of `projects.accessRules.set`, replacing the stored rules whole.
 *
 * @example
 * await si.projects.accessRules.set("staging", { rules: [{ from: {}, to: {}, permissions: ["svms:read"] }] });
 */
export interface AccessRulesSet {
  /** The rules that replace the stored list. */
  rules: AccessRule[];
}
