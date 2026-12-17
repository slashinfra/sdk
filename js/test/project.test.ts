import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import { Slashinfra, type AccessRule, type ProjectClient } from "../src/index.js";
import { empty, json, recordingFetch, svmData } from "./helpers.js";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const SPEC: unknown = JSON.parse(
  readFileSync(new URL("../../spec/api.openapi.json", import.meta.url), "utf8"),
);

const METHODS = new Set(["get", "post", "put", "patch", "delete"]);

interface SpecOperation {
  id: string;
  path: string;
  operation: Record<string, unknown>;
}

function specOperations(): SpecOperation[] {
  const paths = isRecord(SPEC) && isRecord(SPEC.paths) ? SPEC.paths : {};
  const operations: SpecOperation[] = [];
  for (const [path, methods] of Object.entries(paths)) {
    if (!isRecord(methods)) {
      continue;
    }
    for (const [method, operation] of Object.entries(methods)) {
      if (!METHODS.has(method) || !isRecord(operation)) {
        continue;
      }
      const id = operation.operationId;
      if (typeof id === "string") {
        operations.push({ id, path, operation });
      }
    }
  }
  return operations;
}

function componentSchema(ref: unknown): Record<string, unknown> | undefined {
  if (typeof ref !== "string") {
    return undefined;
  }
  const components = isRecord(SPEC) && isRecord(SPEC.components) ? SPEC.components : {};
  const schemas = isRecord(components.schemas) ? components.schemas : {};
  const name = ref.split("/").pop();
  const schema = name === undefined ? undefined : schemas[name];
  return isRecord(schema) ? schema : undefined;
}

function bodyHasProject(operation: Record<string, unknown>): boolean {
  const body = isRecord(operation.requestBody) ? operation.requestBody : {};
  const content = isRecord(body.content) ? body.content : {};
  for (const media of Object.values(content)) {
    if (!isRecord(media)) {
      continue;
    }
    const inline = isRecord(media.schema) ? media.schema : {};
    const resolved = typeof inline.$ref === "string" ? componentSchema(inline.$ref) : inline;
    const properties =
      resolved !== undefined && isRecord(resolved.properties) ? resolved.properties : {};
    if ("project" in properties) {
      return true;
    }
  }
  return false;
}

function queryHasProject(operation: Record<string, unknown>): boolean {
  const parameters = Array.isArray(operation.parameters) ? operation.parameters : [];
  return parameters.some(
    (parameter) => isRecord(parameter) && parameter.in === "query" && parameter.name === "project",
  );
}

function projectScope(operation: SpecOperation): "query" | "body" | "path" | undefined {
  if (operation.path.startsWith("/projects/{ref}/")) {
    return "path";
  }
  if (queryHasProject(operation.operation)) {
    return "query";
  }
  if (bodyHasProject(operation.operation)) {
    return "body";
  }
  return undefined;
}

// Everything under /svms/{ref}/... and svms.update is a method of the SVM
// handle; the rest of the project-scoped operations are methods of the view.
function handleOperation(operation: SpecOperation): boolean {
  return operation.id === "svms.update" || operation.path.startsWith("/svms/{ref}/");
}

const MAPPING: Record<string, (view: ProjectClient) => Promise<unknown>> = {
  "agentSessions.list": (view) => view.agentSessions.list(),
  "commands.exec": (view) => view.commands.exec({ svms: ["build-1"], script: "true" }),
  "commands.readFile": (view) =>
    view.commands.readFile({ svm: "build-1", path: "/home/user/notes.txt" }),
  "commands.startJobs": (view) => view.commands.startJobs({ svms: ["build-1"], script: "true" }),
  "commands.stopJobs": (view) => view.commands.stopJobs({ jobs: [{ svm: "build-1", job: 1 }] }),
  "commands.waitJobs": (view) => view.commands.waitJobs({ jobs: [{ svm: "build-1", job: 1 }] }),
  "commands.writeFiles": (view) =>
    view.commands.writeFiles({ svms: ["build-1"], path: "/home/user/notes.txt", content: "hello" }),
  "databases.backups.create": (view) =>
    view.databases.backups.create("app", { cron: "0 3 * * *", keep: 7 }),
  "databases.backups.list": (view) => view.databases.backups.list("app"),
  "databases.branches.create": (view) => view.databases.branches.create("app", { name: "dev" }),
  "databases.branches.delete": (view) => view.databases.branches.delete("app", "dev"),
  "databases.branches.rotatePassword": (view) =>
    view.databases.branches.rotatePassword("app", "main"),
  "databases.create": (view) => view.databases.create({ name: "app", size: 512 }),
  "databases.delete": (view) => view.databases.delete("app"),
  "databases.get": (view) => view.databases.get("app"),
  "databases.list": (view) => view.databases.list(),
  "profiles.create": (view) => view.profiles.create({ name: "dev" }),
  "profiles.delete": (view) => view.profiles.delete("dev"),
  "profiles.get": (view) => view.profiles.get("dev"),
  "profiles.list": (view) => view.profiles.list(),
  "profiles.update": (view) => view.profiles.update("dev", { concurrency: 2 }),
  "projects.accessRules.get": (view) => view.accessRules.get(),
  "projects.accessRules.set": (view) =>
    view.accessRules.set([{ from: { role: "worker" }, to: {}, permissions: ["svms:read"] }]),
  "secrets.create": (view) => view.secrets.create({ name: "openai", value: "sk-test" }),
  "secrets.delete": (view) => view.secrets.delete("openai"),
  "secrets.list": (view) => view.secrets.list(),
  "secrets.replace": (view) => view.secrets.replace("openai", { value: "sk-new" }),
  "secrets.update": (view) => view.secrets.update("openai", { description: "key" }),
  "snapshots.delete": (view) => view.snapshots.delete("before-upgrade"),
  "snapshots.get": (view) => view.snapshots.get("before-upgrade"),
  "snapshots.list": (view) => view.snapshots.list(),
  "snapshots.update": (view) => view.snapshots.update("before-upgrade", { name: "before-v2" }),
  "svms.create": (view) => view.svms.create({ name: "build-1" }),
  "svms.delete": (view) => view.svms.delete("6f1c0f0e8a"),
  "svms.get": (view) => view.svms.get("build-1"),
  "svms.list": async (view) => {
    const ids: string[] = [];
    for await (const vm of view.svms.list()) {
      ids.push(vm.id);
    }
    return ids;
  },
  "usage.get": (view) => view.usage.get(),
};

function handler(request: Request): Response {
  const path = new URL(request.url).pathname;
  if (path === "/svms" && request.method === "POST") {
    return json({ id: "6f1c0f0e8a", project: "acme" }, 201);
  }
  if (path === "/svms" && request.method === "GET") {
    return json({ svms: [], next_cursor: null });
  }
  if (path === "/svms/build-1" || path === "/svms/6f1c0f0e8a") {
    return json(svmData({ project: "acme" }));
  }
  if (path === "/agent-sessions") {
    return json({ sessions: [] });
  }
  if (path.endsWith("/access-rules")) {
    return json({ rules: [] });
  }
  if (request.method === "DELETE") {
    return empty(204);
  }
  if (path === "/databases" && request.method === "GET") {
    return json([]);
  }
  if (path.endsWith("/backups") && request.method === "GET") {
    return json([]);
  }
  if (path === "/profiles" || path === "/snapshots" || path === "/secrets") {
    return request.method === "GET" ? json([]) : json({}, request.method === "POST" ? 201 : 200);
  }
  return json({});
}

function client() {
  const recorder = recordingFetch(handler);
  const si = new Slashinfra({
    apiKey: "si_key_test.secret",
    project: "default",
    baseUrl: "https://api.test",
    fetch: recorder.fetch,
  });
  return { view: si.project("acme"), requests: recorder.requests };
}

async function carriesProject(request: Request): Promise<boolean> {
  const url = new URL(request.url);
  if (url.searchParams.get("project") === "acme") {
    return true;
  }
  if (url.pathname.startsWith("/projects/acme/")) {
    return true;
  }
  if (request.method === "POST" || request.method === "PUT" || request.method === "PATCH") {
    const body: unknown = await request
      .clone()
      .json()
      .catch(() => null);
    return isRecord(body) && body.project === "acme";
  }
  return false;
}

describe("project view coverage", () => {
  it("maps every project-scoped operation of the client", () => {
    const scoped = specOperations().filter((operation) => projectScope(operation) !== undefined);
    const expected = scoped
      .filter((operation) => !handleOperation(operation))
      .map((operation) => operation.id);

    expect(expected.filter((id) => !(id in MAPPING))).toEqual([]);
    // svms.delete takes an id and no project in the spec, but the view sends its project anyway.
    expect(Object.keys(MAPPING).filter((id) => !expected.includes(id))).toEqual(["svms.delete"]);
  });

  it("sends the view's project on every request", async () => {
    const { view, requests } = client();

    for (const [operationId, call] of Object.entries(MAPPING)) {
      const before = requests.length;
      await call(view);
      expect(requests.length, operationId).toBeGreaterThan(before);
      for (const request of requests.slice(before)) {
        expect(
          await carriesProject(request),
          `${operationId}: ${request.method} ${request.url}`,
        ).toBe(true);
      }
    }
  });

  it("getOrCreate creates in the view's project", async () => {
    const { view, requests } = client();

    const vm = await view.svms.getOrCreate({ name: "build-1" });

    expect(vm.data.project).toBe("acme");
    expect(await requests[0]?.json()).toEqual({
      name: "build-1",
      get_or_create: true,
      project: "acme",
    });
    expect(new URL(requests[1]?.url ?? "").searchParams.get("project")).toBe("acme");
  });

  it("accessRules.set takes the rules array", async () => {
    const { view, requests } = client();
    const rules: AccessRule[] = [
      { from: { role: "orchestrator" }, to: { role: "worker" }, permissions: ["svms:read"] },
    ];

    await view.accessRules.get();
    await view.accessRules.set(rules);

    expect(requests.map((request) => new URL(request.url).pathname)).toEqual([
      "/projects/acme/access-rules",
      "/projects/acme/access-rules",
    ]);
    expect(await requests[1]?.json()).toEqual({ rules });
  });

  it("an Svm from the view sends its project on handle calls", async () => {
    const { view, requests } = client();

    const vm = await view.svms.get("build-1");
    requests.length = 0;
    await vm.ports.list();
    await vm.schedules.list();
    await vm.inbox.get();
    await vm.snapshots.create({ name: "nightly" });
    await vm.update({ labels: { team: "core" } });

    expect(requests).toHaveLength(5);
    for (const request of requests) {
      expect(
        new URL(request.url).searchParams.get("project"),
        `${request.method} ${request.url}`,
      ).toBe("acme");
    }
  });

  it("does not expose organization-wide resources or global catalogs", () => {
    const { view } = client();

    for (const name of [
      "projects",
      "sshKeys",
      "keys",
      "toolsets",
      "self",
      "audit",
      "connections",
      "whoami",
    ]) {
      expect(name in view, name).toBe(false);
    }
    expect("presets" in view.secrets).toBe(false);
  });
});
