import { readFileSync } from "node:fs";

import { expect, it } from "vitest";

import { Slashinfra } from "../src/index.js";
import { TEST_API_KEY, empty, json, recordingFetch, sse, svmData, text, step } from "./helpers.js";

const SKILL = new URL("../../skills/si-sdk/SKILL.md", import.meta.url);

const SNAPSHOT = {
  id: "0zs0pshr3x",
  project: "proj_6f1c0f0e8a",
  name: "base",
  state: "ready",
  kind: "user",
  error: null,
  source: "6f1c0f0e8a",
  created_ms: 1767225600000,
  expires_ms: null,
  logical_bytes: 0,
  stored_bytes: 0,
  used_by: [],
};

const PORT = {
  port: 3000,
  access: "public",
  url: "https://3000-6f1c0f0e8a.slashinfra.dev/",
};

const EVENTS = [
  { type: "status", state: "working" },
  { type: "text", text: "Answer" },
  { type: "done", session: "s-1", exit_code: 0 },
];
const LINES = EVENTS.map((event) => `${JSON.stringify(event)}\n`);

function stdout(line: string): string {
  return `event: stdout\ndata: ${JSON.stringify(line)}\n\n`;
}

function exit(code = 0): string {
  return `event: exit\ndata: {"code":${code},"timed_out":false}\n\n`;
}

function execText(value: string): Response {
  return sse([stdout(value), exit()]);
}

function sessionRow(name: string): string {
  return JSON.stringify([
    {
      session: "s-1",
      agent: "claude",
      state: "working",
      name,
      cwd: "/home/user/app",
      updated_ms: 1767225600000,
    },
  ]);
}

function nameOf(body: unknown): string {
  if (
    typeof body === "object" &&
    body !== null &&
    "name" in body &&
    typeof body.name === "string"
  ) {
    return body.name;
  }
  return "web";
}

function blocks(): string[] {
  const found: string[] = [];
  for (const match of readFileSync(SKILL, "utf8").matchAll(/```ts\n([\s\S]*?)```/gu)) {
    if (match[1] !== undefined) found.push(match[1]);
  }
  return found;
}

function isRunner(value: unknown): value is (...values: unknown[]) => Promise<unknown> {
  return typeof value === "function";
}

async function runSnippet(body: string, parameters: string, values: unknown[]): Promise<void> {
  const source = `export default async function (${parameters}) {\n${body}\n}`;
  const encoded = Buffer.from(source).toString("base64");
  const loaded: unknown = await import(`data:text/javascript;base64,${encoded}`);
  if (typeof loaded !== "object" || loaded === null || !("default" in loaded)) {
    throw new Error("the snippet module has no default export.");
  }
  const candidate: unknown = loaded.default;
  if (!isRunner(candidate)) {
    throw new Error("the snippet module's default export is not a function.");
  }
  await candidate(...values);
}

function handler(state: { name: string; run: string }) {
  return async (request: Request): Promise<Response> => {
    const url = new URL(request.url);
    if (url.hostname === "api.test") {
      if (request.method === "POST" && url.pathname === "/svms") {
        state.name = nameOf(await request.json());
        return json(svmData({ name: state.name }), 201);
      }
      if (url.pathname === "/svms/6f1c0f0e8a") {
        return json(svmData({ name: state.name }));
      }
      if (url.pathname.endsWith("/snapshots")) {
        return json(SNAPSHOT);
      }
      if (url.pathname.endsWith("/ports/3000")) {
        return json(PORT);
      }
      throw new Error(`unexpected API request ${request.method} ${url.pathname}`);
    }
    const args = url.searchParams.getAll("arg");
    if (url.pathname === "/usr/bin/env" && args[0] === "uname") {
      return execText("Linux web 6.6\n");
    }
    if (url.pathname === "/home/user/app.py") {
      return request.method === "PUT" ? empty(201) : text("print('hi')\n");
    }
    if (url.pathname === "/usr/local/bin/agent") {
      if (args[0] === "run") {
        const index = args.indexOf("--name");
        state.run = args[index + 1] ?? "";
        return sse([stdout(LINES[0] ?? ""), exit()]);
      }
      if (args[0] === "sessions") {
        return execText(sessionRow(state.run));
      }
      if (args[0] === "follow") {
        const start = Number(args[args.indexOf("--from") + 1] ?? 0);
        return sse([...LINES.slice(start).map(stdout), exit()]);
      }
      if (args[0] === "send") {
        return sse([...LINES.map(stdout), exit()]);
      }
    }
    throw new Error(`unexpected SVM request ${request.method} ${url.pathname}`);
  };
}

async function execute(block: string): Promise<{ output: string[]; requests: number }> {
  const state = { name: "web", run: "" };
  const recorder = recordingFetch(handler(state));
  const si = new Slashinfra({
    apiKey: TEST_API_KEY,
    baseUrl: "https://api.test",
    fetch: recorder.fetch,
  });
  const output: string[] = [];
  const fakeConsole = {
    log: (...values: unknown[]) => {
      output.push(values.join(" "));
    },
  };
  await runSnippet(block, "si, console", [si, fakeConsole]);
  return { output, requests: recorder.requests.length };
}

it("runs the skill scenarios", async () => {
  await step("runs the client construction snippet", async () => {
    const snippets = blocks();
    expect(snippets).toHaveLength(6);
    const body = (snippets[0] ?? "").replaceAll(/^import .*$/gmu, "").trim();
    expect(body).toContain("new Slashinfra()");
    await runSnippet(body, "Slashinfra", [Slashinfra]);
  });
  await step("runs the five task snippets in JavaScript", async () => {
    const snippets = blocks().slice(1);
    const expected = [
      "Linux web 6.6\n",
      "print('hi')\n",
      "https://3000-6f1c0f0e8a.slashinfra.dev/",
      "Answer\n0 s-1",
      "0zs0pshr3x web-fork",
    ];
    expect(snippets).toHaveLength(expected.length);
    for (const [index, block] of snippets.entries()) {
      const result = await execute(block);
      expect(result.requests).toBeGreaterThan(0);
      expect(result.output.join("\n")).toBe(expected[index]);
    }
  });
}, 60_000);
