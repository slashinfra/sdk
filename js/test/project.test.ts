import { expect, it } from "vitest";

import { Slashinfra, type AccessRuleSet, type ProjectClient } from "../src/index.js";
import { empty, json, recordingFetch, svmData, step } from "./helpers.js";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

import operations from "../../spec/operations.json" with { type: "json" };

const SHARED = operations.operations;

const MAPPING: Record<string, (view: ProjectClient) => Promise<unknown>> = {
  "agentSessions.list": (view) => view.agentSessions.list(),
  "connections.attach": (view) => view.connections.attach("github", { svms: ["build-1"] }),
  "connections.create": (view) => view.connections.create({ provider: "github" }),
  "connections.delete": (view) => view.connections.delete("github"),
  "connections.detach": (view) => view.connections.detach("github", { labels: { role: "agent" } }),
  "connections.get": (view) => view.connections.get("github"),
  "connections.list": (view) => view.connections.list(),
  "connections.reconnect": (view) => view.connections.reconnect("github"),
  "connections.update": (view) => view.connections.update("github", { name: "work-github" }),
  "connections.repositories": (view) => view.connections.repositories("github"),
  "connections.uses": (view) => view.connections.uses("github"),
  "commands.exec": (view) => view.commands.exec({ svms: ["build-1"], script: "true" }),
  "commands.readFile": (view) =>
    view.commands.readFile({ svm: "build-1", path: "/home/user/notes.txt" }),
  "commands.startJobs": (view) => view.commands.startJobs({ svms: ["build-1"], script: "true" }),
  "commands.stopJobs": (view) => view.commands.stopJobs({ jobs: [{ svm: "build-1", job: 1 }] }),
  "commands.waitJobs": (view) => view.commands.waitJobs({ jobs: [{ svm: "build-1", job: 1 }] }),
  "commands.writeFiles": (view) =>
    view.commands.writeFiles({ svms: ["build-1"], path: "/home/user/notes.txt", content: "hello" }),
  "profiles.create": (view) => view.profiles.create({ name: "dev" }),
  "profiles.delete": (view) => view.profiles.delete("dev"),
  "profiles.get": (view) => view.profiles.get("dev"),
  "profiles.list": (view) => view.profiles.list(),
  "profiles.update": (view) => view.profiles.update("dev", { concurrency: 2 }),
  "projects.accessRules.delete": (view) => view.accessRules.delete("workers"),
  "projects.accessRules.get": (view) => view.accessRules.get(),
  "projects.accessRules.put": (view) =>
    view.accessRules.put("workers", { from: { role: "worker" }, permissions: ["usage:read"] }),
  "projects.accessRules.set": (view) =>
    view.accessRules.set([{ from: { role: "worker" }, to: {}, permissions: ["svms:read"] }]),
  "secrets.create": (view) => view.secrets.create({ name: "openai", value: "sk-test" }),
  "secrets.delete": (view) => view.secrets.delete("openai"),
  "secrets.list": (view) => view.secrets.list(),
  "secrets.replace": (view) => view.secrets.replace("openai", { value: "sk-new" }),
  "secrets.update": (view) => view.secrets.update("openai", { description: "key" }),
  "snapshots.create": (view) => view.snapshots.create({ image: "postgres:17", wait: false }),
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
  "uploads.create": (view) => view.uploads.create({ size_bytes: 5, sha256: "a".repeat(64) }),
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
  if (path.endsWith("/backups") && request.method === "GET") {
    return json([]);
  }
  if (path === "/profiles" || path === "/snapshots" || path === "/secrets" || path === "/uploads") {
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

it("runs the project scenarios", async () => {
  await step("maps every project-scoped operation of the client", async () => {
    const expected = Object.entries(SHARED)
      .filter(([, entry]) => entry.project !== null && !entry.handle)
      .map(([id]) => id);

    expect(expected.filter((id) => !(id in MAPPING))).toEqual([]);
    // svms.delete takes an id and no project in the spec, but the view sends its project anyway.
    expect(Object.keys(MAPPING).filter((id) => !expected.includes(id))).toEqual(["svms.delete"]);
  });
  await step("sends the view's project on every request", async () => {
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
  await step("getOrCreate creates in the view's project", async () => {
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
  await step("accessRules.set takes the rules array", async () => {
    const { view, requests } = client();
    const rules: AccessRuleSet[] = [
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
  await step("an Svm from the view sends its project on handle calls", async () => {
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
  await step("does not expose organization-wide resources or global catalogs", async () => {
    const { view } = client();

    for (const name of ["projects", "sshKeys", "keys", "toolsets", "self", "audit", "whoami"]) {
      expect(name in view, name).toBe(false);
    }
    expect("presets" in view.secrets).toBe(false);
  });
}, 60_000);
