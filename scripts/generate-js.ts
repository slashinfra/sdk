// Generates the JavaScript client's shared constants from the SDK descriptors in spec/.

import { join } from "node:path";

const root = join(import.meta.dir, "..");
const spec = join(root, "spec");
const output = join(root, "js", "src", "generated");

interface ClientErrorEntry {
  fix?: string;
  prevent?: string;
  docs: string;
}

interface SdkSpec {
  api_version: string;
  default_base_url: string;
  svm_identity_path: string;
  status_codes: Record<string, string>;
  client_errors: Record<string, ClientErrorEntry | null>;
  fix_overrides: Record<string, string>;
}

interface GuestProgram {
  path?: string;
  label?: string;
  log_dir?: string;
  failure?: { status: number; code: string };
  not_found_exit?: number;
}

interface GuestSpec {
  programs: Record<string, GuestProgram>;
  responses: Record<string, Record<string, unknown>>;
}

const sdk = (await Bun.file(join(spec, "sdk.json")).json()) as SdkSpec;
const guest = (await Bun.file(join(spec, "guest-programs.json")).json()) as GuestSpec;

function write(name: string, lines: string[]): Promise<number> {
  return Bun.write(join(output, name), `${lines.join("\n")}\n`);
}

const clientErrors = Object.fromEntries(
  Object.entries(sdk.client_errors).map(([code, entry]) => [
    code,
    Object.fromEntries(
      Object.entries(entry ?? {}).filter(([, value]) => value !== null),
    ),
  ]),
);

await write("sdk.ts", [
  "// Generated from spec/sdk.json. Do not edit by hand.",
  "",
  "export interface ClientErrorInfo {",
  "  readonly fix?: string | undefined;",
  "  readonly prevent?: string | undefined;",
  "  readonly docs: string;",
  "}",
  "",
  `export const API_VERSION: string = ${JSON.stringify(sdk.api_version)};`,
  `export const DEFAULT_BASE_URL: string = ${JSON.stringify(sdk.default_base_url)};`,
  `export const SVM_IDENTITY_PATH: string = ${JSON.stringify(sdk.svm_identity_path)};`,
  "",
  `export const STATUS_CODES: Record<number, string> = ${JSON.stringify(sdk.status_codes, null, 2)};`,
  "",
  `export const CLIENT_ERRORS: Record<string, ClientErrorInfo> = ${JSON.stringify(clientErrors, null, 2)};`,
  "",
  `export const FIX_OVERRIDES: Record<string, string> = ${JSON.stringify(sdk.fix_overrides, null, 2)};`,
]);

const paths = Object.fromEntries(
  Object.entries(guest.programs)
    .filter(([, program]) => typeof program.path === "string")
    .map(([name, program]) => [name, program.path]),
);

await write("guest.ts", [
  "// Generated from spec/guest-programs.json. Do not edit by hand.",
  "",
  `export const PROGRAM_PATHS = ${JSON.stringify(paths, null, 2)} as const;`,
  "",
  `export const JOB_LOG_DIR: string = ${JSON.stringify(guest.programs.job?.log_dir ?? null)};`,
]);

await write("guest-schemas.ts", [
  "// Generated from spec/guest-programs.json. Do not edit by hand.",
  "",
  "export interface FieldSpec {",
  '  type?: "string" | "integer" | "number" | "boolean" | "string_list" | "string_map";',
  "  enum?: readonly string[];",
  "  nullable?: boolean;",
  "  min_length?: number;",
  "}",
  "",
  "export interface ProgramSpec {",
  "  label: string;",
  "  failure?: { status: number; code: string };",
  "  not_found_exit?: number;",
  "  log_dir?: string;",
  "}",
  "",
  `export const PROGRAM_SPECS: Record<string, ProgramSpec> = ${JSON.stringify(guest.programs, null, 2)};`,
  "",
  `export const RESPONSE_SCHEMAS: Record<string, Record<string, FieldSpec>> = ${JSON.stringify(guest.responses, null, 2)};`,
]);
