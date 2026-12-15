import type { components } from "../generated/api.js";
import type { ApiCalls } from "./shared.js";

/**
 * The past fires of one schedule of an SVM.
 *
 * @example
 * const runs = await vm.schedules.runs.list("01JCK3AAAAAAAAAAAAAAAAAAAA");
 * console.log(runs[0]?.status);
 */
export class SvmScheduleRuns {
  readonly #api: ApiCalls;

  /**
   * @internal
   */
  constructor(api: ApiCalls) {
    this.#api = api;
  }

  /**
   * List the last 50 runs of a schedule, newest first.
   *
   * @example
   * const runs = await vm.schedules.runs.list("01JCK3AAAAAAAAAAAAAAAAAAAA");
   * console.log(runs.length);
   */
  async list(scheduleId: string, options?: { signal?: AbortSignal }): Promise<ScheduleRun[]> {
    return this.#api.call<ScheduleRun[]>(
      "GET",
      `/svms/${encodeURIComponent(this.#ref())}/schedules/${encodeURIComponent(scheduleId)}/runs`,
      { ...options },
    );
  }

  #ref(): string {
    return this.#api.ref();
  }
}

/**
 * The schedules of one SVM.
 *
 * @example
 * const schedule = await vm.schedules.create({
 *   name: "nightly",
 *   cron: "0 3 * * *",
 *   action: { type: "command", command: "make backup" },
 * });
 * console.log(schedule.next_at);
 */
export class SvmSchedules {
  /** The past fires of each schedule. */
  readonly runs: SvmScheduleRuns;

  readonly #api: ApiCalls;

  /**
   * @internal
   */
  constructor(api: ApiCalls) {
    this.#api = api;
    this.runs = new SvmScheduleRuns(api);
  }

  /**
   * List the schedules of the SVM, by name.
   *
   * @example
   * for (const schedule of await vm.schedules.list()) console.log(schedule.name);
   */
  async list(options?: { signal?: AbortSignal }): Promise<Schedule[]> {
    return this.#api.call<Schedule[]>("GET", `/svms/${encodeURIComponent(this.#ref())}/schedules`, {
      ...options,
    });
  }

  /**
   * Create a schedule of the SVM.
   *
   * @example
   * const schedule = await vm.schedules.create({
   *   name: "nightly",
   *   cron: "0 3 * * *",
   *   action: { type: "command", command: "make backup" },
   * });
   * console.log(schedule.name);
   */
  async create(body: ScheduleCreate, options?: { signal?: AbortSignal }): Promise<Schedule> {
    return this.#api.call<Schedule>("POST", `/svms/${encodeURIComponent(this.#ref())}/schedules`, {
      body,
      ...options,
    });
  }

  /**
   * Get one schedule of the SVM by id or name.
   *
   * @example
   * const schedule = await vm.schedules.get("nightly");
   * console.log(schedule.cron);
   */
  async get(id: string, options?: { signal?: AbortSignal }): Promise<Schedule> {
    return this.#api.call<Schedule>(
      "GET",
      `/svms/${encodeURIComponent(this.#ref())}/schedules/${encodeURIComponent(id)}`,
      { ...options },
    );
  }

  /**
   * Change a schedule of the SVM.
   *
   * @example
   * await vm.schedules.update("nightly", { enabled: false });
   */
  async update(
    id: string,
    body: ScheduleUpdate,
    options?: { signal?: AbortSignal },
  ): Promise<Schedule> {
    return this.#api.call<Schedule>(
      "PATCH",
      `/svms/${encodeURIComponent(this.#ref())}/schedules/${encodeURIComponent(id)}`,
      { body, ...options },
    );
  }

  /**
   * Delete a schedule of the SVM.
   *
   * @example
   * await vm.schedules.delete("nightly");
   */
  async delete(id: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#api.call<void>(
      "DELETE",
      `/svms/${encodeURIComponent(this.#ref())}/schedules/${encodeURIComponent(id)}`,
      { ...options },
    );
  }

  /**
   * Fire a schedule of the SVM now.
   *
   * @example
   * await vm.schedules.run("nightly");
   */
  async run(id: string, options?: { signal?: AbortSignal }): Promise<ScheduleRunStarted> {
    return this.#api.call<ScheduleRunStarted>(
      "POST",
      `/svms/${encodeURIComponent(this.#ref())}/schedules/${encodeURIComponent(id)}/run`,
      { ...options },
    );
  }

  #ref(): string {
    return this.#api.ref();
  }
}

/**
 * One schedule of an SVM.
 *
 * @example
 * const schedule = await vm.schedules.create({
 *   name: "nightly",
 *   cron: "0 3 * * *",
 *   action: { type: "command", command: "make backup" },
 * });
 * console.log(schedule.next_at);
 */
export type Schedule = components["schemas"]["Schedule"];

/**
 * The settings of `svms.schedules.create`.
 *
 * @example
 * await vm.schedules.create({
 *   name: "nightly",
 *   cron: "0 3 * * *",
 *   action: { type: "snapshot", keep: 7 },
 * });
 */
export type ScheduleCreate = components["schemas"]["ScheduleCreate"];

/**
 * One past fire of a schedule.
 *
 * @example
 * const runs = await vm.schedules.runs.list("01JCK3AAAAAAAAAAAAAAAAAAAA");
 * console.log(runs[0]?.status);
 */
export type ScheduleRun = components["schemas"]["ScheduleRun"];

/**
 * The answer of `svms.schedules.run`: the queued run and its due time.
 *
 * @example
 * const started = await vm.schedules.run("nightly");
 * console.log(started.run);
 */
export type ScheduleRunStarted = components["schemas"]["ScheduleRunStarted"];

/**
 * The settings of `svms.schedules.update`.
 *
 * @example
 * await vm.schedules.update("nightly", { enabled: false });
 */
export type ScheduleUpdate = components["schemas"]["ScheduleUpdate"];
