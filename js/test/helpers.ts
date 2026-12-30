import { tmpdir } from "node:os";
import { join } from "node:path";

import { Slashinfra } from "../src/index.js";
import type { Svm, SvmData } from "../src/index.js";

process.env.SI_TEST_SVM_IDENTITY_PATH ??= join(tmpdir(), "slashinfra-no-identity-program");

export function svmData(overrides: Partial<SvmData> = {}): SvmData {
  return {
    id: "6f1c0f0e8a",
    project: "proj_6f1c0f0e8a",
    name: "build-1",
    host: "6f1c0f0e8a.slashinfra.dev",
    state: "running",
    state_changed_ms: 1767225600000,
    generation: 1,
    labels: {},
    image: "default",
    toolsets: [],
    url: "https://6f1c0f0e8a.slashinfra.dev/bin/bash",
    region: "eu",
    compute_mode: "shared",
    memory_mib: 2048,
    cpu_millis: 1000,
    guest_vcpus: 1,
    disk_mib: 51200,
    created_ms: 1767225600000,
    expires_at: null,
    env: {},
    inbox: { enabled: false, allowed_senders: null },
    egress: { filtering: false, allowed_domains: [], blocked: false },
    secret_injections: [],
    readable_secrets: [],
    github: null,
    sleep: { mode: "auto" },
    readiness: null,
    concurrency: 64,
    ...overrides,
  };
}

export function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

export function text(body: string, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(body, {
    status,
    headers: { "content-type": "text/plain; charset=utf-8", ...headers },
  });
}

export function empty(status: number, headers: Record<string, string> = {}): Response {
  return new Response(null, { status, headers });
}

export function sse(
  chunks: (string | Uint8Array)[],
  headers: Record<string, string> = {},
): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(typeof chunk === "string" ? encoder.encode(chunk) : chunk);
      }
      controller.close();
    },
  });
  return new Response(body, {
    status: 200,
    headers: { "content-type": "text/event-stream", ...headers },
  });
}

export const TEST_API_KEY = "si_key_test.secret";
export const TEST_TOKEN = "si_test";

function fakeOAuthResponse(input: RequestInfo | URL, init?: RequestInit): Response | undefined {
  const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
  const url = new URL(rawUrl);
  const method = (init?.method ?? (input instanceof Request ? input.method : "GET")).toUpperCase();
  if (method === "GET" && url.pathname === "/.well-known/oauth-protected-resource") {
    return json({
      resource: url.origin,
      authorization_servers: ["https://auth.test"],
      bearer_methods_supported: ["header"],
    });
  }
  if (url.hostname === "auth.test") {
    if (method === "GET" && url.pathname === "/.well-known/oauth-authorization-server") {
      return json({
        issuer: "https://auth.test",
        token_endpoint: "https://auth.test/oauth2/token",
        revocation_endpoint: "https://auth.test/oauth2/revoke",
        grant_types_supported: ["client_credentials"],
      });
    }
    if (method === "POST" && url.pathname === "/oauth2/token") {
      return json({
        access_token: TEST_TOKEN,
        token_type: "Bearer",
        expires_in: 900,
        scope: "si:owner",
      });
    }
    if (method === "POST" && url.pathname === "/oauth2/revoke") {
      return empty(200);
    }
  }
  return undefined;
}

export function oauthFetch(inner: typeof fetch): typeof fetch {
  return (input, init) => {
    const fake = fakeOAuthResponse(input, init);
    if (fake !== undefined) {
      return Promise.resolve(fake);
    }
    return inner(input, init);
  };
}

export interface Recorder {
  fetch: typeof fetch;
  requests: Request[];
}

export function recordingFetch(
  handler: (request: Request, index: number) => Response | Promise<Response>,
): Recorder {
  const requests: Request[] = [];
  const fetchImpl: typeof fetch = async (input, init) => {
    const fake = fakeOAuthResponse(input, init);
    if (fake !== undefined) {
      return fake;
    }
    const request = new Request(input, init);
    requests.push(request);
    return handler(request, requests.length - 1);
  };
  return { fetch: fetchImpl, requests };
}

export async function createVm(
  handler: (request: Request, index: number) => Response | Promise<Response>,
  options: { apiKey?: string; project?: string } = {},
): Promise<{ si: Slashinfra; vm: Svm; requests: Request[] }> {
  let initial = true;
  const recorder = recordingFetch((request, index) => {
    if (initial && new URL(request.url).pathname === "/svms/build-1" && request.method === "GET") {
      initial = false;
      return json(svmData());
    }
    return handler(request, index);
  });
  const si = new Slashinfra({
    apiKey: options.apiKey ?? TEST_API_KEY,
    baseUrl: "https://api.test",
    ...(options.project === undefined ? {} : { project: options.project }),
    fetch: recorder.fetch,
  });
  const vm = await si.svms.get("build-1");
  recorder.requests.length = 0;
  return { si, vm, requests: recorder.requests };
}

export async function step(name: string, run: () => unknown): Promise<void> {
  try {
    await run();
  } catch (error) {
    throw new Error(`step failed: ${name}`, { cause: error });
  }
}

export function setEnv(name: string, value: string | undefined): void {
  if (value === undefined) {
    delete process.env[name];
  } else {
    process.env[name] = value;
  }
}
