import type { ApiRequestOptions, HttpMethod } from "../http.js";

export interface ApiCalls {
  ref(): string;
  call<T>(method: HttpMethod, path: string, options?: ApiRequestOptions): Promise<T>;
  callBytes(method: HttpMethod, path: string, options?: ApiRequestOptions): Promise<Uint8Array>;
}

export function serviceCommand(command: string | string[], what: string): string[] {
  if (typeof command === "string") {
    return ["/bin/bash", "-c", command];
  }
  if (command.length === 0) {
    throw new RangeError(`${what} needs a program.`);
  }
  return [...command];
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
