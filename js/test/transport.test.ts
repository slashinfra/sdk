import { expect, it } from "vitest";

import { ConnectionFailedError, Slashinfra, SlashinfraError } from "../src/index.js";
import { sendWithRetries } from "../src/transport.js";
import { empty, json, oauthFetch, recordingFetch, step } from "./helpers.js";

const WHOAMI = {
  org: "org_2fH7kLmN9pQrSt",
  org_name: "Acme Inc.",
  email: "jenny@example.com",
  role: "owner",
};

it("runs the transport scenarios", async () => {
  await step(
    "raises invalid_response for a body that is not JSON, and undefined for an empty answer",
    async () => {
      let calls = 0;
      const { fetch } = recordingFetch(() => {
        calls += 1;
        return calls === 1
          ? new Response("<html>login</html>", {
              status: 200,
              headers: { "content-type": "text/html" },
            })
          : empty(204);
      });
      const si = new Slashinfra({
        apiKey: "si_key_test.secret",
        baseUrl: "https://api.test",
        fetch,
      });

      let caught: unknown;
      try {
        await si.request("GET", "/whoami");
      } catch (error) {
        caught = error;
      }
      expect(caught).toBeInstanceOf(SlashinfraError);
      expect(caught).toMatchObject({
        status: 0,
        code: "invalid_response",
        summary: "The API answered HTTP 200 with a body that is not JSON (text/html).",
      });
      expect(await si.request("PATCH", "/svms/{ref}", { params: { ref: "build-1" } })).toBe(
        undefined,
      );
    },
  );
  await step("treats an empty JSON body as undefined", async () => {
    const { fetch } = recordingFetch(
      () => new Response("", { status: 200, headers: { "content-type": "application/json" } }),
    );
    const si = new Slashinfra({ apiKey: "si_key_test.secret", baseUrl: "https://api.test", fetch });

    expect(await si.request("GET", "/whoami")).toBe(undefined);
  });
  await step("reports a JSON body that does not parse as invalid_response", async () => {
    const { fetch } = recordingFetch(
      () => new Response("{", { status: 200, headers: { "content-type": "application/json" } }),
    );
    const si = new Slashinfra({ apiKey: "si_key_test.secret", baseUrl: "https://api.test", fetch });

    let caught: unknown;
    try {
      await si.request("GET", "/whoami");
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(caught).toMatchObject({ status: 0, code: "invalid_response" });
  });
  await step("waits until the Retry-After HTTP date", async () => {
    let calls = 0;
    const { fetch } = recordingFetch(() => {
      calls += 1;
      if (calls === 1) {
        return json({ error: "Busy.", code: "too_many_requests" }, 429, {
          "retry-after": new Date(Date.now() + 20).toUTCString(),
        });
      }
      return json(WHOAMI);
    });
    const si = new Slashinfra({ apiKey: "si_key_test.secret", baseUrl: "https://api.test", fetch });

    const whoami = await si.whoami();

    expect(calls).toBe(2);
    expect(whoami).toMatchObject({ org: "org_2fH7kLmN9pQrSt" });
  });
  await step("caps Retry-After at 30 seconds", async () => {
    const delays: number[] = [];
    const original = Object.getOwnPropertyDescriptor(globalThis, "setTimeout");
    Object.defineProperty(globalThis, "setTimeout", {
      configurable: true,
      writable: true,
      value: (callback: () => void, delay?: number) => {
        delays.push(delay ?? 0);
        queueMicrotask(callback);
        return 0;
      },
    });
    try {
      let calls = 0;
      const fakeFetch: typeof fetch = () => {
        calls += 1;
        if (calls === 1) {
          return Promise.resolve(
            json({ error: "Busy.", code: "too_many_requests" }, 429, {
              "retry-after": "999",
            }),
          );
        }
        return Promise.resolve(new Response("ok", { status: 200 }));
      };

      const response = await sendWithRetries(
        fakeFetch,
        2,
        "https://api.test/whoami",
        {},
        { retry: true, signal: undefined },
      );
      expect(response.status).toBe(200);
      expect(calls).toBe(2);
      expect(delays).toEqual([30_000]);
    } finally {
      if (original !== undefined) {
        Object.defineProperty(globalThis, "setTimeout", original);
      }
    }
  });
  await step(
    "falls back to the backoff when Retry-After is neither seconds nor a date",
    async () => {
      let calls = 0;
      const { fetch } = recordingFetch(() => {
        calls += 1;
        if (calls === 1) {
          return json({ error: "Busy.", code: "too_many_requests" }, 429, {
            "retry-after": "later",
          });
        }
        return json(WHOAMI);
      });
      const si = new Slashinfra({
        apiKey: "si_key_test.secret",
        baseUrl: "https://api.test",
        fetch,
      });

      expect(await si.whoami()).toMatchObject({ org: "org_2fH7kLmN9pQrSt" });
      expect(calls).toBe(2);
    },
  );
  await step("stops retrying when the caller aborts during the wait", async () => {
    const controller = new AbortController();
    const { fetch } = recordingFetch(() => {
      controller.abort(new Error("stop"));
      return json({ error: "Busy.", code: "too_many_requests" }, 429, { "retry-after": "5" });
    });
    const si = new Slashinfra({ apiKey: "si_key_test.secret", baseUrl: "https://api.test", fetch });

    await expect(si.whoami({ signal: controller.signal })).rejects.toThrow("stop");
  });
  await step("reports a request timeout as network_error", async () => {
    let attempts = 0;
    const fetch: typeof globalThis.fetch = oauthFetch((_input, init) => {
      attempts += 1;
      return new Promise<Response>((_resolve, reject) => {
        const signal = init?.signal;
        if (signal === undefined || signal === null) {
          reject(new Error("no request signal"));
          return;
        }
        signal.addEventListener("abort", () => {
          // eslint-disable-next-line typescript/prefer-promise-reject-errors -- the abort reason is unknown by design
          reject(signal.reason);
        });
      });
    });
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch,
      timeout: 0.01,
      maxRetries: 0,
    });

    let caught: unknown;
    try {
      await si.whoami();
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(ConnectionFailedError);
    expect(caught).toMatchObject({
      status: 0,
      code: "network_error",
      summary: "The API could not be reached: The request timed out..",
    });
    expect(attempts).toBe(1);
  });
  await step("reports a non-Error rejection as the generic connection failure", async () => {
    // eslint-disable-next-line typescript/prefer-promise-reject-errors -- the test needs a non-Error rejection
    const { fetch } = recordingFetch(() => Promise.reject("socket gone"));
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
    expect(caught).toBeInstanceOf(ConnectionFailedError);
    expect(caught).toMatchObject({
      summary: "The API could not be reached: The request failed..",
    });
  });
  await step("retries a connection failure of an idempotent request", async () => {
    let calls = 0;
    const { fetch } = recordingFetch(() => {
      calls += 1;
      if (calls === 1) {
        throw new TypeError("connection reset");
      }
      return json(WHOAMI);
    });
    const si = new Slashinfra({ apiKey: "si_key_test.secret", baseUrl: "https://api.test", fetch });

    expect(await si.whoami()).toMatchObject({ org: "org_2fH7kLmN9pQrSt" });
    expect(calls).toBe(2);
  });
  await step("does not send when the caller signal is already aborted", async () => {
    const controller = new AbortController();
    controller.abort(new Error("already stopped"));
    let sent = 0;
    const fetch: typeof globalThis.fetch = oauthFetch((_input, init) => {
      sent += 1;
      expect(init?.signal?.aborted).toBe(true);
      // eslint-disable-next-line typescript/prefer-promise-reject-errors -- the abort reason is unknown by design
      return Promise.reject(init?.signal?.reason);
    });
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      baseUrl: "https://api.test",
      fetch,
      maxRetries: 0,
    });

    await expect(si.whoami({ signal: controller.signal })).rejects.toThrow("already stopped");
    expect(sent).toBe(1);
  });
}, 60_000);
