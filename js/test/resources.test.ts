import { describe, expect, it } from "vitest";

import { Slashinfra } from "../src/index.js";
import { empty, json, recordingFetch } from "./helpers.js";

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

function shape(request: Request): string {
  return `${request.method} ${new URL(request.url).pathname}`;
}

describe("projects", () => {
  it("calls the five project operations", async () => {
    const { si, requests } = client((request) =>
      request.method === "DELETE" ? empty(204) : json({}),
    );

    await si.projects.list();
    await si.projects.get("staging");
    await si.projects.create({ name: "staging" });
    await si.projects.update("staging", { name: "production" });
    await si.projects.delete("staging");

    expect(requests.map(shape)).toEqual([
      "GET /projects",
      "GET /projects/staging",
      "POST /projects",
      "PATCH /projects/staging",
      "DELETE /projects/staging",
    ]);
  });
});

describe("profiles", () => {
  it("scopes every call to the client project", async () => {
    const { si, requests } = client((request) =>
      request.method === "DELETE" ? empty(204) : json({}),
    );

    await si.profiles.list();
    await si.profiles.get("dev");
    await si.profiles.create({ name: "dev" });
    await si.profiles.update("dev", { concurrency: 2 });
    await si.profiles.delete("dev");

    expect(requests.map(shape)).toEqual([
      "GET /profiles",
      "GET /profiles/dev",
      "POST /profiles",
      "PUT /profiles/dev",
      "DELETE /profiles/dev",
    ]);
    for (const item of requests.filter((candidate) => candidate.method !== "POST")) {
      expect(new URL(item.url).searchParams.get("project")).toBe("staging");
    }
    expect(await requests[2]?.json()).toMatchObject({ name: "dev", project: "staging" });
  });
});

describe("snapshots", () => {
  it("lists, gets, updates and deletes", async () => {
    const { si, requests } = client((request) =>
      request.method === "DELETE" ? empty(204) : json({}),
    );

    await si.snapshots.list();
    await si.snapshots.get("before-upgrade");
    await si.snapshots.update("before-upgrade", { name: "before-v2" });
    await si.snapshots.delete("before-upgrade");

    expect(requests.map(shape)).toEqual([
      "GET /snapshots",
      "GET /snapshots/before-upgrade",
      "PATCH /snapshots/before-upgrade",
      "DELETE /snapshots/before-upgrade",
    ]);
  });
});

describe("secrets", () => {
  it("lists, creates, updates, replaces and deletes", async () => {
    const { si, requests } = client((request) =>
      request.method === "DELETE" ? empty(204) : json({}),
    );

    await si.secrets.list();
    await si.secrets.create({ name: "openai", value: "sk-test" });
    await si.secrets.update("openai", { description: "key" });
    await si.secrets.replace("openai", { value: "sk-new" });
    await si.secrets.delete("openai");

    expect(requests.map(shape)).toEqual([
      "GET /secrets",
      "POST /secrets",
      "PATCH /secrets/openai",
      "PUT /secrets/openai",
      "DELETE /secrets/openai",
    ]);
    expect(await requests[1]?.json()).toMatchObject({ name: "openai", project: "staging" });
  });
});

describe("ssh keys and usage", () => {
  it("calls the SSH key operations", async () => {
    const { si, requests } = client((request) =>
      request.method === "DELETE" ? empty(204) : json({}),
    );

    await si.sshKeys.list();
    await si.sshKeys.create({ public_key: "ssh-ed25519 AAAA" });
    await si.sshKeys.delete("k5x2m8q1z0");

    expect(requests.map(shape)).toEqual([
      "GET /ssh-keys",
      "POST /ssh-keys",
      "DELETE /ssh-keys/k5x2m8q1z0",
    ]);
  });

  it("passes the usage range", async () => {
    const { si, requests } = client(() => json({}));

    await si.usage.get({
      from: "1767225600000",
      to: "1769904000000",
      label: { tenant: "acme", tier: "api" },
    });

    const url = new URL(requests[0]?.url ?? "");
    expect(url.pathname).toBe("/usage");
    expect(url.searchParams.get("from")).toBe("1767225600000");
    expect(url.searchParams.get("to")).toBe("1769904000000");
    expect(url.searchParams.get("project")).toBe("staging");
    expect(url.searchParams.get("label.tenant")).toBe("acme");
    expect(url.searchParams.get("label.tier")).toBe("api");
  });
});

describe("audit actors", () => {
  it("lists the actors of the audit log", async () => {
    const { si, requests } = client(() =>
      json({
        actors: [
          { actor: "user:8Xk2mQ4pLd", kind: "person", name: "Ada Byron" },
          { actor: "operator", kind: "system", name: "SlashInfra" },
        ],
      }),
    );

    const { actors } = await si.audit.actors();

    expect(actors).toEqual([
      { actor: "user:8Xk2mQ4pLd", kind: "person", name: "Ada Byron" },
      { actor: "operator", kind: "system", name: "SlashInfra" },
    ]);
    expect(requests.map(shape)).toEqual(["GET /audit/actors"]);
  });
});

describe("audit list", () => {
  it("passes the resource filter only when given", async () => {
    const { si, requests } = client(() => json({ entries: [], next_cursor: null }));

    await si.audit.list({ resource: "svm" });
    await si.audit.list();

    expect(requests.map(shape)).toEqual(["GET /audit", "GET /audit"]);
    expect(new URL(requests[0]?.url ?? "").searchParams.get("resource")).toBe("svm");
    expect(new URL(requests[1]?.url ?? "").searchParams.has("resource")).toBe(false);
  });
});

describe("sessions", () => {
  it("lists the person's sessions and signs one out", async () => {
    const session = {
      id: "grt_6f1c0f0e8a",
      kind: "cli",
      current: false,
      created_ms: 1767225600000,
      last_used_ms: 1767225600000,
      expires_ms: 1769817600000,
      ip: null,
    };
    const { si, requests } = client((request) =>
      request.method === "DELETE" ? empty(204) : json([session]),
    );

    const listed = await si.sessions.list();
    await si.sessions.delete("grt_6f1c0f0e8a");

    expect(listed).toEqual([session]);
    expect(requests.map(shape)).toEqual(["GET /sessions", "DELETE /sessions/grt_6f1c0f0e8a"]);
  });
});

describe("MCP connections", () => {
  it("lists, saves and deletes the person's connections", async () => {
    const connection = {
      id: "mcp_6f1c0f0e8a",
      client_id: "https://claude.ai/oauth/claude-code-client-metadata",
      client_name: "Claude Code",
      client_host: "claude.ai",
      access: "full",
      projects: ["proj_6f1c0f0e8a"],
      created_ms: 1767225600000,
      last_used_ms: null,
    };
    const { si, requests } = client((request) => {
      if (request.method === "DELETE") {
        return empty(204);
      }
      return request.method === "PUT" ? json(connection) : json([connection]);
    });

    const listed = await si.mcpConnections.list();
    const saved = await si.mcpConnections.save({
      client_id: "https://claude.ai/oauth/claude-code-client-metadata",
      access: "full",
      projects: ["proj_6f1c0f0e8a"],
    });
    await si.mcpConnections.delete("mcp_6f1c0f0e8a");

    expect(listed).toEqual([connection]);
    expect(saved).toEqual(connection);
    expect(requests.map(shape)).toEqual([
      "GET /mcp-connections",
      "PUT /mcp-connections",
      "DELETE /mcp-connections/mcp_6f1c0f0e8a",
    ]);
    expect(await requests[1]?.json()).toEqual({
      client_id: "https://claude.ai/oauth/claude-code-client-metadata",
      access: "full",
      projects: ["proj_6f1c0f0e8a"],
    });
  });
});
