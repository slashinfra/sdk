import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import { Slashinfra } from "../src/index.js";
import { createVm, empty, json, recordingFetch, svmData, text } from "./helpers.js";

// operationId -> ["client" | "vm", ...segments from that root]
const MAPPING: Record<string, [string, string[]]> = {
  "agentSessions.delete": ["client", ["agentSessions", "delete"]],
  "agentSessions.list": ["client", ["agentSessions", "list"]],
  "audit.actors": ["client", ["audit", "actors"]],
  "audit.list": ["client", ["audit", "list"]],
  "commands.exec": ["client", ["commands", "exec"]],
  "commands.readFile": ["client", ["commands", "readFile"]],
  "commands.startJobs": ["client", ["commands", "startJobs"]],
  "commands.stopJobs": ["client", ["commands", "stopJobs"]],
  "commands.waitJobs": ["client", ["commands", "waitJobs"]],
  "commands.writeFiles": ["client", ["commands", "writeFiles"]],
  "connections.create": ["client", ["connections", "create"]],
  "connections.delete": ["client", ["connections", "delete"]],
  "connections.get": ["client", ["connections", "get"]],
  "connections.list": ["client", ["connections", "list"]],
  "databases.backups.create": ["client", ["databases", "backups", "create"]],
  "databases.backups.list": ["client", ["databases", "backups", "list"]],
  "databases.branches.create": ["client", ["databases", "branches", "create"]],
  "databases.branches.delete": ["client", ["databases", "branches", "delete"]],
  "databases.branches.rotatePassword": ["client", ["databases", "branches", "rotatePassword"]],
  "databases.create": ["client", ["databases", "create"]],
  "databases.delete": ["client", ["databases", "delete"]],
  "databases.get": ["client", ["databases", "get"]],
  "databases.list": ["client", ["databases", "list"]],
  "keys.whoami": ["client", ["keys", "whoami"]],
  "mcpConnections.delete": ["client", ["mcpConnections", "delete"]],
  "mcpConnections.list": ["client", ["mcpConnections", "list"]],
  "mcpConnections.save": ["client", ["mcpConnections", "save"]],
  "sessions.delete": ["client", ["sessions", "delete"]],
  "sessions.list": ["client", ["sessions", "list"]],
  "profiles.create": ["client", ["profiles", "create"]],
  "profiles.delete": ["client", ["profiles", "delete"]],
  "profiles.get": ["client", ["profiles", "get"]],
  "profiles.list": ["client", ["profiles", "list"]],
  "profiles.update": ["client", ["profiles", "update"]],
  "projects.accessRules.get": ["client", ["projects", "accessRules", "get"]],
  "projects.accessRules.set": ["client", ["projects", "accessRules", "set"]],
  "projects.create": ["client", ["projects", "create"]],
  "projects.delete": ["client", ["projects", "delete"]],
  "projects.get": ["client", ["projects", "get"]],
  "projects.list": ["client", ["projects", "list"]],
  "projects.update": ["client", ["projects", "update"]],
  "secrets.create": ["client", ["secrets", "create"]],
  "secrets.delete": ["client", ["secrets", "delete"]],
  "secrets.list": ["client", ["secrets", "list"]],
  "secrets.presets.list": ["client", ["secrets", "presets", "list"]],
  "secrets.replace": ["client", ["secrets", "replace"]],
  "secrets.update": ["client", ["secrets", "update"]],
  "self.get": ["client", ["self", "get"]],
  "self.messages.ack": ["client", ["self", "messages", "ack"]],
  "self.messages.attachment": ["client", ["self", "messages", "attachment"]],
  "self.messages.get": ["client", ["self", "messages", "get"]],
  "self.messages.list": ["client", ["self", "messages", "list"]],
  "self.messages.raw": ["client", ["self", "messages", "raw"]],
  "self.messages.reply": ["client", ["self", "messages", "reply"]],
  "snapshots.delete": ["client", ["snapshots", "delete"]],
  "snapshots.get": ["client", ["snapshots", "get"]],
  "snapshots.list": ["client", ["snapshots", "list"]],
  "snapshots.update": ["client", ["snapshots", "update"]],
  "sshKeys.create": ["client", ["sshKeys", "create"]],
  "sshKeys.delete": ["client", ["sshKeys", "delete"]],
  "sshKeys.list": ["client", ["sshKeys", "list"]],
  "svms.create": ["client", ["svms", "create"]],
  "svms.delete": ["client", ["svms", "delete"]],
  "svms.get": ["client", ["svms", "get"]],
  "svms.inbox.get": ["vm", ["inbox", "get"]],
  "svms.inbox.set": ["vm", ["inbox", "set"]],
  "svms.inbox.telegram.delete": ["vm", ["inbox", "telegram", "delete"]],
  "svms.inbox.telegram.pair": ["vm", ["inbox", "telegram", "pair"]],
  "svms.inbox.telegram.set": ["vm", ["inbox", "telegram", "set"]],
  "svms.inbox.telegram.users.set": ["vm", ["inbox", "telegram", "users", "set"]],
  "svms.inbox.webhook.rotate": ["vm", ["inbox", "webhook", "rotate"]],
  "svms.list": ["client", ["svms", "list"]],
  "svms.messages.ack": ["vm", ["messages", "ack"]],
  "svms.messages.attachment": ["vm", ["messages", "attachment"]],
  "svms.messages.get": ["vm", ["messages", "get"]],
  "svms.messages.list": ["vm", ["messages", "list"]],
  "svms.messages.raw": ["vm", ["messages", "raw"]],
  "svms.messages.reply": ["vm", ["messages", "reply"]],
  "svms.messages.send": ["vm", ["messages", "send"]],
  "svms.pause": ["vm", ["pause"]],
  "svms.ports.close": ["vm", ["ports", "close"]],
  "svms.ports.list": ["vm", ["ports", "list"]],
  "svms.ports.open": ["vm", ["ports", "open"]],
  "svms.ports.presign": ["vm", ["ports", "presign"]],
  "svms.ports.rotate": ["vm", ["ports", "rotate"]],
  "svms.schedules.create": ["vm", ["schedules", "create"]],
  "svms.schedules.delete": ["vm", ["schedules", "delete"]],
  "svms.schedules.get": ["vm", ["schedules", "get"]],
  "svms.schedules.list": ["vm", ["schedules", "list"]],
  "svms.schedules.run": ["vm", ["schedules", "run"]],
  "svms.schedules.runs.list": ["vm", ["schedules", "runs", "list"]],
  "svms.schedules.update": ["vm", ["schedules", "update"]],
  "svms.sleep.set": ["vm", ["sleep", "set"]],
  "svms.snapshots.create": ["vm", ["snapshots", "create"]],
  "svms.start": ["vm", ["start"]],
  "svms.stop": ["vm", ["stop"]],
  "svms.update": ["vm", ["update"]],
  "svms.wait": ["vm", ["wait"]],
  "toolsets.list": ["client", ["toolsets", "list"]],
  "usage.get": ["client", ["usage", "get"]],
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function specOperationIds(): Set<string> {
  const spec: unknown = JSON.parse(
    readFileSync(new URL("../../spec/api.openapi.json", import.meta.url), "utf8"),
  );
  const ids = new Set<string>();
  const paths = isRecord(spec) && isRecord(spec.paths) ? spec.paths : {};
  for (const methods of Object.values(paths)) {
    if (!isRecord(methods)) {
      continue;
    }
    for (const operation of Object.values(methods)) {
      if (
        isRecord(operation) &&
        typeof operation.operationId === "string" &&
        operation.operationId !== "svms.grants.rotate" &&
        operation.operationId !== "auth.protectedResource" &&
        operation.operationId !== "auth.protectedResourceMcp"
      ) {
        ids.add(operation.operationId);
      }
    }
  }
  return ids;
}

function resolve(root: unknown, segments: string[]): unknown {
  let target: unknown = root;
  for (const segment of segments) {
    if (target === null || (typeof target !== "object" && typeof target !== "function")) {
      return undefined;
    }
    target = Reflect.get(target, segment);
  }
  return target;
}

describe("operation coverage", () => {
  it("maps every spec operationId to a typed method", async () => {
    const recorder = recordingFetch(() => json({}));
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch: recorder.fetch,
    });
    const { vm } = await createVm(() => json({}));
    const roots: Record<string, unknown> = { client: si, vm };

    const mapped = new Set(Object.keys(MAPPING));
    expect([...specOperationIds()].filter((id) => !mapped.has(id))).toEqual([]);
    expect([...mapped].filter((id) => !specOperationIds().has(id))).toEqual([]);

    for (const [operationId, [root, segments]] of Object.entries(MAPPING)) {
      expect(typeof resolve(roots[root], segments), operationId).toBe("function");
    }
  });
});

function shape(request: Request): string {
  return `${request.method} ${new URL(request.url).pathname}`;
}

function client(handler: (request: Request) => Response) {
  const recorder = recordingFetch(handler);
  const si = new Slashinfra({
    apiKey: "si_key_test.secret",
    project: "staging",
    baseUrl: "https://api.test",
    fetch: recorder.fetch,
  });
  return { si, requests: recorder.requests };
}

describe("databases", () => {
  it("calls database, branch and backup operations", async () => {
    const { si, requests } = client((request) => {
      const path = new URL(request.url).pathname;
      if (path.endsWith("/password")) {
        return json({ connection: { user: "postgres" } });
      }
      if (path.endsWith("/branches") && request.method === "POST") {
        return json({ name: "dev" }, 201);
      }
      if (path.endsWith("/backups") && request.method === "POST") {
        return json({ name: "app-backup", cron: "0 3 * * *" }, 201);
      }
      if (path.endsWith("/backups")) {
        return json([{ name: "app-backup" }]);
      }
      if (request.method === "DELETE") {
        return empty(204);
      }
      if (path === "/databases" && request.method === "POST") {
        return json({ name: "app", branches: ["main"] }, 201);
      }
      return json({ name: "app", branches: ["main"] });
    });

    const created = await si.databases.create({ name: "app", size: 512 });
    const branch = await si.databases.branches.create("app", { name: "dev" });
    const backup = await si.databases.backups.create("app", { cron: "0 3 * * *", keep: 7 });
    await si.databases.list();
    await si.databases.get("app");
    const rotated = await si.databases.branches.rotatePassword("app", "main");
    await si.databases.backups.list("app");
    await si.databases.branches.delete("app", "dev");
    await si.databases.delete("app");

    expect(created.name).toBe("app");
    expect(branch.name).toBe("dev");
    expect(backup.cron).toBe("0 3 * * *");
    expect(rotated.connection.user).toBe("postgres");
    expect(requests.map(shape)).toEqual([
      "POST /databases",
      "POST /databases/app/branches",
      "POST /databases/app/backups",
      "GET /databases",
      "GET /databases/app",
      "POST /databases/app/branches/main/password",
      "GET /databases/app/backups",
      "DELETE /databases/app/branches/dev",
      "DELETE /databases/app",
    ]);
    expect(await requests[0]?.json()).toEqual({ name: "app", size: 512, project: "staging" });
    expect(await requests[1]?.json()).toEqual({ name: "dev" });
    expect(await requests[2]?.json()).toEqual({ cron: "0 3 * * *", keep: 7 });
    expect(new URL(requests[3]?.url ?? "").searchParams.get("project")).toBe("staging");
  });
});

describe("connections, sessions, audit, toolsets and keys", () => {
  it("calls each new client operation", async () => {
    const { si, requests } = client((request) => {
      const path = new URL(request.url).pathname;
      if (request.method === "DELETE") {
        return empty(204);
      }
      if (path === "/connections" && request.method === "POST") {
        return json({ id: "conn_1", authorize_url: "https://github.com/login" }, 201);
      }
      if (path === "/connections") {
        return json([{ id: "conn_1", provider: "github" }]);
      }
      if (path.startsWith("/connections/")) {
        return json({ id: "conn_1", provider: "github", secret_injections: [] });
      }
      if (path === "/agent-sessions") {
        return json({ sessions: [] });
      }
      if (path === "/audit") {
        return json({ entries: [], next_cursor: null });
      }
      if (path === "/toolsets") {
        return json({ items: [{ name: "node" }] });
      }
      if (path === "/whoami") {
        return json({ org: "org_1", org_name: "Acme Inc." });
      }
      return json({});
    });

    const pending = await si.connections.create({ provider: "github" });
    const connections = await si.connections.list();
    await si.connections.get("conn_1");
    await si.connections.delete("conn_1");
    await si.agentSessions.list();
    await si.agentSessions.delete("01JCK3AAAAAAAAAAAAAAAAAAAA");
    await si.audit.list({ limit: 2, action: "svm.create" });
    const toolsets = await si.toolsets.list();
    const whoami = await si.keys.whoami();

    expect(pending.authorize_url).toBe("https://github.com/login");
    expect(connections[0]?.provider).toBe("github");
    expect(toolsets.items[0]?.name).toBe("node");
    expect(whoami).toMatchObject({ org_name: "Acme Inc." });
    expect(requests.map(shape)).toEqual([
      "POST /connections",
      "GET /connections",
      "GET /connections/conn_1",
      "DELETE /connections/conn_1",
      "GET /agent-sessions",
      "DELETE /agent-sessions/01JCK3AAAAAAAAAAAAAAAAAAAA",
      "GET /audit",
      "GET /toolsets",
      "GET /whoami",
    ]);
    expect(await requests[0]?.json()).toEqual({ provider: "github" });
    const audit = new URL(requests[6]?.url ?? "");
    expect(audit.searchParams.get("limit")).toBe("2");
    expect(audit.searchParams.get("action")).toBe("svm.create");
  });

  it("calls access rules and secret presets", async () => {
    const { si, requests } = client((request) => {
      const path = new URL(request.url).pathname;
      if (path === "/secret-injection-presets") {
        return json([{ id: "github", service: "GitHub" }]);
      }
      return json({ rules: [{ from: {}, to: {}, permissions: ["svms:read"] }] });
    });

    const got = await si.projects.accessRules.get("staging");
    await si.projects.accessRules.set("staging", {
      rules: [{ from: { role: "worker" }, to: {}, permissions: ["svms:read"] }],
    });
    const presets = await si.secrets.presets.list();

    expect(got.rules[0]?.permissions).toEqual(["svms:read"]);
    expect(presets[0]?.service).toBe("GitHub");
    expect(requests.map(shape)).toEqual([
      "GET /projects/staging/access-rules",
      "PUT /projects/staging/access-rules",
      "GET /secret-injection-presets",
    ]);
    expect(await requests[1]?.json()).toEqual({
      rules: [{ from: { role: "worker" }, to: {}, permissions: ["svms:read"] }],
    });
  });
});

describe("self messages", () => {
  it("lists, gets, acks, downloads and replies", async () => {
    const { si, requests } = client((request) => {
      const path = new URL(request.url).pathname;
      if (path.endsWith("/attachments/0")) {
        return text("PNGdata");
      }
      if (path.endsWith("/raw")) {
        return text("From: sender@example.com");
      }
      if (path.endsWith("/ack") || path.endsWith("/reply")) {
        return empty(204);
      }
      if (path === "/svms/self/messages") {
        return json({ messages: [] });
      }
      if (path === "/svms/self") {
        return json({ id: "6f1c0f0e8a", permissions: [] });
      }
      return json({ id: "01JCK3AAAAAAAAAAAAAAAAAAAA", subject: "Nightly backup" });
    });

    const listed = await si.self.messages.list({ all: true, limit: 5 });
    const message = await si.self.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA");
    await si.self.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA");
    const attachment = await si.self.messages.attachment("01JCK3AAAAAAAAAAAAAAAAAAAA", 0);
    const raw = await si.self.messages.raw("01JCK3AAAAAAAAAAAAAAAAAAAA");
    await si.self.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", { text: "on it" });
    const detail = await si.self.get();

    expect(listed.messages).toEqual([]);
    expect(message.subject).toBe("Nightly backup");
    expect(new TextDecoder().decode(attachment)).toBe("PNGdata");
    expect(new TextDecoder().decode(raw)).toBe("From: sender@example.com");
    expect(detail.id).toBe("6f1c0f0e8a");
    expect(requests.map(shape)).toEqual([
      "GET /svms/self/messages",
      "GET /svms/self/messages/01JCK3AAAAAAAAAAAAAAAAAAAA",
      "POST /svms/self/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/ack",
      "GET /svms/self/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/attachments/0",
      "GET /svms/self/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/raw",
      "POST /svms/self/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/reply",
      "GET /svms/self",
    ]);
    const list = new URL(requests[0]?.url ?? "");
    expect(list.searchParams.get("all")).toBe("true");
    expect(list.searchParams.get("limit")).toBe("5");
    expect(await requests[5]?.json()).toEqual({ text: "on it" });
  });
});

describe("vm messages", () => {
  it("lists, gets, acks, downloads and replies for a ref", async () => {
    const { si, requests } = client((request) => {
      const path = new URL(request.url).pathname;
      if (path === "/svms/web") {
        return json(
          svmData({
            id: "web",
            name: "web",
            host: "web.slashinfra.dev",
            url: "https://web.slashinfra.dev/bin/bash",
          }),
        );
      }
      if (path.endsWith("/attachments/0")) {
        return text("PNGdata");
      }
      if (path.endsWith("/raw")) {
        return text("From: sender@example.com");
      }
      if (path.endsWith("/ack") || path.endsWith("/reply")) {
        return empty(204);
      }
      if (path === "/svms/web/messages") {
        return json({ messages: [] });
      }
      return json({ id: "01JCK3AAAAAAAAAAAAAAAAAAAA", subject: "Nightly backup" });
    });
    const vm = await si.svms.get("web");
    requests.length = 0;

    const listed = await vm.messages.list({ all: true, limit: 5 });
    const message = await vm.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA");
    await vm.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA");
    const attachment = await vm.messages.attachment("01JCK3AAAAAAAAAAAAAAAAAAAA", 0);
    const raw = await vm.messages.raw("01JCK3AAAAAAAAAAAAAAAAAAAA");
    await vm.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", { text: "on it" });

    expect(listed.messages).toEqual([]);
    expect(message.subject).toBe("Nightly backup");
    expect(new TextDecoder().decode(attachment)).toBe("PNGdata");
    expect(new TextDecoder().decode(raw)).toBe("From: sender@example.com");
    expect(requests.map(shape)).toEqual([
      "GET /svms/web/messages",
      "GET /svms/web/messages/01JCK3AAAAAAAAAAAAAAAAAAAA",
      "POST /svms/web/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/ack",
      "GET /svms/web/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/attachments/0",
      "GET /svms/web/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/raw",
      "POST /svms/web/messages/01JCK3AAAAAAAAAAAAAAAAAAAA/reply",
    ]);
    const list = new URL(requests[0]?.url ?? "");
    expect(list.searchParams.get("all")).toBe("true");
    expect(list.searchParams.get("limit")).toBe("5");
    expect(await requests[5]?.json()).toEqual({ text: "on it" });
  });
});

describe("SVM handle resources", () => {
  it("calls schedules, inbox, messages, sleep and port rotation", async () => {
    const { vm, requests } = await createVm((request) => {
      const path = new URL(request.url).pathname;
      if (path.endsWith("/schedules") && request.method === "GET") {
        return json([{ name: "nightly" }]);
      }
      if (path.endsWith("/schedules") && request.method === "POST") {
        return json({ name: "nightly", cron: "0 3 * * *" }, 201);
      }
      if (path.endsWith("/runs")) {
        return json([{ id: "run_1", status: "started" }]);
      }
      if (path.includes("/schedules/") && request.method === "GET") {
        return json({ name: "nightly", cron: "0 3 * * *" });
      }
      if (path.includes("/schedules/") && request.method === "PATCH") {
        return json({ name: "nightly", enabled: false });
      }
      if (path.includes("/schedules/")) {
        return empty(204);
      }
      if (path.endsWith("/inbox/telegram/users")) {
        return json({ connected: false, allowed_users: ["123456789"] });
      }
      if (path.endsWith("/inbox/telegram/pair")) {
        return json({ pair_code: "k3m9q2x7", expires_ms: 1767229200000 });
      }
      if (path.endsWith("/inbox/telegram") && request.method === "PUT") {
        return json({ bot_username: "build_1_bot", pair_code: "k3m9q2x7" });
      }
      if (path.endsWith("/inbox/telegram")) {
        return empty(204);
      }
      if (path.endsWith("/inbox/webhook/rotate")) {
        return json({ webhook_secret: "whsec_test", webhook_url: null });
      }
      if (path.endsWith("/inbox") && request.method === "PUT") {
        return json({ enabled: true, webhook_secret: "whsec_test" });
      }
      if (path.endsWith("/inbox")) {
        return json({ address: "6f1c0f0e8a@slashinfra.dev", enabled: false });
      }
      if (path.endsWith("/messages")) {
        return json({ id: "01JCK3AAAAAAAAAAAAAAAAAAAA" }, 201);
      }
      if (path.endsWith("/sleep")) {
        return json({ mode: "timer", after_s: 1800 });
      }
      if (path.endsWith("/ports/3000/rotate")) {
        return json({ port: 3000, access: "authenticated", url: "https://3000-6f1c0f0e8a.test/" });
      }
      return json({});
    });

    const created = await vm.schedules.create({
      name: "nightly",
      cron: "0 3 * * *",
      action: { type: "command", command: "make backup" },
    });
    await vm.schedules.list();
    await vm.schedules.get("nightly");
    const updated = await vm.schedules.update("nightly", { enabled: false });
    await vm.schedules.run("nightly");
    const runs = await vm.schedules.runs.list("01JCK3AAAAAAAAAAAAAAAAAAAA");
    await vm.schedules.delete("nightly");
    const inbox = await vm.inbox.get();
    const issued = await vm.inbox.set({ enabled: true });
    const connected = await vm.inbox.telegram.set({ bot_token: "123456:ABC" });
    const pair = await vm.inbox.telegram.pair();
    const users = await vm.inbox.telegram.users.set({ allowed_users: ["123456789"] });
    await vm.inbox.telegram.delete();
    await vm.inbox.webhook.rotate();
    const sent = await vm.messages.send({ subject: "deploy", text: "v1 is live" });
    const sleep = await vm.sleep.set({ mode: "timer", after_s: 1800 });
    const preview = await vm.ports.rotate(3000);

    expect(created.name).toBe("nightly");
    expect(updated.enabled).toBe(false);
    expect(runs[0]?.status).toBe("started");
    expect(inbox.address).toBe("6f1c0f0e8a@slashinfra.dev");
    expect(issued.webhook_secret).toBe("whsec_test");
    expect(connected.bot_username).toBe("build_1_bot");
    expect(pair.pair_code).toBe("k3m9q2x7");
    expect(users.allowed_users).toEqual(["123456789"]);
    expect(sent.id).toBe("01JCK3AAAAAAAAAAAAAAAAAAAA");
    expect(sleep).toEqual({ mode: "timer", after_s: 1800 });
    expect(preview.port).toBe(3000);
    expect(requests.map(shape)).toEqual([
      "POST /svms/6f1c0f0e8a/schedules",
      "GET /svms/6f1c0f0e8a/schedules",
      "GET /svms/6f1c0f0e8a/schedules/nightly",
      "PATCH /svms/6f1c0f0e8a/schedules/nightly",
      "POST /svms/6f1c0f0e8a/schedules/nightly/run",
      "GET /svms/6f1c0f0e8a/schedules/01JCK3AAAAAAAAAAAAAAAAAAAA/runs",
      "DELETE /svms/6f1c0f0e8a/schedules/nightly",
      "GET /svms/6f1c0f0e8a/inbox",
      "PUT /svms/6f1c0f0e8a/inbox",
      "PUT /svms/6f1c0f0e8a/inbox/telegram",
      "POST /svms/6f1c0f0e8a/inbox/telegram/pair",
      "PUT /svms/6f1c0f0e8a/inbox/telegram/users",
      "DELETE /svms/6f1c0f0e8a/inbox/telegram",
      "POST /svms/6f1c0f0e8a/inbox/webhook/rotate",
      "POST /svms/6f1c0f0e8a/messages",
      "PUT /svms/6f1c0f0e8a/sleep",
      "POST /svms/6f1c0f0e8a/ports/3000/rotate",
    ]);
    expect(await requests[0]?.json()).toEqual({
      name: "nightly",
      cron: "0 3 * * *",
      action: { type: "command", command: "make backup" },
    });
    expect(await requests[15]?.json()).toEqual({ mode: "timer", after_s: 1800 });
  });
});
