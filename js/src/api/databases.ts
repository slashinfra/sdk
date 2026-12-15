import type { HttpClient } from "../http.js";
import type { components } from "../generated/api.js";
import type { Schedule } from "../svm/schedules.js";
import { projectQuery, withSignal } from "./shared.js";

/**
 * The scheduled backups of one database.
 *
 * @example
 * const schedule = await si.databases.backups.create("app", { cron: "0 3 * * *", keep: 7 });
 * console.log(schedule.name);
 */
export class DatabasesBackups {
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
   * List the backup schedules of a database.
   *
   * @example
   * for (const schedule of await si.databases.backups.list("app")) console.log(schedule.cron);
   */
  list(name: string, options?: { project?: string; signal?: AbortSignal }): Promise<Schedule[]> {
    return this.#client.call<Schedule[]>("GET", `/databases/${encodeURIComponent(name)}/backups`, {
      query: projectQuery(this.#client, this.#project ?? options?.project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * Schedule regular backup snapshots of a database.
   *
   * @example
   * const schedule = await si.databases.backups.create("app", { cron: "0 3 * * *", keep: 7 });
   * console.log(schedule.name);
   */
  create(
    name: string,
    body: DatabaseBackupCreate,
    options?: { project?: string; signal?: AbortSignal },
  ): Promise<Schedule> {
    return this.#client.call<Schedule>("POST", `/databases/${encodeURIComponent(name)}/backups`, {
      body,
      query: projectQuery(this.#client, this.#project ?? options?.project),
      ...withSignal(options?.signal),
    });
  }
}

/**
 * The branches of one database; each branch is a machine of its own.
 *
 * @example
 * const branch = await si.databases.branches.create("app", { name: "dev" });
 * console.log(branch.connection.forward);
 */
export class DatabasesBranches {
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
   * Create a branch of a database.
   *
   * @example
   * const branch = await si.databases.branches.create("app", { name: "dev", from: "main" });
   * console.log(branch.name);
   */
  create(
    name: string,
    body: DatabaseBranchCreate,
    options?: { project?: string; signal?: AbortSignal },
  ): Promise<DatabaseBranch> {
    return this.#client.call<DatabaseBranch>(
      "POST",
      `/databases/${encodeURIComponent(name)}/branches`,
      {
        body,
        query: projectQuery(this.#client, this.#project ?? options?.project),
        ...withSignal(options?.signal),
      },
    );
  }

  /**
   * Delete one branch of a database.
   *
   * @example
   * await si.databases.branches.delete("app", "dev");
   */
  async delete(
    name: string,
    branch: string,
    options?: { project?: string; signal?: AbortSignal },
  ): Promise<void> {
    await this.#client.call<void>(
      "DELETE",
      `/databases/${encodeURIComponent(name)}/branches/${encodeURIComponent(branch)}`,
      {
        query: projectQuery(this.#client, this.#project ?? options?.project),
        ...withSignal(options?.signal),
      },
    );
  }

  /**
   * Rotate the password of one branch.
   *
   * @example
   * const password = await si.databases.branches.rotatePassword("app", "main");
   * console.log(password.connection.user);
   */
  rotatePassword(
    name: string,
    branch: string,
    options?: { project?: string; signal?: AbortSignal },
  ): Promise<DatabasePassword> {
    return this.#client.call<DatabasePassword>(
      "POST",
      `/databases/${encodeURIComponent(name)}/branches/${encodeURIComponent(branch)}/password`,
      {
        query: projectQuery(this.#client, this.#project ?? options?.project),
        ...withSignal(options?.signal),
      },
    );
  }
}

/**
 * The Postgres databases of the client's project.
 *
 * @example
 * const database = await si.databases.create({ name: "app" });
 * console.log(database.connection.forward);
 */
export class Databases {
  /** The scheduled backups of each database. */
  readonly backups: DatabasesBackups;

  /** The branches of each database. */
  readonly branches: DatabasesBranches;

  readonly #client: HttpClient;
  readonly #project: string | undefined;

  /**
   * @internal
   */
  constructor(client: HttpClient, project?: string) {
    this.#client = client;
    this.#project = project;
    this.backups = new DatabasesBackups(client, project);
    this.branches = new DatabasesBranches(client, project);
  }

  /**
   * List the databases, newest first.
   *
   * @example
   * for (const database of await si.databases.list()) console.log(database.name);
   */
  list(options?: { project?: string; signal?: AbortSignal }): Promise<Database[]> {
    return this.#client.call<Database[]>("GET", "/databases", {
      query: projectQuery(this.#client, this.#project ?? options?.project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * Create a database with its `main` branch.
   *
   * @example
   * const database = await si.databases.create({ name: "app", size: 512 });
   * console.log(database.connection.user);
   */
  create(body: DatabaseCreate, options?: { signal?: AbortSignal }): Promise<DatabaseCreated> {
    const next: DatabaseCreate = { ...body };
    if (this.#project !== undefined) {
      next.project = this.#project;
    } else if (next.project === undefined && this.#client.project !== undefined) {
      next.project = this.#client.project;
    }
    return this.#client.call<DatabaseCreated>("POST", "/databases", {
      body: next,
      ...withSignal(options?.signal),
    });
  }

  /**
   * Get a database by name.
   *
   * @example
   * const database = await si.databases.get("app");
   * console.log(database.branches);
   */
  get(name: string, options?: { project?: string; signal?: AbortSignal }): Promise<Database> {
    return this.#client.call<Database>("GET", `/databases/${encodeURIComponent(name)}`, {
      query: projectQuery(this.#client, this.#project ?? options?.project),
      ...withSignal(options?.signal),
    });
  }

  /**
   * Delete a database and every branch of it.
   *
   * @example
   * await si.databases.delete("app");
   */
  async delete(name: string, options?: { project?: string; signal?: AbortSignal }): Promise<void> {
    await this.#client.call<void>("DELETE", `/databases/${encodeURIComponent(name)}`, {
      query: projectQuery(this.#client, this.#project ?? options?.project),
      ...withSignal(options?.signal),
    });
  }
}

/**
 * How a client reaches a database branch.
 *
 * @example
 * const database = await si.databases.create({ name: "app" });
 * console.log(database.connection.forward);
 */
export type DatabaseConnection = components["schemas"]["DatabaseConnection"];

/**
 * A Postgres database of a project, without its connection password.
 *
 * @example
 * const databases = await si.databases.list();
 * console.log(databases[0]?.branches);
 */
export type Database = components["schemas"]["Database"];

/**
 * The settings of `databases.create`.
 *
 * @example
 * const database = await si.databases.create({ name: "app", size: 512 });
 * console.log(database.name);
 */
export type DatabaseCreate = components["schemas"]["DatabaseCreate"];

/**
 * The answer of `databases.create`, with the password of its connection.
 *
 * @example
 * const database = await si.databases.create({ name: "app" });
 * console.log(database.connection.user);
 */
export type DatabaseCreated = components["schemas"]["DatabaseCreated"];

/**
 * One branch of a database; each branch is a machine of its own.
 *
 * @example
 * const branch = await si.databases.branches.create("app", { name: "dev" });
 * console.log(branch.connection.forward);
 */
export type DatabaseBranch = components["schemas"]["DatabaseBranch"];

/**
 * The settings of `databases.branches.create`.
 *
 * @example
 * await si.databases.branches.create("app", { name: "dev", from: "main" });
 */
export type DatabaseBranchCreate = components["schemas"]["DatabaseBranchCreate"];

/**
 * The settings of `databases.backups.create`.
 *
 * @example
 * await si.databases.backups.create("app", { cron: "0 3 * * *", keep: 7 });
 */
export type DatabaseBackupCreate = components["schemas"]["DatabaseBackupCreate"];

/**
 * The rotated connection of one branch, with its new password.
 *
 * @example
 * const password = await si.databases.branches.rotatePassword("app", "main");
 * console.log(password.connection.user);
 */
export type DatabasePassword = components["schemas"]["DatabasePassword"];
