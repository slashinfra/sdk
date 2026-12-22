import { expect, it } from "vitest";

import { SlashinfraError } from "../src/index.js";
import type { Service } from "../src/index.js";
import { createVm, json, sse, step } from "./helpers.js";

const SERVICE: Service = {
  name: "web",
  state: "running",
  pid: 4242,
  restarts: 1,
  port: 3000,
  command: ["npm", "start"],
  dir: "/home/user",
  env: { DEBUG: "1" },
  needs: ["db"],
};

function execText(text: string, exitCode = 0): Response {
  return sse([
    `event: stdout\ndata: ${JSON.stringify(text)}\n\n`,
    `event: exit\ndata: {"code":${exitCode},"timed_out":false}\n\n`,
  ]);
}

function execError(text: string): Response {
  return sse([
    `event: stderr\ndata: ${JSON.stringify(text)}\n\n`,
    `event: exit\ndata: {"code":1,"timed_out":false}\n\n`,
  ]);
}

function argsOf(request: Request): string[] {
  return new URL(request.url).searchParams.getAll("arg");
}

it("runs the services scenarios", async () => {
  await step("adds a service with the exact svc argv and reads it back", async () => {
    const { vm, requests } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "ls") {
        return execText("[]");
      }
      if (args[0] === "add") {
        return execText("web\n");
      }
      return execText(JSON.stringify(SERVICE));
    });

    const service = await vm.services.add("web", ["npm", "start"], {
      port: 3000,
      dir: "/home/user",
      env: { DEBUG: "1" },
      needs: ["db", "cache"],
      stopSignal: "INT",
      timeout: 5,
    });

    expect(service).toEqual(SERVICE);
    expect(requests).toHaveLength(3);
    expect(new URL(requests[1]?.url ?? "").pathname).toBe("/usr/bin/svc");
    expect(requests.map(argsOf)).toEqual([
      ["ls", "--json"],
      [
        "add",
        "web",
        "--port",
        "3000",
        "--dir",
        "/home/user",
        "--env",
        "DEBUG=1",
        "--needs",
        "db,cache",
        "--stop-signal",
        "INT",
        "--",
        "npm",
        "start",
      ],
      ["get", "web", "--json"],
    ]);
  });
  await step("adds a string command through bash -c", async () => {
    const { vm, requests } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "ls") {
        return execText("[]");
      }
      if (args[0] === "add") {
        return execText("web\n");
      }
      return execText(JSON.stringify(SERVICE));
    });

    await vm.services.add("web", "npm start | tee log");

    expect(argsOf(requests[1]!)).toEqual([
      "add",
      "web",
      "--",
      "/bin/bash",
      "-c",
      "npm start | tee log",
    ]);
  });
  await step("lists, gets, changes, removes and logs services", async () => {
    let state = SERVICE.state;
    const { vm, requests } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "ls") {
        return execText(JSON.stringify([SERVICE]));
      }
      if (args[0] === "get") {
        return execText(JSON.stringify({ ...SERVICE, state }));
      }
      if (args[0] === "start") {
        state = "running";
        return execText("web running\n");
      }
      if (args[0] === "stop") {
        state = "stopped";
        return execText("web stopped\n");
      }
      if (args[0] === "restart") {
        state = "running";
        return execText("web running\n");
      }
      if (args[0] === "rm") {
        return execText("web removed\n");
      }
      if (args[0] === "logs") {
        return execText("listening on 3000\n");
      }
      return execText("");
    });

    const listed = await vm.services.list();
    const got = await vm.services.get("web");
    const stopped = await vm.services.stop("web");
    const started = await vm.services.start("web");
    const restarted = await vm.services.restart("web");
    await vm.services.remove("web");
    const logs = await vm.services.logs("web");

    expect(listed).toEqual([SERVICE]);
    expect(got).toEqual(SERVICE);
    expect(stopped.state).toBe("stopped");
    expect(started.state).toBe("running");
    expect(restarted.state).toBe("running");
    expect(logs).toBe("listening on 3000\n");
    expect(requests.map(argsOf)).toEqual([
      ["ls", "--json"],
      ["get", "web", "--json"],
      ["stop", "web"],
      ["get", "web", "--json"],
      ["start", "web"],
      ["get", "web", "--json"],
      ["restart", "web"],
      ["get", "web", "--json"],
      ["rm", "web"],
      ["logs", "web"],
    ]);
  });
  await step("keeps a running service whose definition matches", async () => {
    const { vm, requests } = await createVm((request) =>
      argsOf(request)[0] === "ls"
        ? execText(JSON.stringify([SERVICE]))
        : execText(JSON.stringify(SERVICE)),
    );

    const service = await vm.services.add("web", ["npm", "start"], {
      port: 3000,
      dir: "/home/user",
      env: { DEBUG: "1" },
      needs: ["db"],
    });

    expect(service).toEqual(SERVICE);
    expect(requests.map(argsOf)).toEqual([["ls", "--json"]]);

    const backoff = await createVm((request) =>
      argsOf(request)[0] === "ls"
        ? execText(JSON.stringify([{ ...SERVICE, state: "backoff" }]))
        : execText(JSON.stringify(SERVICE)),
    );
    const waited = await backoff.vm.services.add("web", ["npm", "start"], {
      port: 3000,
      dir: "/home/user",
      env: { DEBUG: "1" },
      needs: ["db"],
    });

    expect(waited).toEqual(SERVICE);
    expect(backoff.requests.map(argsOf)).toEqual([
      ["ls", "--json"],
      ["get", "web", "--json"],
    ]);
  });
  await step("replaces a service whose definition changed", async () => {
    const { vm, requests } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "ls") {
        return execText(JSON.stringify([SERVICE]));
      }
      if (args[0] === "rm") {
        return execText("web removed\n");
      }
      if (args[0] === "add") {
        return execText("web\n");
      }
      return execText(JSON.stringify({ ...SERVICE, command: ["npm", "run", "dev"] }));
    });

    const service = await vm.services.add("web", ["npm", "run", "dev"], {
      port: 3000,
      dir: "/home/user",
      env: { DEBUG: "1" },
      needs: ["db"],
    });

    expect(service.command).toEqual(["npm", "run", "dev"]);
    expect(requests.map(argsOf)).toEqual([
      ["ls", "--json"],
      ["rm", "web"],
      [
        "add",
        "web",
        "--port",
        "3000",
        "--dir",
        "/home/user",
        "--env",
        "DEBUG=1",
        "--needs",
        "db",
        "--",
        "npm",
        "run",
        "dev",
      ],
      ["get", "web", "--json"],
    ]);
  });
  await step("waits for the port to accept connections", async () => {
    const states = ["starting", "running"];
    const { vm, requests } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "ls") {
        return execText("[]");
      }
      if (args[0] === "add") {
        return execText("web\n");
      }
      return execText(JSON.stringify({ ...SERVICE, state: states.shift() ?? "running" }));
    });

    const service = await vm.services.add("web", ["npm", "start"], { port: 3000 });

    expect(service.state).toBe("running");
    expect(requests.map((request) => argsOf(request)[0])).toEqual(["ls", "add", "get", "get"]);
  });
  await step("answers wait_timeout when the port does not open", async () => {
    const { vm } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "ls") {
        return execText("[]");
      }
      if (args[0] === "add") {
        return execText("web\n");
      }
      return execText(JSON.stringify({ ...SERVICE, state: "starting" }));
    });

    await expect(
      vm.services.add("web", ["npm", "start"], { port: 3000, timeout: 0 }),
    ).rejects.toMatchObject({
      status: 408,
      code: "wait_timeout",
      summary: "The state did not change in time.",
      fix: "Wait again.",
    });
  });
  await step("surfaces an svc failure with its message", async () => {
    const { vm } = await createVm((request) =>
      argsOf(request)[0] === "ls"
        ? execText("[]")
        : execError("svc: service web already exists; use svc restart web\n"),
    );

    let caught: unknown;
    try {
      await vm.services.add("web", ["npm", "start"]);
    } catch (error) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(caught).toMatchObject({
      code: "svc_failed",
      summary: "svc: service web already exists; use svc restart web",
    });
  });
  await step("rejects an invalid service document", async () => {
    const { vm } = await createVm(() => execText('{"name":"web"}'));

    await expect(vm.services.get("web")).rejects.toMatchObject({ code: "invalid_response" });
  });
  await step("opens and presigns an authenticated port in one call", async () => {
    const { vm, requests } = await createVm((request) => {
      const path = new URL(request.url).pathname;
      if (path.endsWith("/ports/3000/url")) {
        return json({
          url: "https://3000-6f1c0f0e8a.slashinfra.dev/?si_access=x",
          expires_at: 1767229200000,
        });
      }
      return json({
        port: 3000,
        access: "authenticated",
        url: "https://3000-6f1c0f0e8a.slashinfra.dev/?si_access=x",
      });
    });

    const share = await vm.ports.share(3000, { ttl: 3600 });

    expect(share).toEqual({
      url: "https://3000-6f1c0f0e8a.slashinfra.dev/?si_access=x",
      expiresAt: 1767229200000,
    });
    expect(requests.map((request) => request.method)).toEqual(["PUT", "POST"]);
    expect(await requests[0]?.json()).toEqual({ access: "authenticated" });
    expect(await requests[1]?.json()).toEqual({ ttl_s: 3600 });
  });
  await step("answers a public port with its plain address and no expiry", async () => {
    const { vm, requests } = await createVm(() =>
      json({ port: 3000, access: "public", url: "https://3000-6f1c0f0e8a.slashinfra.dev/" }),
    );

    const share = await vm.ports.share(3000, { access: "public" });

    expect(share).toEqual({ url: "https://3000-6f1c0f0e8a.slashinfra.dev/", expiresAt: null });
    expect(requests).toHaveLength(1);
    expect(await requests[0]?.json()).toEqual({ access: "public" });
  });
}, 60_000);
