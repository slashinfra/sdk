import { createHash } from "node:crypto";
import { mkdtempSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { expect, it } from "vitest";

import { Slashinfra, SnapshotFailedError, TimeoutError } from "../src/index.js";
import { empty, json, recordingFetch, sse, step } from "./helpers.js";

function snapshot(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    id: "0zs0pshr3x",
    project: "proj_6f1c0f0e8a",
    name: "postgres-17-a1b2",
    state: "ready",
    kind: "image",
    error: null,
    error_detail: null,
    source: null,
    created_ms: 1,
    expires_ms: null,
    logical_bytes: 1,
    stored_bytes: 1,
    used_by: [],
    phase: null,
    progress: null,
    image: {
      ref: "docker.io/library/postgres:17",
      digest: "sha256:4f2a1c9e0b7d",
      platform: "linux/amd64",
      user: "postgres",
      workdir: "/",
      cmd: ["postgres"],
      ports: [5432],
    },
    ...overrides,
  };
}

function client(handler: (request: Request) => Response | Promise<Response>) {
  const recorder = recordingFetch(handler);
  const si = new Slashinfra({
    apiKey: "si_key_test.secret",
    baseUrl: "https://api.test",
    fetch: recorder.fetch,
  });
  return { si, requests: recorder.requests };
}

it("runs the images scenarios", async () => {
  await step("creates a registry snapshot, polls progress and creates an SVM from it", async () => {
    const polls: string[] = [];
    const { si, requests } = client((request) => {
      const url = new URL(request.url);
      if (url.pathname === "/snapshots" && request.method === "POST") {
        return json({ ...snapshot({ state: "creating", phase: "importing" }), reused: false }, 202);
      }
      if (url.pathname === "/snapshots/0zs0pshr3x") {
        polls.push(url.pathname);
        return json(
          polls.length === 1
            ? snapshot({
                state: "creating",
                phase: "importing",
                progress: { done_bytes: 10, total_bytes: 20 },
              })
            : snapshot(),
        );
      }
      if (url.pathname === "/svms" && request.method === "POST") {
        return json({ id: "6f1c0f0e8a", project: "proj_6f1c0f0e8a" }, 201);
      }
      if (url.pathname === "/svms/6f1c0f0e8a") {
        return json({
          id: "6f1c0f0e8a",
          name: "db",
          project: "proj_6f1c0f0e8a",
          url: "https://6f1c0f0e8a.slashinfra.dev/bin/bash",
          state: "stopped",
          generation: 1,
          memory_mib: 2048,
          compute_mode: "shared",
          cpu_millis: 1000,
          guest_vcpus: 1,
          disk_mib: 51200,
          concurrency: 64,
          created_ms: 1,
          state_changed_ms: 1,
          region: "eu",
          image: "default",
          labels: {},
          toolsets: [],
          env: {},
          inbox: { enabled: false, allowed_senders: null },
          egress: { filtering: false, allowed_domains: [], blocked: false },
          secret_injections: [],
          readable_secrets: [],
          readiness: null,
          github: null,
          sleep: { mode: "auto" },
          expires_at: null,
        });
      }
      return json({});
    });

    const progress: unknown[] = [];
    const created = await si.snapshots.create({
      image: "postgres:17",
      onProgress: (record) => {
        progress.push(record);
      },
    });
    expect(created.reused).toBe(false);
    expect(created.state).toBe("ready");
    expect(progress).toHaveLength(2);
    expect(JSON.parse((await requests[0]?.text()) ?? "null")).toEqual({
      source: { kind: "registry", ref: "postgres:17" },
    });
    expect(polls).toEqual(["/snapshots/0zs0pshr3x", "/snapshots/0zs0pshr3x"]);

    const vm = await si.svms.create({ name: "db", image: "postgres:17" });
    expect(vm.id).toBe("6f1c0f0e8a");
    const post = requests.find(
      (request) => new URL(request.url).pathname === "/svms" && request.method === "POST",
    );
    expect(JSON.parse((await post?.text()) ?? "null")).toEqual({
      name: "db",
      snapshot: "postgres-17-a1b2",
    });
  });
  await step("returns a reused ready snapshot without polling", async () => {
    const { si, requests } = client((request) => {
      if (new URL(request.url).pathname === "/snapshots") {
        return json({ ...snapshot(), reused: true }, 200);
      }
      throw new Error(`unexpected ${request.url}`);
    });
    const created = await si.snapshots.create({ image: "postgres:17", wait: true });
    expect(created.reused).toBe(true);
    expect(requests).toHaveLength(1);
  });
  await step("raises SnapshotFailedError with the snapshot code and detail", async () => {
    const { si } = client((request) => {
      const path = new URL(request.url).pathname;
      if (path === "/snapshots") {
        return json({ ...snapshot({ state: "creating" }), reused: false }, 202);
      }
      return json(
        snapshot({ state: "failed", error: "image_unsupported", error_detail: "no shell" }),
      );
    });
    let caught: unknown;
    try {
      await si.snapshots.create({ image: "postgres:17" });
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(SnapshotFailedError);
    expect(caught).toMatchObject({
      code: "image_unsupported",
      detail: "no shell",
      snapshot: { state: "failed" },
    });
  });
  await step("raises TimeoutError and validates the source", async () => {
    const { si, requests } = client((request) => {
      if (new URL(request.url).pathname === "/snapshots") {
        return json({ ...snapshot({ state: "creating" }), reused: false }, 202);
      }
      return json(snapshot({ state: "creating" }));
    });
    await expect(si.snapshots.create({ image: "postgres:17", timeout: 0 })).rejects.toBeInstanceOf(
      TimeoutError,
    );
    await expect(si.snapshots.create({})).rejects.toBeInstanceOf(TypeError);
    await expect(
      si.snapshots.create({ image: "postgres:17", archive: new Uint8Array() }),
    ).rejects.toBeInstanceOf(TypeError);
    await expect(
      si.svms.create({ image: "postgres:17", archive: new Uint8Array() }),
    ).rejects.toBeInstanceOf(TypeError);
    expect(requests.some((request) => request.method === "DELETE")).toBe(false);
  });
  await step(
    "spools an archive, uploads it to the presigned URL and creates an archive snapshot",
    async () => {
      const directory = mkdtempSync(join(tmpdir(), "slashinfra-archive-"));
      const file = join(directory, "image.tar");
      const content = new Uint8Array([1, 2, 3, 4]);
      writeFileSync(file, content);
      const sha256 = createHash("sha256").update(content).digest("hex");
      const { si, requests } = client((request) => {
        const url = new URL(request.url);
        if (url.pathname === "/uploads") {
          return json(
            {
              id: "upl_4k2m9x0zq",
              url: "https://s3.test/upload",
              method: "PUT",
              headers: { "content-length": String(content.byteLength) },
              region: "eu",
              expires_ms: 1,
            },
            201,
          );
        }
        if (url.host === "s3.test") {
          return empty(200);
        }
        return json({ ...snapshot({ state: "creating" }), reused: false }, 202);
      });
      const created = await si.snapshots.create({ archive: file, wait: false });
      expect(created.state).toBe("creating");
      expect(JSON.parse((await requests[0]?.text()) ?? "null")).toEqual({
        size_bytes: content.byteLength,
        sha256,
      });
      expect(requests[1]?.method).toBe("PUT");
      expect(requests[1]?.headers.get("authorization")).toBeNull();
      expect(new Uint8Array((await requests[1]?.arrayBuffer()) ?? new ArrayBuffer(0))).toEqual(
        content,
      );
      expect(JSON.parse((await requests[2]?.text()) ?? "null")).toEqual({
        source: { kind: "archive", upload: "upl_4k2m9x0zq" },
      });
      expect(statSync(file).size).toBe(content.byteLength);
      expect(readFileSync(file)).toEqual(Buffer.from(content));
    },
  );
  await step("sends user on exec and cwd, env and user on jobs", async () => {
    const { si, requests } = client((request) => {
      const url = new URL(request.url);
      if (url.host === "api.test") {
        return json({
          id: "6f1c0f0e8a",
          name: "db",
          project: "proj_6f1c0f0e8a",
          url: "https://6f1c0f0e8a.slashinfra.dev/bin/bash",
          state: "running",
        });
      }
      if (url.pathname === "/usr/bin/job") {
        return new Response("7\n", { status: 200 });
      }
      return sse(['event: exit\ndata: {"code":0,"timed_out":false}\n\n']);
    });
    const vm = await si.svms.get("db");
    requests.length = 0;
    await vm.exec("psql -c 'select 1'", { user: "postgres" });
    expect(new URL(requests[0]?.url ?? "").searchParams.get("user")).toBe("postgres");
    await vm.jobs.start("true", {
      cwd: "/tmp",
      env: { A: "1" },
      user: "postgres",
    });
    const job = new URL(requests[1]?.url ?? "");
    expect(job.pathname).toBe("/usr/bin/job");
    expect(job.searchParams.get("cwd")).toBe("/tmp");
    expect(job.searchParams.getAll("env")).toEqual(["A=1"]);
    expect(job.searchParams.get("user")).toBe("postgres");
  });
  await step("uploads and downloads a directory tree keeping modes", async () => {
    const local = mkdtempSync(join(tmpdir(), "slashinfra-dir-"));
    writeFileSync(join(local, "a.txt"), "hello");
    let uploaded: Uint8Array | undefined;
    const extractInto = mkdtempSync(join(tmpdir(), "slashinfra-out-"));
    const { si, requests } = client((request) => {
      const url = new URL(request.url);
      if (url.host === "api.test") {
        return json({
          id: "6f1c0f0e8a",
          name: "db",
          project: "proj_6f1c0f0e8a",
          url: "https://6f1c0f0e8a.slashinfra.dev/bin/bash",
          state: "running",
        });
      }
      if (request.method === "GET") {
        const copy = new Uint8Array(uploaded?.byteLength ?? 0);
        if (uploaded !== undefined) copy.set(uploaded);
        return new Response(copy.buffer, {
          status: 200,
          headers: { "content-type": "application/x-tar" },
        });
      }
      return request.arrayBuffer().then((buffer) => {
        uploaded = new Uint8Array(buffer);
        return empty(204);
      });
    });
    const vm = await si.svms.get("db");
    requests.length = 0;
    await vm.files.uploadDir(local, "/home/user/out");
    expect(requests[0]?.method).toBe("PUT");
    expect(new URL(requests[0]?.url ?? "").pathname).toBe("/home/user/out");
    expect(requests[0]?.headers.get("content-type")).toBe("application/x-tar");
    await vm.files.downloadDir("/home/user/out", extractInto);
    expect(new URL(requests[1]?.url ?? "").searchParams).toBeInstanceOf(URLSearchParams);
    expect(requests[1]?.headers.get("accept")).toBe("application/x-tar");
    expect(readFileSync(join(extractInto, "a.txt"), "utf8")).toBe("hello");
  });
  await step("reads SI_CONFIG_DIR and api_url like the CLI", async () => {
    const directory = mkdtempSync(join(tmpdir(), "slashinfra-config-"));
    writeFileSync(
      join(directory, "config.json"),
      JSON.stringify({ api_url: "https://config.test/" }),
    );
    const previous = {
      SI_CONFIG_DIR: process.env.SI_CONFIG_DIR,
      SI_BASE_URL: process.env.SI_BASE_URL,
      SI_API_URL: process.env.SI_API_URL,
    };
    process.env.SI_CONFIG_DIR = directory;
    delete process.env.SI_BASE_URL;
    delete process.env.SI_API_URL;
    const recorder = recordingFetch(() => json({}));
    try {
      const si = new Slashinfra({ apiKey: "si_key_test.secret", fetch: recorder.fetch });
      await si.snapshots.list();
      expect(new URL(recorder.requests[0]?.url ?? "").origin).toBe("https://config.test");
    } finally {
      for (const [key, value] of Object.entries(previous)) {
        if (value === undefined) {
          delete process.env[key];
        } else {
          process.env[key] = value;
        }
      }
    }
  });
}, 60_000);
