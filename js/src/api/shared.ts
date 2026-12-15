import type { HttpClient, Query } from "../http.js";

export function projectQuery(client: HttpClient, project?: string): Query {
  const value = project ?? client.project;
  return value === undefined ? {} : { project: value };
}

export function withSignal(signal: AbortSignal | undefined): { signal?: AbortSignal } {
  return signal === undefined ? {} : { signal };
}
