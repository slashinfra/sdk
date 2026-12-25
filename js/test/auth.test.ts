import { chmodSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { expect, it } from "vitest";

import { AuthenticationError, Slashinfra, SlashinfraError } from "../src/index.js";
import { Auth } from "../src/auth.js";
import { json, svmData, text, step, setEnv } from "./helpers.js";

const KEY = "si_key_0123456789abcdefgh.0123456789abcdefghijklmnopqrstuvwxyzABCDEFG";
const CLIENT_ID = "key_0123456789abcdefgh";
const SECRET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFG";
const BASIC = `Basic ${btoa(`${CLIENT_ID}:${SECRET}`)}`;
const ORIGIN = "https://6f1c0f0e8a.slashinfra.dev";

interface Recorded {
  method: string;
  url: string;
  headers: Headers;
  form: URLSearchParams;
}

interface FakeServer {
  fetch: typeof fetch;
  requests: Recorded[];
  tokenRequests: () => Recorded[];
}

function fakeServer(options: { expiresIn?: (grant: string) => number } = {}): FakeServer {
  const requests: Recorded[] = [];
  let apiIssued = 0;
  let machinesIssued = 0;
  let hostIssued = 0;
  let grantIssued = 0;
  const expiresFor = options.expiresIn ?? (() => 900);
  const fetchImpl: typeof fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const method = (init?.method ?? "GET").toUpperCase();
    const headers = new Headers(init?.headers);
    const rawBody = typeof init?.body === "string" ? init.body : "";
    const form = new URLSearchParams(rawBody);
    requests.push({ method, url, headers, form });
    const parsed = new URL(url);
    if (method === "GET" && parsed.pathname === "/.well-known/oauth-protected-resource") {
      return json({
        resource: parsed.origin,
        authorization_servers: ["https://auth.test"],
        bearer_methods_supported: ["header"],
      });
    }
    if (parsed.host === "auth.test") {
      if (method === "GET" && parsed.pathname === "/.well-known/oauth-authorization-server") {
        return json({
          issuer: "https://auth.test",
          token_endpoint: "https://auth.test/oauth2/token",
          revocation_endpoint: "https://auth.test/oauth2/revoke",
        });
      }
      if (method === "POST" && parsed.pathname === "/oauth2/token") {
        const grant = form.get("grant_type") ?? "";
        if (grant === "client_credentials") {
          const resource = form.get("resource");
          if (resource === "https://slashinfra.dev") {
            machinesIssued += 1;
            return json({
              access_token: `machines-${machinesIssued}`,
              token_type: "Bearer",
              expires_in: expiresFor(grant),
            });
          }
          apiIssued += 1;
          return json({
            access_token: `api-${apiIssued}`,
            token_type: "Bearer",
            expires_in: expiresFor(grant),
          });
        }
        if (grant === "urn:ietf:params:oauth:grant-type:token-exchange") {
          if (form.has("authorization_details")) {
            grantIssued += 1;
            return json({
              access_token: `grant-${grantIssued}`,
              token_type: "Bearer",
              issued_token_type: "urn:ietf:params:oauth:token-type:access_token",
              expires_in: expiresFor(grant),
            });
          }
          hostIssued += 1;
          return json({
            access_token: `host-${hostIssued}`,
            token_type: "Bearer",
            issued_token_type: "urn:ietf:params:oauth:token-type:access_token",
            expires_in: expiresFor(grant),
          });
        }
        if (grant === "urn:ietf:params:oauth:grant-type:jwt-bearer") {
          const resource = form.get("resource") ?? "";
          return json({
            access_token: `workload-${new URL(resource).host}`,
            token_type: "Bearer",
            expires_in: expiresFor(grant),
          });
        }
        return json({ error: "unsupported_grant_type" }, 400);
      }
      if (method === "POST" && parsed.pathname === "/oauth2/revoke") {
        return new Response(null, { status: 200 });
      }
      return json({ error: "not_found" }, 404);
    }
    if (parsed.origin === "https://api.test") {
      if (parsed.pathname === "/whoami") {
        return json({
          org: "org_1",
          org_name: "Acme Inc.",
          key_name: "sdk",
          email: null,
          expires_at: "2027-02-21T09:00:00.000Z",
        });
      }
      if (parsed.pathname === "/svms/build-1") {
        return json(svmData());
      }
    }
    if (parsed.origin === ORIGIN && parsed.pathname === "/home/user/notes.txt") {
      return text("hello");
    }
    return json({ error: "not_found" }, 404);
  };
  return {
    fetch: fetchImpl,
    requests,
    tokenRequests: () =>
      requests.filter((request) => new URL(request.url).pathname === "/oauth2/token"),
  };
}

function encodeJwtPart(value: unknown): string {
  return Buffer.from(JSON.stringify(value)).toString("base64url");
}

function jwtWithExp(exp: number): string {
  return `${encodeJwtPart({ alg: "ES256", typ: "at+jwt" })}.${encodeJwtPart({ exp })}.sig`;
}

function tokenFetch(token: () => Response): typeof fetch {
  return (input) => {
    const url = new URL(
      typeof input === "string" ? input : input instanceof URL ? input.href : input.url,
    );
    if (url.pathname === "/.well-known/oauth-protected-resource") {
      return Promise.resolve(
        json({ resource: url.origin, authorization_servers: ["https://auth.test"] }),
      );
    }
    if (url.pathname === "/.well-known/oauth-authorization-server") {
      return Promise.resolve(
        json({
          issuer: "https://auth.test",
          token_endpoint: "https://auth.test/oauth2/token",
          revocation_endpoint: "https://auth.test/oauth2/revoke",
        }),
      );
    }
    if (url.pathname === "/oauth2/token") {
      return Promise.resolve(token());
    }
    return Promise.resolve(
      json({
        org: "org_1",
        org_name: "Acme Inc.",
        key_name: "sdk",
        email: null,
        expires_at: "2027-02-21T09:00:00.000Z",
      }),
    );
  };
}

it("runs the auth scenarios", async () => {
  await step(
    "discovers the authorization server, runs client credentials with Basic auth and renews 60 s before expiry once",
    async () => {
      const realNow = Date.now;
      const base = Date.UTC(2026, 11, 15, 10, 0, 0);
      let now = base;
      Date.now = () => now;
      try {
        const server = fakeServer();
        const si = new Slashinfra({
          apiKey: KEY,
          baseUrl: "https://api.test",
          fetch: server.fetch,
        });

        await si.whoami();

        expect(server.requests[0]).toMatchObject({
          method: "GET",
          url: "https://api.test/.well-known/oauth-protected-resource",
        });
        expect(server.requests[1]).toMatchObject({
          method: "GET",
          url: "https://auth.test/.well-known/oauth-authorization-server",
        });
        const tokenRequest = server.tokenRequests()[0];
        expect(tokenRequest?.url).toBe("https://auth.test/oauth2/token");
        expect(tokenRequest?.headers.get("authorization")).toBe(BASIC);
        expect([...(tokenRequest?.form ?? [])]).toEqual([
          ["grant_type", "client_credentials"],
          ["resource", "https://api.test"],
        ]);
        const apiRequest = server.requests.find(
          (request) => request.url === "https://api.test/whoami",
        );
        expect(apiRequest?.headers.get("authorization")).toBe("Bearer api-1");

        // 61 s before expiry the token is still valid: one client_credentials request.
        now = base + 839_000;
        await si.whoami();
        expect(
          server.tokenRequests().filter((r) => r.form.get("grant_type") === "client_credentials"),
        ).toHaveLength(1);

        // Inside the 60 s margin two concurrent calls share one renewal.
        now = base + 840_001;
        await Promise.all([si.whoami(), si.whoami()]);
        const renewals = server
          .tokenRequests()
          .filter((r) => r.form.get("grant_type") === "client_credentials");
        expect(renewals).toHaveLength(2);
        expect(server.requests.at(-1)?.headers.get("authorization")).toBe("Bearer api-2");
      } finally {
        Date.now = realNow;
      }
    },
  );
  await step("refuses an old si_ key with old_api_key before any request", async () => {
    const server = fakeServer();
    const si = new Slashinfra({
      apiKey: "si_legacykey",
      baseUrl: "https://api.test",
      fetch: server.fetch,
    });

    let caught: unknown;
    try {
      await si.whoami();
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(AuthenticationError);
    expect(caught).toMatchObject({
      code: "old_api_key",
      fix: "Create a new key at https://console.slashinfra.com/keys and set SI_API_KEY to it.",
    });
    expect(server.requests).toHaveLength(0);
  });
  await step("asks once for the machines token and reuses it for machine hosts", async () => {
    const server = fakeServer();
    const si = new Slashinfra({ apiKey: KEY, baseUrl: "https://api.test", fetch: server.fetch });
    const vm = await si.svms.get("build-1");
    const before = server.requests.length;

    expect(await vm.files.read("/home/user/notes.txt")).toBe("hello");
    expect(await vm.files.read("/home/user/notes.txt")).toBe("hello");

    const machines = server
      .tokenRequests()
      .filter((r) => r.form.get("resource") === "https://slashinfra.dev");
    expect(machines).toHaveLength(1);
    const token = machines[0];
    expect(token?.headers.get("authorization")).toBe(BASIC);
    expect([...(token?.form ?? [])]).toEqual([
      ["grant_type", "client_credentials"],
      ["resource", "https://slashinfra.dev"],
    ]);
    const hostRequests = server.requests.slice(before).filter((r) => r.url.startsWith(ORIGIN));
    expect(hostRequests).toHaveLength(2);
    expect(hostRequests.map((r) => r.headers.get("authorization"))).toEqual([
      "Bearer machines-1",
      "Bearer machines-1",
    ]);
  });
  await step(
    "creates a grant by token exchange with exact authorization_details and revokes it at RFC 7009",
    async () => {
      const server = fakeServer();
      const si = new Slashinfra({ apiKey: KEY, baseUrl: "https://api.test", fetch: server.fetch });
      const vm = await si.svms.get("build-1");
      const before = Date.now();

      const grant = await vm.grants.create({
        methods: ["GET", "POST"],
        paths: ["/home/user/**"],
        args: ["--release"],
        ttl: 300,
      });

      expect(new Set(Object.keys(grant))).toEqual(new Set(["expires_at", "token", "url"]));
      expect(grant.url).toBe(`${ORIGIN}/?si_access=grant-1`);
      expect(grant.token).toBe("grant-1");
      expect(grant.expires_at).toBeGreaterThanOrEqual(before + 900_000);
      expect(grant.expires_at).toBeLessThanOrEqual(Date.now() + 900_000);
      const exchanges = server.tokenRequests().filter((r) => r.form.has("authorization_details"));
      const exchange = exchanges.at(-1);
      expect(exchange?.headers.get("authorization")).toBe(BASIC);
      expect([...(exchange?.form ?? [])]).toEqual([
        ["grant_type", "urn:ietf:params:oauth:grant-type:token-exchange"],
        ["subject_token", "api-1"],
        ["subject_token_type", "urn:ietf:params:oauth:token-type:access_token"],
        ["resource", ORIGIN],
        [
          "authorization_details",
          JSON.stringify([
            {
              type: "si_svm",
              locations: [ORIGIN],
              actions: ["GET", "POST"],
              paths: ["/home/user/**"],
              args: ["--release"],
            },
          ]),
        ],
        ["ttl_s", "300"],
      ]);

      const terminalGrant = await vm.grants.terminal({ ttl: 900 });
      const terminalExchange = server.tokenRequests().at(-1);
      expect(JSON.parse(terminalExchange?.form.get("authorization_details") ?? "")).toEqual([
        { type: "si_svm", locations: [ORIGIN], actions: ["GET"], paths: ["/bin/terminal"] },
      ]);
      expect(terminalGrant.token).toBe("grant-2");
      expect(terminalExchange?.form.get("ttl_s")).toBe("900");
      await vm.grants.create({ methods: ["GET"], paths: ["/home/user/**"] });
      expect(server.tokenRequests().at(-1)?.form.has("ttl_s")).toBe(false);

      await vm.grants.revoke(grant);
      const revoke = server.requests.at(-1);
      expect(revoke?.method).toBe("POST");
      expect(revoke?.url).toBe("https://auth.test/oauth2/revoke");
      expect(revoke?.headers.get("authorization")).toBe(BASIC);
      expect([...(revoke?.form ?? [])]).toEqual([
        ["token", "grant-1"],
        ["token_type_hint", "access_token"],
      ]);
    },
  );
  await step("refuses a grant ttl above 900 s with invalid_ttl before any request", async () => {
    const server = fakeServer();
    const si = new Slashinfra({ apiKey: KEY, baseUrl: "https://api.test", fetch: server.fetch });
    const vm = await si.svms.get("build-1");
    const before = server.requests.length;

    let caught: unknown;
    try {
      await vm.grants.create({ methods: ["GET"], paths: ["/home/user/**"], ttl: 901 });
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(caught).toMatchObject({
      code: "invalid_ttl",
      summary: "A grant lives at most 15 minutes.",
    });
    expect(server.requests).toHaveLength(before);
  });
  await step(
    "uses the workload identity program for the JWT bearer grant when inside an SVM",
    async () => {
      const previous = {
        key: process.env.SI_API_KEY,
        path: process.env.SI_TEST_SVM_IDENTITY_PATH,
        log: process.env.SI_TEST_IDENTITY_LOG,
      };
      setEnv("SI_API_KEY", undefined);
      const directory = mkdtempSync(join(tmpdir(), "slashinfra-identity-"));
      const identity = join(directory, "si-identity");
      const log = join(directory, "args.txt");
      writeFileSync(
        identity,
        `#!/bin/sh\nprintf '%s\\n' "$@" > "$SI_TEST_IDENTITY_LOG"\nprintf 'workload-assertion\\n'\n`,
      );
      chmodSync(identity, 0o755);
      setEnv("SI_TEST_SVM_IDENTITY_PATH", identity);
      setEnv("SI_TEST_IDENTITY_LOG", log);
      try {
        const server = fakeServer();
        const si = new Slashinfra({ baseUrl: "https://api.test", fetch: server.fetch });

        await si.whoami();
        const vm = await si.svms.get("build-1");
        expect(await vm.files.read("/home/user/notes.txt")).toBe("hello");

        const jwtRequests = server
          .tokenRequests()
          .filter(
            (r) => r.form.get("grant_type") === "urn:ietf:params:oauth:grant-type:jwt-bearer",
          );
        expect(jwtRequests).toHaveLength(2);
        expect(jwtRequests[0]?.headers.get("authorization")).toBeNull();
        expect([...(jwtRequests[0]?.form ?? [])]).toEqual([
          ["grant_type", "urn:ietf:params:oauth:grant-type:jwt-bearer"],
          ["client_id", "svm"],
          ["assertion", "workload-assertion"],
          ["resource", "https://api.test"],
        ]);
        expect(jwtRequests[1]?.form.get("resource")).toBe("https://slashinfra.dev");
        expect(readFileSync(log, "utf8").trim().split("\n")).toEqual([
          "--audience",
          "https://auth.test/oauth2/token",
        ]);
        const apiRequest = server.requests.find((r) => r.url === "https://api.test/whoami");
        expect(apiRequest?.headers.get("authorization")).toBe("Bearer workload-api.test");
        const hostRequest = server.requests.find((r) => r.url === `${ORIGIN}/home/user/notes.txt`);
        expect(hostRequest?.headers.get("authorization")).toBe("Bearer workload-slashinfra.dev");
      } finally {
        rmSync(directory, { recursive: true, force: true });
        setEnv("SI_API_KEY", previous.key);
        setEnv("SI_TEST_SVM_IDENTITY_PATH", previous.path);
        setEnv("SI_TEST_IDENTITY_LOG", previous.log);
      }
    },
  );
  await step(
    "refuses a narrowed grant under the SVM's own identity instead of returning full control",
    async () => {
      const previous = { key: process.env.SI_API_KEY, path: process.env.SI_TEST_SVM_IDENTITY_PATH };
      setEnv("SI_API_KEY", undefined);
      const directory = mkdtempSync(join(tmpdir(), "slashinfra-identity-"));
      const identity = join(directory, "si-identity");
      writeFileSync(identity, "#!/bin/sh\nprintf 'workload-assertion\\n'\n");
      chmodSync(identity, 0o755);
      setEnv("SI_TEST_SVM_IDENTITY_PATH", identity);
      try {
        const server = fakeServer();
        const si = new Slashinfra({ baseUrl: "https://api.test", fetch: server.fetch });
        const vm = await si.svms.get("build-1");
        const before = server.tokenRequests().length;
        let caught: unknown;
        try {
          await vm.grants.create({ methods: ["GET"], paths: ["/home/user/**"] });
        } catch (error) {
          caught = error;
        }
        expect(caught).toMatchObject({ code: "grant_needs_api_key" });
        expect(server.tokenRequests()).toHaveLength(before);
      } finally {
        rmSync(directory, { recursive: true, force: true });
        setEnv("SI_API_KEY", previous.key);
        setEnv("SI_TEST_SVM_IDENTITY_PATH", previous.path);
      }
    },
  );
  await step("does not resend a stream body and drops the token for the next call", async () => {
    const server = fakeServer();
    let hostCalls = 0;
    const hostAuthorizations: (string | null)[] = [];
    const fetchImpl: typeof fetch = async (input, init) => {
      const url = new URL(
        typeof input === "string" ? input : input instanceof URL ? input.href : input.url,
      );
      if (url.origin === ORIGIN && url.pathname === "/home/user/notes.txt") {
        hostCalls += 1;
        hostAuthorizations.push(new Headers(init?.headers).get("authorization"));
        if (hostCalls === 1) {
          return new Response("expired token (unauthorized)", {
            status: 401,
            headers: {
              "content-type": "text/plain",
              "www-authenticate": 'Bearer error="invalid_token"',
            },
          });
        }
        return new Response(null, { status: 204 });
      }
      return server.fetch(input, init);
    };
    const si = new Slashinfra({
      apiKey: KEY,
      baseUrl: "https://api.test",
      fetch: fetchImpl,
    });
    const vm = await si.svms.get("build-1");
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(new Uint8Array([1, 2, 3]));
        controller.close();
      },
    });

    await expect(vm.files.write("/home/user/notes.txt", stream)).rejects.toMatchObject({
      status: 401,
      code: "unauthorized",
    });
    expect(hostCalls).toBe(1);
    expect(
      server.tokenRequests().filter((r) => r.form.get("resource") === "https://slashinfra.dev"),
    ).toHaveLength(1);

    await vm.files.write("/home/user/notes.txt", "hello");
    expect(hostCalls).toBe(2);
    const machines = server
      .tokenRequests()
      .filter((r) => r.form.get("resource") === "https://slashinfra.dev");
    expect(machines).toHaveLength(2);
    expect(hostAuthorizations).toEqual(["Bearer machines-1", "Bearer machines-2"]);
  });
}, 60_000);

it("runs the auth session scenarios", async () => {
  await step("still retries a string body once with the new token", async () => {
    const server = fakeServer();
    let calls = 0;
    const fetchImpl: typeof fetch = async (input, init) => {
      const url = new URL(
        typeof input === "string" ? input : input instanceof URL ? input.href : input.url,
      );
      if (url.origin === "https://api.test" && url.pathname === "/svms/build-1") {
        calls += 1;
        if (calls === 1) {
          return new Response(JSON.stringify({ error: "expired", code: "unauthorized" }), {
            status: 401,
            headers: {
              "content-type": "application/json",
              "www-authenticate": 'Bearer error="invalid_token"',
            },
          });
        }
        expect(init?.body).toBe(JSON.stringify({ labels: { team: "core" } }));
        expect(new Headers(init?.headers).get("authorization")).toBe("Bearer api-2");
        return json(svmData({ labels: { team: "core" } }));
      }
      return server.fetch(input, init);
    };
    const si = new Slashinfra({
      apiKey: KEY,
      baseUrl: "https://api.test",
      fetch: fetchImpl,
    });
    await expect(
      si.request("PATCH", "/svms/{ref}", {
        params: { ref: "build-1" },
        body: { labels: { team: "core" } },
      }),
    ).resolves.toMatchObject({ id: "6f1c0f0e8a" });
    expect(calls).toBe(2);
    expect(
      server.tokenRequests().filter((r) => r.form.get("grant_type") === "client_credentials"),
    ).toHaveLength(2);
  });
  await step(
    "asks once for a second SVM and keeps the port host on the per-host exchange",
    async () => {
      const server = fakeServer();
      const authorization = new Auth({
        apiKey: KEY,
        baseUrl: "https://api.test",
        fetch: server.fetch,
      });
      const before = server.requests.length;
      expect(await authorization.hostToken(ORIGIN)).toBe("machines-1");
      expect(await authorization.hostToken("https://bbbbbbbbbb.slashinfra.dev")).toBe("machines-1");
      expect(server.tokenRequests()).toHaveLength(1);
      expect(server.tokenRequests()[0]?.form.get("resource")).toBe("https://slashinfra.dev");

      expect(await authorization.hostToken("https://3000-6f1c0f0e8a.slashinfra.dev")).toBe(
        "host-1",
      );
      const last = server.tokenRequests().at(-1);
      expect(last?.form.get("grant_type")).toBe("urn:ietf:params:oauth:grant-type:token-exchange");
      expect(last?.form.get("resource")).toBe("https://3000-6f1c0f0e8a.slashinfra.dev");
      expect(server.requests.slice(before).some((r) => r.url.includes("3000-"))).toBe(false);
    },
  );
  await step("shares one in-flight machines token among twenty parallel callers", async () => {
    const server = fakeServer();
    const authorization = new Auth({
      apiKey: KEY,
      baseUrl: "https://api.test",
      fetch: server.fetch,
    });
    const tokens = await Promise.all(
      Array.from({ length: 20 }, (_item, index) =>
        authorization.hostToken(`https://${String(index).padStart(10, "a")}.slashinfra.dev`),
      ),
    );
    expect(new Set(tokens)).toEqual(new Set(["machines-1"]));
    expect(
      server.tokenRequests().filter((r) => r.form.get("resource") === "https://slashinfra.dev"),
    ).toHaveLength(1);
  });
  await step("refreshes the machines token once after a 401 invalid_token", async () => {
    const server = fakeServer();
    let hostCalls = 0;
    const hostAuthorizations: (string | null)[] = [];
    const fetchImpl: typeof fetch = async (input, init) => {
      const url = new URL(
        typeof input === "string" ? input : input instanceof URL ? input.href : input.url,
      );
      if (url.origin === ORIGIN && url.pathname === "/home/user/notes.txt") {
        hostCalls += 1;
        hostAuthorizations.push(new Headers(init?.headers).get("authorization"));
        if (hostCalls === 1) {
          return new Response(null, {
            status: 401,
            headers: { "www-authenticate": 'Bearer error="invalid_token"' },
          });
        }
      }
      return server.fetch(input, init);
    };
    const si = new Slashinfra({
      apiKey: KEY,
      baseUrl: "https://api.test",
      fetch: fetchImpl,
    });
    const vm = await si.svms.get("build-1");
    expect(await vm.files.read("/home/user/notes.txt")).toBe("hello");
    expect(hostCalls).toBe(2);
    expect(
      server.tokenRequests().filter((r) => r.form.get("resource") === "https://slashinfra.dev"),
    ).toHaveLength(2);
    const hostRequests = server.requests.filter((r) => r.url.startsWith(ORIGIN));
    expect(hostRequests.at(-1)?.headers.get("authorization")).toBe("Bearer machines-2");
  });
  await step(
    "refuses a missing key with api_key_missing and an old key without a dot with old_api_key",
    async () => {
      const previous = {
        key: process.env.SI_API_KEY,
        path: process.env.SI_TEST_SVM_IDENTITY_PATH,
      };
      setEnv("SI_API_KEY", undefined);
      setEnv("SI_TEST_SVM_IDENTITY_PATH", join(tmpdir(), "slashinfra-no-identity-program"));
      try {
        const server = fakeServer();
        const si = new Slashinfra({ baseUrl: "https://api.test", fetch: server.fetch });
        await expect(si.whoami()).rejects.toMatchObject({ code: "api_key_missing" });
        expect(server.requests).toHaveLength(0);

        const old = new Slashinfra({
          apiKey: "si_old",
          baseUrl: "https://api.test",
          fetch: server.fetch,
        });
        await expect(old.whoami()).rejects.toMatchObject({ code: "old_api_key" });
        const empty = new Slashinfra({
          apiKey: "si_key_empty.",
          baseUrl: "https://api.test",
          fetch: server.fetch,
        });
        await expect(empty.whoami()).rejects.toMatchObject({ code: "old_api_key" });
        expect(server.requests).toHaveLength(0);
      } finally {
        setEnv("SI_API_KEY", previous.key);
        setEnv("SI_TEST_SVM_IDENTITY_PATH", previous.path);
      }
    },
  );
  await step("maps token errors and malformed token answers", async () => {
    const failing = new Slashinfra({
      apiKey: KEY,
      baseUrl: "https://api.test",
      fetch: tokenFetch(() =>
        json({ error: "invalid_client", error_description: "bad secret" }, 401),
      ),
    });
    await expect(failing.whoami()).rejects.toMatchObject({
      code: "invalid_client",
      summary: "bad secret",
      status: 401,
    });

    const notJson = new Slashinfra({
      apiKey: KEY,
      baseUrl: "https://api.test",
      fetch: tokenFetch(() => new Response("not json", { status: 200 })),
    });
    await expect(notJson.whoami()).rejects.toMatchObject({ code: "invalid_response" });

    const noToken = new Slashinfra({
      apiKey: KEY,
      baseUrl: "https://api.test",
      fetch: tokenFetch(() => json({ token_type: "Bearer", expires_in: 900 })),
    });
    await expect(noToken.whoami()).rejects.toMatchObject({ code: "invalid_response" });

    const noExpiry = new Slashinfra({
      apiKey: KEY,
      baseUrl: "https://api.test",
      fetch: tokenFetch(() => json({ access_token: "opaque-token", token_type: "Bearer" })),
    });
    await expect(noExpiry.whoami()).rejects.toMatchObject({ code: "invalid_response" });
  });
  await step("reads the expiry of a JWT answer when expires_in is absent", async () => {
    const token = jwtWithExp(Math.floor(Date.now() / 1000) + 3600);
    const si = new Slashinfra({
      apiKey: KEY,
      baseUrl: "https://api.test",
      fetch: tokenFetch(() => json({ access_token: token, token_type: "Bearer" })),
    });
    await expect(si.whoami()).resolves.toMatchObject({ org: "org_1" });
  });
  await step("refuses malformed discovery documents", async () => {
    const missingServer = new Slashinfra({
      apiKey: KEY,
      baseUrl: "https://api.test",
      fetch: async () => json({ resource: "https://api.test", authorization_servers: [] }),
    });
    await expect(missingServer.whoami()).rejects.toMatchObject({ code: "invalid_response" });

    const missingEndpoint = new Slashinfra({
      apiKey: KEY,
      baseUrl: "https://api.test",
      fetch: async (input) => {
        const url = new URL(
          typeof input === "string" ? input : input instanceof URL ? input.href : input.url,
        );
        return url.pathname === "/.well-known/oauth-protected-resource"
          ? json({ resource: url.origin, authorization_servers: ["https://auth.test"] })
          : json({ issuer: "https://auth.test" });
      },
    });
    await expect(missingEndpoint.whoami()).rejects.toMatchObject({ code: "invalid_response" });

    const badDiscovery = new Slashinfra({
      apiKey: KEY,
      baseUrl: "https://api.test",
      fetch: async () => new Response("<html>", { status: 200 }),
    });
    await expect(badDiscovery.whoami()).rejects.toMatchObject({ code: "invalid_response" });

    const failedDiscovery = new Slashinfra({
      apiKey: KEY,
      baseUrl: "https://api.test",
      fetch: async () => json({ error: "server_error" }, 500),
    });
    await expect(failedDiscovery.whoami()).rejects.toMatchObject({
      code: "server_error",
      status: 500,
    });
  });
  await step(
    "reports a failing identity program and refuses a missing revocation endpoint",
    async () => {
      const previous = {
        key: process.env.SI_API_KEY,
        path: process.env.SI_TEST_SVM_IDENTITY_PATH,
      };
      setEnv("SI_API_KEY", undefined);
      const directory = mkdtempSync(join(tmpdir(), "slashinfra-identity-fail-"));
      const identity = join(directory, "si-identity");
      writeFileSync(identity, "#!/bin/sh\necho broken >&2\nexit 1\n");
      chmodSync(identity, 0o755);
      setEnv("SI_TEST_SVM_IDENTITY_PATH", identity);
      try {
        const failing = new Slashinfra({
          baseUrl: "https://api.test",
          fetch: tokenFetch(() => json({})),
        });
        await expect(failing.whoami()).rejects.toMatchObject({ code: "identity_unavailable" });
      } finally {
        rmSync(directory, { recursive: true, force: true });
        setEnv("SI_API_KEY", previous.key);
        setEnv("SI_TEST_SVM_IDENTITY_PATH", previous.path);
      }

      const noRevocation = new Slashinfra({
        apiKey: KEY,
        baseUrl: "https://api.test",
        fetch: async (input) => {
          const url = new URL(
            typeof input === "string" ? input : input instanceof URL ? input.href : input.url,
          );
          if (url.pathname === "/.well-known/oauth-protected-resource") {
            return json({ resource: url.origin, authorization_servers: ["https://auth.test"] });
          }
          if (url.pathname === "/.well-known/oauth-authorization-server") {
            return json({
              issuer: "https://auth.test",
              token_endpoint: "https://auth.test/oauth2/token",
            });
          }
          if (url.pathname === "/oauth2/token") {
            return json({ access_token: "api-1", token_type: "Bearer", expires_in: 900 });
          }
          return json(svmData());
        },
      });
      const vm = await noRevocation.svms.get("build-1");
      await expect(
        vm.grants.revoke({ url: `${ORIGIN}/?si_access=token`, token: "token", expires_at: 1 }),
      ).rejects.toMatchObject({
        code: "invalid_response",
      });
    },
  );
}, 60_000);
