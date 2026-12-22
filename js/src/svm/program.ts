import { NotFoundError, SlashinfraError } from "../errors.js";
import { PROGRAM_SPECS, RESPONSE_SCHEMAS, type FieldSpec } from "../generated/guest-schemas.js";
import { isRecord } from "../util.js";
import type { Exec, ExecResult } from "./types.js";

export async function runProgram(
  exec: Exec,
  program: string,
  argv: string[],
  signal: AbortSignal | undefined,
): Promise<ExecResult> {
  const result = await exec(argv, signal === undefined ? {} : { signal });
  return requireOk(result, program);
}

export function requireOk(result: ExecResult, program: string): ExecResult {
  if (result.exitCode === 0) {
    return result;
  }
  const spec = PROGRAM_SPECS[program];
  const label = spec?.label ?? program;
  const message =
    result.stderr.trim() || result.stdout.trim() || `${label} exited with ${result.exitCode}.`;
  if (spec?.not_found_exit !== undefined && result.exitCode === spec.not_found_exit) {
    throw new NotFoundError({ status: 404, code: "not_found", summary: message });
  }
  const failure = spec?.failure ?? { status: 200, code: `${program}_failed` };
  throw new SlashinfraError({ status: failure.status, code: failure.code, summary: message });
}

export function parseRecord(
  text: string,
  schemaName: string,
  notJson: string,
  invalid: string,
): Record<string, unknown> {
  const parsed = parseJson(text, notJson);
  const schema = RESPONSE_SCHEMAS[schemaName];
  if (!isRecord(parsed) || schema === undefined || !matchesSchema(parsed, schema)) {
    throw invalidResponse(invalid);
  }
  return parsed;
}

export function parseRecords(
  text: string,
  schemaName: string,
  notJson: string,
  notList: string,
  invalid: string,
): Record<string, unknown>[] {
  const parsed = parseJson(text, notJson);
  if (!Array.isArray(parsed)) {
    throw invalidResponse(notList);
  }
  const schema = RESPONSE_SCHEMAS[schemaName];
  if (schema === undefined) {
    throw invalidResponse(invalid);
  }
  return parsed.map((item) => {
    if (!isRecord(item) || !matchesSchema(item, schema)) {
      throw invalidResponse(invalid);
    }
    return item;
  });
}

// eslint-disable-next-line typescript/no-unnecessary-type-parameters -- callers name the validated field type
export function field<T>(record: Record<string, unknown>, key: string): T {
  // eslint-disable-next-line typescript/no-unsafe-type-assertion -- the descriptor validated every field
  return record[key] as T;
}

function parseJson(text: string, message: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    throw invalidResponse(message);
  }
}

function invalidResponse(summary: string): SlashinfraError {
  return new SlashinfraError({ status: 0, code: "invalid_response", summary });
}

function matchesSchema(value: Record<string, unknown>, schema: Record<string, FieldSpec>): boolean {
  return Object.entries(schema).every(([key, spec]) => matchesField(value[key], spec));
}

function matchesField(value: unknown, spec: FieldSpec): boolean {
  if (value === null) {
    return spec.nullable === true;
  }
  if (spec.enum !== undefined) {
    return typeof value === "string" && spec.enum.includes(value);
  }
  if (spec.type === undefined) {
    return false;
  }
  switch (spec.type) {
    case "string":
      return typeof value === "string" && value.length >= (spec.min_length ?? 0);
    case "integer":
      return typeof value === "number" && Number.isInteger(value);
    case "number":
      return typeof value === "number" && Number.isFinite(value);
    case "boolean":
      return typeof value === "boolean";
    case "string_list":
      return Array.isArray(value) && value.every((item) => typeof item === "string");
    case "string_map":
      return isRecord(value) && Object.values(value).every((item) => typeof item === "string");
    default:
      return false;
  }
}
