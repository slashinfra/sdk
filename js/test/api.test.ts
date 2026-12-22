import { expect, it } from "vitest";

import { version } from "../package.json";
import { Slashinfra, SlashinfraError } from "../src/index.js";
import type { SvmData } from "../src/index.js";
import { empty, json, recordingFetch, svmData, step } from "./helpers.js";

const WHOAMI = {
  org: "org_2fH7kLmN9pQrSt",
  org_name: "Acme Inc.",
  email: "jenny@example.com",
  role: "owner",
};

function restore(name: string, value: string | undefined): void {
  if (value === undefined) {
    delete process.env[name];
  } else {
    process.env[name] = value;
  }
}

it("runs the api scenarios", async () => {
  await step(
    "sends the key, API version and user agent to /whoami and parses the answer",
    async () => {
      const recorder = recordingFetch(() => json(WHOAMI));
      const si = new Slashinfra({
        apiKey: "si_key_test.secret",
        baseUrl: "https://api.test/",
        fetch: recorder.fetch,
      });

      const whoami = await si.whoami();

      const request = recorder.requests[0];
      expect(request?.url).toBe("https://api.test/whoami");
      expect(request?.method).toBe("GET");
      expect(request?.headers.get("authorization")).toBe("Bearer si_test");
      expect(request?.headers.get("si-api-version")).toBe("2026-12-10");
      expect(request?.headers.get("user-agent")).toBe(`slashinfra-js/${version}`);
      expect(whoami).toMatchObject({ org: "org_2fH7kLmN9pQrSt", org_name: "Acme Inc." });
    },
  );
  await step("reads SI_API_KEY, SI_BASE_URL and SI_PROJECT from the environment", async () => {
    const previous = {
      key: process.env.SI_API_KEY,
      base: process.env.SI_BASE_URL,
      project: process.env.SI_PROJECT,
    };
    process.env.SI_API_KEY = "si_key_environment.secret";
    process.env.SI_BASE_URL = "https://env.test";
    process.env.SI_PROJECT = "env-project";
    try {
      const recorder = recordingFetch((request) =>
        new URL(request.url).pathname === "/whoami" ? json(WHOAMI) : json(svmData()),
      );
      const si = new Slashinfra({ fetch: recorder.fetch });

      await si.whoami();
      await si.svms.get("build-1");

      expect(recorder.requests[0]?.url).toBe("https://env.test/whoami");
      expect(recorder.requests[0]?.headers.get("authorization")).toBe("Bearer si_test");
      expect(recorder.requests[1]?.url).toBe("https://env.test/svms/build-1?project=env-project");
    } finally {
      restore("SI_API_KEY", previous.key);
      restore("SI_BASE_URL", previous.base);
      restore("SI_PROJECT", previous.project);
    }
  });
  await step("fails at the first request, not at construction, without a key", async () => {
    const previous = process.env.SI_API_KEY;
    delete process.env.SI_API_KEY;
    try {
      let requested = false;
      const si = new Slashinfra({
        baseUrl: "https://api.test",
        fetch: async () => {
          requested = true;
          return json(WHOAMI);
        },
      });

      let caught: unknown;
      try {
        await si.whoami();
      } catch (error) {
        caught = error;
      }

      expect(caught).toBeInstanceOf(SlashinfraError);
      expect(caught).toMatchObject({
        status: 0,
        code: "api_key_missing",
        summary: "No API key was found.",
        fix: "Set SI_API_KEY to a key from https://console.slashinfra.com/keys, or pass the client option.",
        prevent: "Keep the key in a secret store or SI_API_KEY, never in code.",
        docs: "https://slashinfra.com/docs/platform/api-keys",
      });
      expect(requested).toBe(false);
    } finally {
      restore("SI_API_KEY", previous);
    }
  });
  await step("adds the client project to list queries and create bodies", async () => {
    const { fetch, requests } = recordingFetch((request) => {
      if (request.method === "POST") {
        return json({ id: "6f1c0f0e8a" }, 201);
      }
      if (new URL(request.url).pathname === "/svms/6f1c0f0e8a") {
        return json(svmData());
      }
      return json({ svms: [], next_cursor: null });
    });
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      project: "staging",
      baseUrl: "https://api.test",
      fetch,
    });

    const page = [];
    for await (const listed of si.svms.list({ limit: 2 })) {
      page.push(listed);
    }
    const vm = await si.svms.create({ name: "build-1" });

    expect(page).toHaveLength(0);

    expect(vm.id).toBe("6f1c0f0e8a");
    const listUrl = new URL(requests[0]?.url ?? "");
    expect(listUrl.pathname).toBe("/svms");
    expect(listUrl.searchParams.get("project")).toBe("staging");
    expect(listUrl.searchParams.get("limit")).toBe("2");
    expect(await requests[1]?.json()).toEqual({
      name: "build-1",
      project: "staging",
    });
  });
  await step("leaves org-wide projects alone", async () => {
    const { fetch, requests } = recordingFetch(() => json([]));
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      project: "staging",
      baseUrl: "https://api.test",
      fetch,
    });

    await si.projects.list();

    expect(new URL(requests[0]?.url ?? "").search).toBe("");
  });
  await step("reads the new SVM in the project named in the create body", async () => {
    const { fetch, requests } = recordingFetch((request) =>
      request.method === "POST" ? json({ id: "6f1c0f0e8a" }, 201) : json(svmData()),
    );
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch,
    });

    await si.svms.create({ name: "build-1", project: "staging" });

    expect(new URL(requests[1]?.url ?? "").searchParams.get("project")).toBe("staging");
  });
  await step("maps the profile shorthand to profile_id", async () => {
    const { fetch, requests } = recordingFetch((request) =>
      request.method === "POST" ? json({ id: "6f1c0f0e8a" }, 201) : json(svmData()),
    );
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch,
    });

    await si.svms.create({ name: "build-1", profile: "worker" });

    expect(await requests[0]?.json()).toEqual({
      name: "build-1",
      profile_id: "worker",
    });
  });
  await step(
    "converts the fractional-second ttl and reads the full SVM after the create",
    async () => {
      const { fetch, requests } = recordingFetch((request) =>
        request.method === "POST"
          ? json({ id: "6f1c0f0e8a" }, 201)
          : json(svmData({ state: "paused" })),
      );
      const si = new Slashinfra({
        apiKey: "si_key_test.secret",
        baseUrl: "https://api.test",
        fetch,
      });

      const vm = await si.svms.create({ name: "build-1", ttl: 90.001 });

      expect(await requests[0]?.json()).toEqual({
        name: "build-1",
        ttl_s: 91,
      });
      expect(requests[1]?.method).toBe("GET");
      expect(new URL(requests[1]?.url ?? "").pathname).toBe("/svms/6f1c0f0e8a");
      expect(vm.state).toBe("paused");
    },
  );
  await step("sends get_or_create from getOrCreate and retries a 503", async () => {
    let posts = 0;
    const { fetch, requests } = recordingFetch((request) => {
      if (request.method === "POST") {
        posts += 1;
        return posts === 1
          ? json({ error: "busy", code: "unavailable" }, 503)
          : json({ id: "6f1c0f0e8a" }, 201);
      }
      return json(svmData());
    });
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch,
    });

    const vm = await si.svms.getOrCreate({ name: "build-1", profile: "worker" });

    expect(vm.id).toBe("6f1c0f0e8a");
    expect(requests).toHaveLength(3);
    expect(await requests[0]?.json()).toEqual({
      name: "build-1",
      profile_id: "worker",
      get_or_create: true,
    });
    expect(await requests[1]?.json()).toEqual({
      name: "build-1",
      profile_id: "worker",
      get_or_create: true,
    });
  });
  await step("never retries a plain create", async () => {
    const { fetch, requests } = recordingFetch(() =>
      json({ error: "busy", code: "unavailable" }, 503),
    );
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch,
    });

    await expect(si.svms.create({ name: "build-1" })).rejects.toBeInstanceOf(SlashinfraError);

    expect(requests).toHaveLength(1);
    expect(await requests[0]?.json()).toEqual({ name: "build-1" });
  });
  await step("deletes an SVM by its id", async () => {
    const { fetch, requests } = recordingFetch(() => empty(204));
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch,
    });

    await si.svms.delete("6f1c0f0e8a");

    expect(requests[0]?.method).toBe("DELETE");
    expect(new URL(requests[0]?.url ?? "").pathname).toBe("/svms/6f1c0f0e8a");
  });
  await step("walks next_cursor across two pages", async () => {
    const { fetch, requests } = recordingFetch((_request, index) =>
      index === 0
        ? json({
            svms: [svmData({ id: "aaaaaaaaaa", name: "first" })],
            next_cursor: "next-page",
          })
        : json({
            svms: [svmData({ id: "bbbbbbbbbb", name: "second" })],
            next_cursor: null,
          }),
    );
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch,
    });

    const names: (string | null)[] = [];
    for await (const vm of si.svms.list({ limit: 1, label: { team: "core" } })) {
      names.push(vm.name);
    }

    expect(names).toEqual(["first", "second"]);
    expect(requests).toHaveLength(2);
    const second = new URL(requests[1]?.url ?? "");
    expect(second.searchParams.get("cursor")).toBe("next-page");
    expect(second.searchParams.get("label.team")).toBe("core");
  });
  await step("fills path params, encodes query values and parses the answer", async () => {
    const { fetch, requests } = recordingFetch(() => json(svmData({ name: "build one" })));
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch,
    });

    const vm: SvmData = await si.request("GET", "/svms/{ref}", {
      params: { ref: "build one" },
      query: { project: "team a" },
    });

    expect(requests[0]?.url).toBe("https://api.test/svms/build%20one?project=team+a");
    expect(vm.name).toBe("build one");
  });
  await step("sends a JSON body for an operation with one", async () => {
    const { fetch, requests } = recordingFetch(() =>
      json({ id: "proj_6f1c0f0e8a", name: "staging", created_ms: 1 }, 201),
    );
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch,
    });

    await si.request("POST", "/projects", { body: { name: "staging" } });

    expect(requests[0]?.method).toBe("POST");
    expect(requests[0]?.headers.get("content-type")).toBe("application/json");
    expect(await requests[0]?.json()).toEqual({ name: "staging" });
  });
  await step("refuses a non-positive timeout and an invalid retry count", async () => {
    expect(() => new Slashinfra({ apiKey: "si_key_test.secret", timeout: 0 })).toThrow(RangeError);
    expect(() => new Slashinfra({ apiKey: "si_key_test.secret", maxRetries: -1 })).toThrow(
      RangeError,
    );
    expect(() => new Slashinfra({ apiKey: "si_key_test.secret", maxRetries: 1.5 })).toThrow(
      RangeError,
    );
  });
  await step("refuses a path with an unfilled placeholder", async () => {
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch: () => Promise.resolve(json({})),
    });

    expect(() => si.request("GET", "/svms/{ref}")).toThrow(TypeError);
  });
  await step("parses permissions", async () => {
    const { fetch } = recordingFetch(() =>
      json({
        org: "acme",
        permissions: ["svms:read", "svms:exec"],
        key: { id: "key_1", name: "laptop", expires_at: null },
      }),
    );
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch,
    });
    const whoami = await si.keys.whoami();
    expect("permissions" in whoami ? whoami.permissions : []).toEqual(["svms:read", "svms:exec"]);
  });
}, 60_000);
