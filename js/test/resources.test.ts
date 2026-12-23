import { expect, it } from "vitest";

import { Slashinfra, TimeoutError } from "../src/index.js";
import { empty, json, recordingFetch, step } from "./helpers.js";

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

it("runs the resources scenarios", async () => {
  await step("calls the five project operations", async () => {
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
  await step("scopes every call to the client project", async () => {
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
  await step("lists, gets, updates and deletes", async () => {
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
  await step("lists, creates, updates, replaces and deletes", async () => {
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
  await step("calls the SSH key operations", async () => {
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
  await step("passes the usage range", async () => {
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
  await step("lists the actors of the audit log", async () => {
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
  await step("passes the resource filter only when given", async () => {
    const { si, requests } = client(() => json({ entries: [], next_cursor: null }));

    await si.audit.list({ resource: "svm" });
    await si.audit.list();

    expect(requests.map(shape)).toEqual(["GET /audit", "GET /audit"]);
    expect(new URL(requests[0]?.url ?? "").searchParams.get("resource")).toBe("svm");
    expect(new URL(requests[1]?.url ?? "").searchParams.has("resource")).toBe(false);
  });
  await step("lists the person's sessions and signs one out", async () => {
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
  await step("lists, saves and deletes the person's connections", async () => {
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
  await step(
    "lists, gets, creates, updates, reconnects, uses, finishes and deletes connections",
    async () => {
      const connection = {
        id: "conn_6f1c0f0e8a",
        project: "proj_6f1c0f0e8a",
        name: "github",
        provider: "github",
        account: "acme",
        status: "active",
        created_ms: 1767225600000,
      };
      const detail = {
        ...connection,
        secret_id: "connection:conn_6f1c0f0e8a",
        secret_injections: [],
        env: {},
      };
      const authorization = { id: "conn_6f1c0f0e8a", authorize_url: "https://github.com/login" };
      const provider = {
        id: "github",
        label: "GitHub",
        kind: "github",
        hosts: ["github.com"],
        setup: "github",
      };
      const uses = {
        uses: [{ kind: "svm", id: "6f1c0f0e8a", name: "api" }],
        next_cursor: null,
      };
      const { si, requests } = client((request) => {
        const path = new URL(request.url).pathname;
        if (request.method === "DELETE") {
          return empty(204);
        }
        if (path === "/connection-providers") {
          return json([provider]);
        }
        if (path === "/connections" && request.method === "POST") {
          return json(authorization);
        }
        if (path === "/connections") {
          return json([connection]);
        }
        if (path.endsWith("/finish")) {
          return json(connection);
        }
        if (path.endsWith("/reconnect")) {
          return json(authorization);
        }
        if (path.endsWith("/repositories")) {
          return json({
            repositories: ["api", "web"],
            manage_url: "https://github.com/settings/installations/1",
          });
        }
        if (path.endsWith("/uses")) {
          return json(uses);
        }
        if (path === "/connections/github/attach") {
          return json({
            attached: [{ id: "6f1c0f0e8a", name: "api" }],
            failed: [
              { name: "web", code: "connection_conflict", details: { host: "api.example.com" } },
            ],
            next_cursor: null,
          });
        }
        if (path === "/connections/github/detach") {
          return json({
            detached: [{ id: "6f1c0f0e8a", name: "api" }],
            failed: [],
            next_cursor: null,
          });
        }
        if (path === "/connections/conn_6f1c0f0e8a" && request.method === "GET") {
          return json(detail);
        }
        if (path === "/connections/github" && request.method === "PATCH") {
          return json({ ...connection, name: "work-github" });
        }
        return json({});
      });

      const connections = await si.connections.list({ provider: "github" });
      const providers = await si.connections.providers();
      const created = await si.connections.create({ provider: "github" });
      const got = await si.connections.get("conn_6f1c0f0e8a");
      const updated = await si.connections.update("github", { name: "work-github" });
      const resaved = await si.connections.update("github", { client_secret: "new-secret" });
      const attached = await si.connections.attach("github", { labels: { role: "agent" } });
      const detached = await si.connections.detach("github", { svms: ["api"] });
      const reconnected = await si.connections.reconnect("github");
      const used = await si.connections.uses("github");
      const reached = await si.connections.repositories("github");
      const finished = await si.connections.finish("conn_6f1c0f0e8a", { code: "code-1" });
      const waited = await si.connections.wait("conn_6f1c0f0e8a", 1);
      await si.connections.delete("github");

      expect(connections[0]?.provider).toBe("github");
      expect(providers[0]?.id).toBe("github");
      expect("authorize_url" in created && created.authorize_url).toBe("https://github.com/login");
      expect(got.id).toBe("conn_6f1c0f0e8a");
      expect(updated.name).toBe("work-github");
      expect(resaved.name).toBe("work-github");
      expect(attached.attached[0]?.name).toBe("api");
      expect(attached.failed[0]?.code).toBe("connection_conflict");
      expect(attached.failed[0]?.details).toEqual({ host: "api.example.com" });
      expect(detached.detached[0]?.name).toBe("api");
      expect("authorize_url" in reconnected && reconnected.authorize_url).toBe(
        "https://github.com/login",
      );
      expect(used.uses[0]?.name).toBe("api");
      expect(reached.repositories).toEqual(["api", "web"]);
      expect(finished.id).toBe("conn_6f1c0f0e8a");
      expect(waited.account).toBe("acme");
      expect(requests.map(shape)).toEqual([
        "GET /connections",
        "GET /connection-providers",
        "POST /connections",
        "GET /connections/conn_6f1c0f0e8a",
        "PATCH /connections/github",
        "PATCH /connections/github",
        "POST /connections/github/attach",
        "POST /connections/github/detach",
        "POST /connections/github/reconnect",
        "GET /connections/github/uses",
        "GET /connections/github/repositories",
        "POST /connections/conn_6f1c0f0e8a/finish",
        "GET /connections/conn_6f1c0f0e8a",
        "DELETE /connections/github",
      ]);
      const first = new URL(requests[0]?.url ?? "");
      expect(first.searchParams.get("project")).toBe("staging");
      expect(first.searchParams.get("provider")).toBe("github");
      expect(await requests[2]?.json()).toEqual({ provider: "github", project: "staging" });
      expect(new URL(requests[4]?.url ?? "").searchParams.get("project")).toBe("staging");
      expect(await requests[5]?.json()).toEqual({ client_secret: "new-secret" });
      expect(await requests[6]?.json()).toEqual({ labels: { role: "agent" } });
      expect(new URL(requests[6]?.url ?? "").searchParams.get("project")).toBe("staging");
      expect(await requests[7]?.json()).toEqual({ svms: ["api"] });
      expect(await requests[11]?.json()).toEqual({ code: "code-1" });
    },
  );
  await step(
    "raises TimeoutError from connections.wait when the connection does not finish",
    async () => {
      const recorder = recordingFetch(() =>
        json({ error: "This connection does not exist.", code: "connection_not_found" }, 404),
      );
      const si = new Slashinfra({
        apiKey: "si_key_test.secret",
        baseUrl: "https://api.test",
        fetch: recorder.fetch,
      });

      await expect(si.connections.wait("conn_missing", 0)).rejects.toBeInstanceOf(TimeoutError);
      expect(recorder.requests).toHaveLength(0);
    },
  );
  await step("creates tailscale and pasted-token connections from the contract", async () => {
    const setup = {
      id: "conn_6f1c0f0e8a",
      setup: {
        issuer: "https://api.tailscale.com",
        subject: "connection:conn_6f1c0f0e8a",
        scope: "auth_keys",
        tag: "tag:slashinfra",
        url: "https://login.tailscale.com/a/abc",
      },
    };
    const connection = {
      id: "conn_6f1c0f0e8b",
      provider: "token",
      account: "stripe",
      status: "active",
      created_ms: 1767225600000,
    };
    const recorder = recordingFetch(async (request) => {
      const body: unknown = await request.clone().json();
      const provider =
        typeof body === "object" && body !== null && "provider" in body ? body.provider : undefined;
      return provider === "tailscale" ? json(setup) : json(connection, 201);
    });
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch: recorder.fetch,
    });

    const tailscale = await si.connections.create({ provider: "tailscale", tag: "tag:slashinfra" });
    const token = await si.connections.create({
      provider: "token",
      service: "stripe",
      name: "stripe",
      token: "sk_test",
    });
    const apiKey = await si.connections.create({
      provider: "api_key",
      name: "billing",
      hosts: ["api.example.com"],
      key: "sk_test",
      send_as: { basic: { username: "acme" } },
      env: { BILLING_KEY: "placeholder" },
    });

    expect("setup" in tailscale && tailscale.setup.scope).toBe("auth_keys");
    expect("provider" in token && token.provider).toBe("token");
    expect("provider" in apiKey && apiKey.provider).toBe("token");
    expect(recorder.requests).toHaveLength(3);
    expect(await recorder.requests[2]?.json()).toEqual({
      provider: "api_key",
      name: "billing",
      hosts: ["api.example.com"],
      key: "sk_test",
      send_as: { basic: { username: "acme" } },
      env: { BILLING_KEY: "placeholder" },
    });
  });
  await step("sends profile from_svm, default and connections without github", async () => {
    const { si, requests } = client(() =>
      json({
        id: "prof_6f1c0f0e8a",
        project: "proj_6f1c0f0e8a",
        name: "web-team",
        created_ms: 1,
        updated_ms: 1,
      }),
    );

    await si.profiles.create({
      name: "web-team",
      from_svm: "6f1c0f0e8a",
      default: true,
      connections: ["github", { connection: "linear" }],
    });

    expect(await requests[0]?.json()).toEqual({
      name: "web-team",
      from_svm: "6f1c0f0e8a",
      default: true,
      connections: ["github", { connection: "linear" }],
      project: "staging",
    });
    expect(() =>
      // @ts-expect-error github is removed from profiles
      si.profiles.create({ name: "bad", github: "conn_6f1c0f0e8a" }),
    ).toThrow(TypeError);
  });
}, 60_000);
