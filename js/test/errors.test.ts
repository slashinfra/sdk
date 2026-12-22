import { expect, it } from "vitest";

import {
  ConflictError,
  ConnectionFailedError,
  NotFoundError,
  PermissionDeniedError,
  PreconditionFailedError,
  RateLimitError,
  SlashinfraError,
  AuthenticationError,
  Slashinfra,
} from "../src/index.js";
import { createVm, empty, json, recordingFetch, sse, svmData, text, step } from "./helpers.js";

function busies(): Response {
  return text("no capacity", 503, { "x-si-error": "no_capacity", "retry-after": "0" });
}

async function createClient(
  handler: (request: Request, index: number) => Response | Promise<Response>,
) {
  const recorder = recordingFetch(handler);
  const si = new Slashinfra({
    apiKey: "si_key_test.secret",
    baseUrl: "https://api.test",
    fetch: recorder.fetch,
  });
  return { si, requests: recorder.requests };
}

it("runs the errors scenarios", async () => {
  await step("maps API {error, code} bodies to the subclass of the status", async () => {
    const { fetch } = recordingFetch(() =>
      json({ error: "This SVM does not exist.", code: "svm_not_found" }, 404),
    );
    const si = new Slashinfra({ apiKey: "si_key_test.secret", baseUrl: "https://api.test", fetch });

    let caught: unknown;
    try {
      await si.svms.get("missing");
    } catch (error) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(NotFoundError);
    expect(caught).toMatchObject({
      status: 404,
      code: "svm_not_found",
      summary: "This SVM does not exist.",
      fix: undefined,
      prevent: undefined,
      docs: "https://slashinfra.com/docs/reference/errors#svm_not_found",
      field: undefined,
      requestId: undefined,
      retryAfter: undefined,
    });
    expect(caught).not.toHaveProperty("next");
  });
  await step("raises unexpected_redirect without following the answer", async () => {
    const { fetch, requests } = recordingFetch(
      () =>
        new Response("<html>login</html>", {
          status: 302,
          headers: {
            "content-type": "text/html",
            location: "https://login.example.com/sso?next=/svms",
          },
        }),
    );
    const si = new Slashinfra({ apiKey: "si_key_test.secret", baseUrl: "https://api.test", fetch });

    let caught: unknown;
    try {
      await si.whoami();
    } catch (error) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(caught).toMatchObject({
      status: 302,
      code: "unexpected_redirect",
      summary: "The API answered with a redirect to https://login.example.com.",
      fix: "Check SI_BASE_URL: an access gate or another server answered instead of the SlashInfra API.",
      prevent: undefined,
      docs: "https://slashinfra.com/docs/reference/sdks",
    });
    expect(requests).toHaveLength(1);
  });
  await step("names no address when a redirect has no Location", async () => {
    const { fetch } = recordingFetch(() => new Response("<html>login</html>", { status: 302 }));
    const si = new Slashinfra({ apiKey: "si_key_test.secret", baseUrl: "https://api.test", fetch });

    let caught: unknown;
    try {
      await si.whoami();
    } catch (error) {
      caught = error;
    }

    expect(caught).toMatchObject({
      status: 302,
      code: "unexpected_redirect",
      summary: "The API answered with a redirect (HTTP 302) to no valid address.",
    });
  });
  await step("caps the body text of an error at 200 characters", async () => {
    const { fetch } = recordingFetch(() => text("x".repeat(300), 500));
    const si = new Slashinfra({ apiKey: "si_key_test.secret", baseUrl: "https://api.test", fetch });

    let caught: unknown;
    try {
      await si.whoami();
    } catch (error) {
      caught = error;
    }

    expect(caught).toMatchObject({ summary: "x".repeat(200) });
  });
  await step("carries fix only from the error body", async () => {
    const withFix = recordingFetch(() =>
      json(
        {
          error: "This SVM does not exist.",
          code: "svm_not_found",
          fix: "List the SVMs with si.svms.list.",
        },
        404,
      ),
    );
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch: withFix.fetch,
    });

    let caught: unknown;
    try {
      await si.svms.get("missing");
    } catch (error) {
      caught = error;
    }
    expect(caught).toMatchObject({ fix: "List the SVMs with si.svms.list." });

    const withoutFix = recordingFetch(() =>
      json({ error: "This SVM does not exist.", code: "svm_not_found" }, 404),
    );
    const plain = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch: withoutFix.fetch,
    });

    let bare: unknown;
    try {
      await plain.svms.get("missing");
    } catch (error) {
      bare = error;
    }
    expect(bare).toMatchObject({ fix: undefined });
  });
  await step("maps the SVM host text error through x-si-error", async () => {
    const { vm } = await createVm(() =>
      text("svm: /home/user/nope: No such file or directory (not_found)\n", 404, {
        "x-si-error": "not_found",
      }),
    );

    let caught: unknown;
    try {
      await vm.files.read("/home/user/nope");
    } catch (error) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(NotFoundError);
    expect(caught).toMatchObject({
      status: 404,
      code: "not_found",
      summary: "svm: /home/user/nope: No such file or directory",
    });
  });
  await step("maps each status to the class a caller branches on", async () => {
    const cases: [number, string, unknown][] = [
      [401, "unauthorized", AuthenticationError],
      [403, "forbidden", PermissionDeniedError],
      [404, "not_found", NotFoundError],
      [409, "is_a_directory", ConflictError],
      [412, "precondition_failed", PreconditionFailedError],
      [429, "too_many_requests", RateLimitError],
    ];
    for (const [status, code, type] of cases) {
      const { fetch } = recordingFetch(() => json({ error: code, code }, status));
      const si = new Slashinfra({
        apiKey: "si_key_test.secret",
        baseUrl: "https://api.test",
        fetch,
      });
      let caught: unknown;
      try {
        await si.whoami();
      } catch (error) {
        caught = error;
      }
      expect(caught).toBeInstanceOf(type);
      expect(caught).toMatchObject({ status, code });
    }
  });
  await step("turns a network failure into ConnectionFailedError after the retries", async () => {
    let calls = 0;
    const { fetch } = recordingFetch(() => {
      calls += 1;
      throw new TypeError("fetch failed");
    });
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch,
      maxRetries: 0,
    });

    let caught: unknown;
    try {
      await si.whoami();
    } catch (error) {
      caught = error;
    }

    expect(calls).toBe(1);
    expect(caught).toBeInstanceOf(ConnectionFailedError);
    expect(caught).toMatchObject({
      status: 0,
      code: "network_error",
      summary: "The API could not be reached: fetch failed.",
      fix: "Check the network and any proxy, then retry.",
      prevent: "Raise the client's retry limit for unstable networks.",
      docs: "https://slashinfra.com/docs/reference/sdks#retries-and-timeouts",
    });
  });
  await step("renders fix, prevent and docs in the message", async () => {
    const { fetch } = recordingFetch(() =>
      json(
        {
          error: "The name is taken.",
          code: "name_taken",
          fix: "Pick another name, or get the SVM that has it.",
          prevent: "Use getOrCreate when the name may already exist.",
          docs: "https://slashinfra.com/docs/platform/vms",
        },
        409,
      ),
    );
    const si = new Slashinfra({ apiKey: "si_key_test.secret", baseUrl: "https://api.test", fetch });

    let caught: unknown;
    try {
      await si.whoami();
    } catch (error) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(ConflictError);
    expect(caught).toMatchObject({
      message:
        "The name is taken. (name_taken)\n" +
        "  fix: Pick another name, or get the SVM that has it.\n" +
        "  prevent: Use getOrCreate when the name may already exist.\n" +
        "  docs: https://slashinfra.com/docs/platform/vms",
    });
  });
  await step("renders only the fallback docs line when the body has only a code", async () => {
    const { fetch } = recordingFetch(() => json({ error: "Nope.", code: "some_code" }, 400));
    const si = new Slashinfra({ apiKey: "si_key_test.secret", baseUrl: "https://api.test", fetch });

    let caught: unknown;
    try {
      await si.whoami();
    } catch (error) {
      caught = error;
    }

    expect(caught).toMatchObject({
      message: "Nope. (some_code)\n  docs: https://slashinfra.com/docs/reference/errors#some_code",
    });
  });
  await step("renders field and ref", async () => {
    const { fetch } = recordingFetch(() =>
      json(
        {
          error: "The name is taken.",
          code: "name_taken",
          fix: "Pick another name.",
          field: "name",
          ref: "req_123",
        },
        409,
      ),
    );
    const si = new Slashinfra({ apiKey: "si_key_test.secret", baseUrl: "https://api.test", fetch });

    let caught: unknown;
    try {
      await si.whoami();
    } catch (error) {
      caught = error;
    }

    expect(caught).toMatchObject({
      field: "name",
      requestId: "req_123",
      message:
        "The name is taken. (name_taken) [field: name]\n" +
        "  fix: Pick another name.\n" +
        "  docs: https://slashinfra.com/docs/reference/errors#name_taken\n" +
        "  ref: req_123",
    });
  });
  await step("raises api_key_missing without a key", async () => {
    let requested = false;
    const si = new Slashinfra({
      apiKey: "",
      baseUrl: "https://api.test",
      fetch: async () => {
        requested = true;
        return json({});
      },
    });

    let caught: unknown;
    try {
      await si.whoami();
    } catch (error) {
      caught = error;
    }

    expect(requested).toBe(false);
    expect(caught).toMatchObject({
      status: 0,
      code: "api_key_missing",
      summary: "No API key was found.",
      fix: "Set SI_API_KEY to a key from https://console.slashinfra.com/keys, or pass the client option.",
      prevent: "Keep the key in a secret store or SI_API_KEY, never in code.",
      docs: "https://slashinfra.com/docs/platform/api-keys",
      message:
        "No API key was found. (api_key_missing)\n" +
        "  fix: Set SI_API_KEY to a key from https://console.slashinfra.com/keys, or pass the client option.\n" +
        "  prevent: Keep the key in a secret store or SI_API_KEY, never in code.\n" +
        "  docs: https://slashinfra.com/docs/platform/api-keys",
    });
  });
  await step("overrides the fix for unauthorized", async () => {
    const { fetch } = recordingFetch(() =>
      json(
        {
          error: "The API key is not valid.",
          code: "unauthorized",
          fix: "server copy",
          prevent: "server prevent",
          docs: "https://slashinfra.com/docs/platform/api-keys",
        },
        401,
      ),
    );
    const si = new Slashinfra({ apiKey: "si_key_test.secret", baseUrl: "https://api.test", fetch });

    let caught: unknown;
    try {
      await si.whoami();
    } catch (error) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(AuthenticationError);
    expect(caught).toMatchObject({
      fix: "Set SI_API_KEY to a valid key from https://console.slashinfra.com/keys.",
      prevent: "server prevent",
      docs: "https://slashinfra.com/docs/platform/api-keys",
    });
  });
  await step("carries Retry-After as retryAfter", async () => {
    const { fetch } = recordingFetch(() =>
      json({ error: "Busy.", code: "too_many_requests" }, 429, { "retry-after": "2.5" }),
    );
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch,
      maxRetries: 0,
    });

    let caught: unknown;
    try {
      await si.whoami();
    } catch (error) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(RateLimitError);
    expect(caught).toMatchObject({ retryAfter: 2.5 });
  });
  await step("retries a 429 GET that carries Retry-After", async () => {
    let calls = 0;
    const { fetch } = recordingFetch(() => {
      calls += 1;
      if (calls === 1) {
        return json(
          { error: "This computer is busy; try again soon.", code: "too_many_requests" },
          429,
          { "retry-after": "0" },
        );
      }
      return json({ svm: { id: "6f1c0f0e8a", name: "build-1", project: "p", labels: {} } });
    });
    const si = new Slashinfra({ apiKey: "si_key_test.secret", baseUrl: "https://api.test", fetch });

    const whoami = await si.whoami();

    expect(calls).toBe(2);
    expect(whoami).toHaveProperty("svm");
  });
  await step("retries a 429 on a create and on exec", async () => {
    let posts = 0;
    const api = await createClient((request) => {
      if (request.method === "POST") {
        posts += 1;
        if (posts === 1) {
          return text("this computer is busy; try again soon", 429, {
            "retry-after": "0",
            "x-si-error": "too_many_requests",
          });
        }
        return json({ id: "6f1c0f0e8a" }, 201);
      }
      return json(svmData());
    });
    const created = await api.si.svms.create({ name: "build-1" });
    expect(created.id).toBe("6f1c0f0e8a");
    expect(posts).toBe(2);

    let execs = 0;
    const { vm, requests } = await createVm(() => {
      execs += 1;
      if (execs === 1) {
        return text("this computer is busy; try again soon", 429, {
          "retry-after": "0",
          "x-si-error": "too_many_requests",
        });
      }
      return sse(['event: exit\ndata: {"code":0,"timed_out":false}\n\n']);
    });
    expect(await vm.exec("true")).toMatchObject({ exitCode: 0 });
    expect(execs).toBe(2);
    expect(requests).toHaveLength(2);
  });
  await step("never retries non-idempotent exec on a 503", async () => {
    const { vm, requests } = await createVm(() =>
      text("no capacity", 503, { "x-si-error": "no_capacity", "retry-after": "0" }),
    );

    let caught: unknown;
    try {
      await vm.exec("true");
    } catch (error) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(requests).toHaveLength(1);
  });
  await step("stops a retried 429 after five tries", async () => {
    const { fetch, requests } = recordingFetch(() =>
      text("this computer is busy; try again soon", 429, {
        "retry-after": "0",
        "x-si-error": "too_many_requests",
      }),
    );
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch,
      maxRetries: 10,
    });

    await expect(si.whoami()).rejects.toBeInstanceOf(RateLimitError);
    expect(requests).toHaveLength(5);
  });
  await step("retries svms.getOrCreate but not a plain create", async () => {
    const withName = await createClient((request, index) => {
      if (index === 0) {
        return busies();
      }
      if (request.method === "POST") {
        return json({ id: "6f1c0f0e8a" }, 201);
      }
      return json(svmData());
    });
    const vm = await withName.si.svms.getOrCreate({ name: "build-1" });
    expect(vm.id).toBe("6f1c0f0e8a");
    expect(withName.requests).toHaveLength(3);
    expect(await withName.requests[1]?.json()).toEqual({ name: "build-1", get_or_create: true });

    const plain = await createClient(() => busies());
    let caught: unknown;
    try {
      await plain.si.svms.create({ name: "build-1" });
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(plain.requests).toHaveLength(1);
    expect(await plain.requests[0]?.json()).toEqual({ name: "build-1" });
  });
  await step("never retries a PATCH", async () => {
    const { vm, requests } = await createVm(() =>
      text("no capacity", 503, { "x-si-error": "no_capacity", "retry-after": "0" }),
    );

    let caught: unknown;
    try {
      await vm.update({ labels: { team: "core" } });
    } catch (error) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(requests).toHaveLength(1);
  });
  await step("parses a 204 as void", async () => {
    const { vm, requests } = await createVm(() => empty(204));

    await vm.ports.close(3000);

    expect(requests[0]?.method).toBe("DELETE");
  });
}, 60_000);
