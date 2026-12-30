import { expect, it } from "vitest";

import { json, empty, svmData, step } from "./helpers.js";
import { createVm } from "./helpers.js";
import { SlashinfraError } from "../src/index.js";

it("runs the svm scenarios", async () => {
  await step("reads the host name from the url for an old and a new SVM", async () => {
    const { vm } = await createVm(() =>
      json(
        svmData({
          host: "quiet-otter-k4m2.slashinfra.dev",
          url: "https://quiet-otter-k4m2.slashinfra.dev/bin/bash",
        }),
      ),
    );

    expect(vm.host).toBe("6f1c0f0e8a.slashinfra.dev");
    expect(vm.url).toBe("https://6f1c0f0e8a.slashinfra.dev");

    await vm.refresh();

    expect(vm.host).toBe("quiet-otter-k4m2.slashinfra.dev");
    expect(vm.url).toBe("https://quiet-otter-k4m2.slashinfra.dev");
  });
  await step("opens, lists, presigns and closes ports with the project in the query", async () => {
    const { vm, requests } = await createVm(
      (request) => {
        const url = new URL(request.url);
        if (url.pathname.endsWith("/ports/3000/url")) {
          return json({
            url: "https://3000-6f1c0f0e8a.slashinfra.dev/?si_access=x",
            expires_at: 1,
          });
        }
        if (url.pathname.endsWith("/ports/3000")) {
          return request.method === "DELETE"
            ? empty(204)
            : json({
                port: 3000,
                access: "public",
                url: "https://3000-6f1c0f0e8a.slashinfra.dev/",
              });
        }
        return json([
          {
            port: 3000,
            access: "public",
            url: "https://3000-6f1c0f0e8a.slashinfra.dev/",
          },
        ]);
      },
      { project: "staging" },
    );

    const opened = await vm.ports.open(3000, { access: "public" });
    const ports = await vm.ports.list();
    const link = await vm.ports.presign(3000, { ttl: 90.001 });
    await vm.ports.close(3000);

    expect(opened).toMatchObject({
      port: 3000,
      access: "public",
      url: "https://3000-6f1c0f0e8a.slashinfra.dev/",
    });
    expect(ports).toHaveLength(1);
    expect(ports[0]?.url).toBe("https://3000-6f1c0f0e8a.slashinfra.dev/");
    expect(link.expires_at).toBe(1);
    expect(requests[0]?.method).toBe("PUT");
    expect(await requests[0]?.json()).toEqual({ access: "public" });
    expect(new URL(requests[0]?.url ?? "").searchParams.get("project")).toBe("proj_6f1c0f0e8a");
    expect(await requests[2]?.json()).toEqual({ ttl_s: 91 });
    expect(requests[3]?.method).toBe("DELETE");
  });
  await step("defaults the access of an opened port to authenticated", async () => {
    const { vm, requests } = await createVm(() =>
      json({
        port: 3000,
        access: "authenticated",
        url: "https://3000-6f1c0f0e8a.slashinfra.dev/?si_access=x",
      }),
    );

    await vm.ports.open(3000);

    expect(await requests[0]?.json()).toEqual({ access: "authenticated" });
  });
  await step(
    "creates a grant through token exchange and returns its url, token and expiry",
    async () => {
      const { vm, requests } = await createVm(() => json({}));
      const before = Date.now();

      const grant = await vm.grants.create({
        methods: ["GET", "POST"],
        paths: ["/home/user/**"],
        args: ["--release"],
        ttl: 900,
      });

      expect(grant.url).toBe("https://6f1c0f0e8a.slashinfra.dev/?si_access=si_test");
      expect(grant.token).toBe("si_test");
      expect(grant.expires_at).toBeGreaterThanOrEqual(before + 900_000);
      expect(requests).toHaveLength(0);
    },
  );
  await step("rejects an invalid ttl before a request", async () => {
    const { vm, requests } = await createVm(() => json({}));

    await expect(
      vm.grants.create({ methods: ["GET"], paths: ["/home/user/**"], ttl: 0 }),
    ).rejects.toBeInstanceOf(RangeError);
    await expect(
      vm.grants.create({ methods: ["GET"], paths: ["/home/user/**"], ttl: 901 }),
    ).rejects.toMatchObject({ code: "invalid_ttl", summary: "A grant lives at most 15 minutes." });
    expect(requests).toHaveLength(0);
  });
  await step("captures a snapshot of the SVM", async () => {
    const snapshot = {
      id: "0zs0pshr3x",
      project: "proj_6f1c0f0e8a",
      name: "before-upgrade",
      state: "creating",
      kind: "user",
      error: null,
      source: "6f1c0f0e8a",
      created_ms: 1,
      expires_ms: null,
      logical_bytes: 0,
      stored_bytes: 0,
      used_by: [],
    };
    const { vm, requests } = await createVm(() => json(snapshot));

    const created = await vm.snapshots.create({ name: "before-upgrade", ttl: 86_400 });

    expect(created.id).toBe("0zs0pshr3x");
    expect(await requests[0]?.json()).toEqual({ name: "before-upgrade", ttl_s: 86400 });
    expect(new URL(requests[0]?.url ?? "").pathname).toBe("/svms/6f1c0f0e8a/snapshots");
  });
  await step("deletes the SVM when an await using block ends", async () => {
    const { vm, requests } = await createVm((request) =>
      request.method === "DELETE" ? empty(204) : json(svmData()),
    );

    {
      await using scoped = vm;
      expect(scoped.id).toBe("6f1c0f0e8a");
    }

    expect(requests.map((request) => request.method)).toEqual(["DELETE"]);
  });
  await step("deletes the SVM when an await using block throws", async () => {
    const { vm, requests } = await createVm((request) =>
      request.method === "DELETE" ? empty(204) : json(svmData()),
    );

    let caught: unknown;
    try {
      await using scoped = vm;
      expect(scoped.id).toBe("6f1c0f0e8a");
      throw new Error("boom");
    } catch (error) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(Error);
    expect(caught instanceof Error ? caught.message : "").toBe("boom");
    expect(requests.map((request) => request.method)).toEqual(["DELETE"]);
  });
  await step("ignores a missing SVM when the block ends", async () => {
    const { vm, requests } = await createVm(() =>
      json({ error: "gone", code: "svm_not_found" }, 404),
    );

    {
      await using scoped = vm;
      expect(scoped.id).toBe("6f1c0f0e8a");
    }

    expect(requests.map((request) => request.method)).toEqual(["DELETE"]);
  });
  await step("propagates a failed delete at the end of the block", async () => {
    const { vm, requests } = await createVm(() => json({ error: "nope", code: "internal" }, 500));

    let caught: unknown;
    try {
      {
        await using scoped = vm;
        expect(scoped.id).toBe("6f1c0f0e8a");
      }
    } catch (error) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(caught).toMatchObject({ status: 500, code: "internal" });
    expect(requests.map((request) => request.method)).toEqual(["DELETE"]);
  });
  await step("forks from this SVM and returns the new handle", async () => {
    const { vm, requests } = await createVm((request) =>
      request.method === "POST"
        ? json({ id: "6f1c0f0e8b" }, 201)
        : json(svmData({ id: "6f1c0f0e8b", name: "build-2" })),
    );

    const forked = await vm.fork({ name: "build-2" });

    expect(forked.id).toBe("6f1c0f0e8b");
    expect(forked.name).toBe("build-2");
    expect(await requests[0]?.json()).toEqual({ name: "build-2", fork_of: "6f1c0f0e8a" });
    expect(new URL(requests[1]?.url ?? "").pathname).toBe("/svms/6f1c0f0e8b");
  });
  await step("refreshes the handle from the API", async () => {
    const { vm, requests } = await createVm(() => json(svmData({ state: "paused" })));

    await vm.refresh();

    expect(vm.state).toBe("paused");
    expect(new URL(requests[0]?.url ?? "").searchParams.get("project")).toBe("proj_6f1c0f0e8a");
  });
  await step("runs stop and then reads the SVM again", async () => {
    const { vm, requests } = await createVm((_request, index) =>
      index === 0
        ? json({ id: "6f1c0f0e8a", state: "running", generation: 2 })
        : json(svmData({ state: "running", generation: 2 })),
    );

    await vm.stop();

    expect(requests[0]?.url).toContain("/svms/6f1c0f0e8a/stop");
    expect(requests[0]?.method).toBe("POST");
    expect(requests[1]?.method).toBe("GET");
    expect(vm.data.generation).toBe(2);
  });
  await step("updates settings with PATCH and deletes with an unscoped DELETE", async () => {
    const { vm, requests } = await createVm((request, index) => {
      if (request.method === "PATCH") {
        return json(svmData({ labels: { team: "core" }, generation: 2 }));
      }
      if (index === 1) {
        return empty(204);
      }
      return json(svmData());
    });

    await vm.update({ labels: { team: "core" } });
    await vm.delete();

    expect(requests[0]?.method).toBe("PATCH");
    expect(await requests[0]?.json()).toEqual({ labels: { team: "core" } });
    expect(vm.data.labels).toEqual({ team: "core" });
    expect(requests[1]?.method).toBe("DELETE");
    expect(new URL(requests[1]?.url ?? "").pathname).toBe("/svms/6f1c0f0e8a");
    expect(new URL(requests[1]?.url ?? "").search).toBe("");
  });
  await step("waits through wait_timeout and updates the handle", async () => {
    const { vm, requests } = await createVm((_request, index) =>
      index === 0
        ? json({ error: "The wait timed out.", code: "wait_timeout" }, 408)
        : json(svmData({ state: "running" })),
    );

    await vm.wait("running");

    expect(requests).toHaveLength(2);
    expect(new URL(requests[0]?.url ?? "").searchParams.get("state")).toBe("running");
    expect(new URL(requests[0]?.url ?? "").searchParams.get("generation")).toBe("1");
    expect(new URL(requests[0]?.url ?? "").searchParams.get("timeout_s")).toBe("30");
    expect(vm.state).toBe("running");
  });
  await step("returns the refreshed handle once the deadline has passed", async () => {
    const { vm, requests } = await createVm(() => json(svmData({ state: "paused" })));

    const waited = await vm.wait("running", { timeout: 0 });

    expect(waited.state).toBe("paused");
    expect(requests).toHaveLength(1);
    expect(new URL(requests[0]?.url ?? "").pathname).toBe("/svms/6f1c0f0e8a");
  });
  await step("returns the refreshed handle when the wait outlives the deadline", async () => {
    const { vm, requests } = await createVm(async (_request, index) => {
      if (index === 0) {
        await new Promise((resolve) => {
          setTimeout(resolve, 50);
        });
        return json({ error: "The wait timed out.", code: "wait_timeout" }, 408);
      }
      return json(svmData({ state: "paused" }));
    });

    const waited = await vm.wait("running", { timeout: 0.01 });

    expect(waited.state).toBe("paused");
    expect(requests).toHaveLength(2);
    expect(new URL(requests[0]?.url ?? "").pathname).toBe("/svms/6f1c0f0e8a/wait");
    expect(new URL(requests[0]?.url ?? "").searchParams.get("timeout_s")).toBe("1");
    expect(new URL(requests[1]?.url ?? "").pathname).toBe("/svms/6f1c0f0e8a");
  });
  await step("lists the activity of the SVM with filters", async () => {
    const activityPage = {
      items: [
        {
          machine: "6f1c0f0e8a",
          at_ms: 1767225600000,
          cpu_millis: 420,
          memory_mib: 1229,
          disk_mib: 3482,
          hosts: [
            {
              name: "api.github.com",
              connections: 12,
              blocked: 3,
              first_ms: 1767225600000,
            },
          ],
          events: [{ type: "wake", reason: "create", at_ms: 1767225600000 }],
          more_hosts: 0,
          more_events: 0,
        },
      ],
      next_cursor: "next-page",
      visible_from_ms: 1767225600000,
    };
    const { vm, requests } = await createVm(() => json(activityPage));

    const result = await vm.activity({
      from: 1767225600000,
      to: 1767229200000,
      limit: 500,
      cursor: "previous-page",
    });

    expect(result).toEqual(activityPage);
    expect(requests[0]?.method).toBe("GET");
    const url = new URL(requests[0]?.url ?? "");
    expect(url.pathname).toBe("/svms/6f1c0f0e8a/activity");
    expect(url.searchParams.get("project")).toBe("proj_6f1c0f0e8a");
    expect(url.searchParams.get("from")).toBe("1767225600000");
    expect(url.searchParams.get("to")).toBe("1767229200000");
    expect(url.searchParams.get("limit")).toBe("500");
    expect(url.searchParams.get("cursor")).toBe("previous-page");
  });
  await step("attaches and detaches connections through the handle", async () => {
    const { vm, requests } = await createVm(() =>
      json({
        ...svmData(),
        ports: [],
        permissions: [],
        connections: [
          { connection: "github", name: "github", provider: "github", status: "active" },
        ],
      }),
    );

    const added = await vm.connections.add("github");
    const removed = await vm.connections.remove("github");
    const attached = await vm.connections.attach("github");
    const detached = await vm.connections.detach("github");

    expect(added.connections?.[0]?.status).toBe("active");
    expect(removed.connections?.[0]?.connection).toBe("github");
    expect(attached.connections?.[0]?.status).toBe("active");
    expect(detached.connections?.[0]?.connection).toBe("github");
    expect(requests.map((request) => `${request.method} ${new URL(request.url).pathname}`)).toEqual(
      [
        "PUT /svms/6f1c0f0e8a/connections/github",
        "DELETE /svms/6f1c0f0e8a/connections/github",
        "PUT /svms/6f1c0f0e8a/connections/github",
        "DELETE /svms/6f1c0f0e8a/connections/github",
      ],
    );
    expect(new URL(requests[0]?.url ?? "").searchParams.get("project")).toBe("proj_6f1c0f0e8a");
  });
  await step("applies a profile and answers what it added", async () => {
    const { vm, requests } = await createVm(() =>
      json({ added: ["connection:github"], changed: [] }),
    );

    expect(await vm.applyProfile("web-team")).toEqual({
      added: ["connection:github"],
      changed: [],
    });
    expect(requests[0]?.method).toBe("POST");
    expect(new URL(requests[0]?.url ?? "").pathname).toBe("/svms/6f1c0f0e8a/apply-profile");
    expect(await requests[0]?.json()).toEqual({ profile: "web-team" });
  });
  await step("sends connections on create and refuses github", async () => {
    const requests: Request[] = [];
    const { recordingFetch } = await import("./helpers.js");
    const recorder = recordingFetch((request) => {
      requests.push(request);
      if (request.method === "POST") {
        return json({ id: "6f1c0f0e8a", name: "api", host: "6f1c0f0e8a.slashinfra.dev" }, 201);
      }
      return json(svmData({ name: "api", connections: [] }));
    });
    const { Slashinfra } = await import("../src/index.js");
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch: recorder.fetch,
    });

    await si.svms.create({ name: "api", connections: ["github", { connection: "linear" }] });

    expect(await requests[0]?.json()).toEqual({
      name: "api",
      connections: ["github", { connection: "linear" }],
    });
    await expect(
      // @ts-expect-error github is removed from svms.create
      si.svms.create({ name: "api", github: "conn_6f1c0f0e8a" }),
    ).rejects.toThrow(TypeError);
  });
}, 60_000);
