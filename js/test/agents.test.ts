import { expect, it } from "vitest";

import { NotFoundError, SlashinfraError } from "../src/index.js";
import { createVm, sse, step } from "./helpers.js";

const EVENTS = [
  { type: "status", state: "working" },
  { type: "text", text: "Hi" },
  { type: "tool", name: "Write", input: { file_path: "/home/user/a.txt", content: "hi" } },
  { type: "status", state: "done" },
  { type: "done", session: "s-1", exit_code: 0 },
];

const LINES = EVENTS.map((event) => `${JSON.stringify(event)}\n`);

function stdout(line: string): string {
  return `event: stdout\ndata: ${JSON.stringify(line)}\n\n`;
}

function exit(code = 0, timedOut = false): string {
  return `event: exit\ndata: {"code":${code},"timed_out":${String(timedOut)}}\n\n`;
}

function execText(text: string, exitCode = 0): Response {
  return sse([stdout(text), exit(exitCode)]);
}

function argsOf(request: Request): string[] {
  return new URL(request.url).searchParams.getAll("arg");
}

function programOf(request: Request): string {
  return new URL(request.url).pathname;
}

function sessionRow(
  name: string,
  overrides: Record<string, unknown> = {},
): Record<string, unknown> {
  return {
    session: "s-1",
    agent: "claude",
    state: "working",
    name,
    cwd: "/home/user",
    updated_ms: 1767225600000,
    ...overrides,
  };
}

function nameOfRun(request: Request): string {
  const args = argsOf(request);
  const index = args.indexOf("--name");
  return args[index + 1] ?? "";
}

function followBody(args: string[]): Response {
  const from = Number(args[args.indexOf("--from") + 1]);
  return sse([...LINES.slice(from).map(stdout), exit()]);
}

it("runs the agents scenarios", async () => {
  await step(
    "starts a run, learns its session, splits a line across chunks and resumes the dropped run stream with follow",
    async () => {
      let runName = "";
      const { vm, requests } = await createVm((request) => {
        const args = argsOf(request);
        if (args[0] === "run") {
          runName = nameOfRun(request);
          const line = LINES[0] ?? "";
          return sse([stdout(line.slice(0, 9)), stdout(line.slice(9)), exit()]);
        }
        if (args[0] === "sessions") {
          return execText(JSON.stringify([sessionRow(runName)]));
        }
        if (args[0] === "follow") {
          return followBody(args);
        }
        return execText("");
      });

      const run = await vm.agents.run({ agent: "claude", prompt: "Say hi" });
      expect(run.name).toMatch(/^agent-[a-z0-9]{4}$/u);
      expect(run.session).toBe("s-1");

      const received = [];
      for await (const event of run.events()) {
        received.push(event);
      }
      expect(received).toEqual([
        { type: "status", state: "working" },
        { type: "text", text: "Hi" },
        { type: "tool", name: "Write", input: { file_path: "/home/user/a.txt", content: "hi" } },
        { type: "status", state: "done" },
        { type: "done", session: "s-1", exitCode: 0 },
      ]);
      expect(await run.wait()).toEqual({ exitCode: 0, session: "s-1" });

      expect(requests.map(programOf)).toEqual([
        "/usr/local/bin/agent",
        "/usr/local/bin/agent",
        "/usr/local/bin/agent",
      ]);
      expect(requests.map(argsOf)).toEqual([
        ["run", "--agent", "claude", "--name", run.name, "--json", "--", "Say hi"],
        ["sessions", "--json"],
        ["follow", run.name, "--from", "1", "--json"],
      ]);
    },
  );
  await step(
    "resumes a body that ended without an exit event from the last complete line",
    async () => {
      let runName = "";
      const { vm, requests } = await createVm((request) => {
        const args = argsOf(request);
        if (args[0] === "run") {
          runName = nameOfRun(request);
          return sse([stdout(LINES[0] ?? "")]);
        }
        if (args[0] === "sessions") {
          return execText(JSON.stringify([sessionRow(runName)]));
        }
        if (args[0] === "follow") {
          return followBody(args);
        }
        return execText("");
      });

      const run = await vm.agents.run({ agent: "claude", prompt: "Say hi" });
      const received = [];
      for await (const event of run.events()) {
        received.push(event);
      }
      expect(received).toHaveLength(5);
      expect(received.at(-1)).toEqual({ type: "done", session: "s-1", exitCode: 0 });
      expect(requests.map(argsOf).at(-1)).toEqual(["follow", run.name, "--from", "1", "--json"]);
    },
  );
  await step("send resumes a session and returns the run of its terminal", async () => {
    const { vm, requests } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "send") {
        return sse([stdout(LINES[0] ?? ""), stdout(LINES[1] ?? ""), exit()]);
      }
      if (args[0] === "sessions") {
        return execText(JSON.stringify([sessionRow("agent-known", { session: "s-1" })]));
      }
      if (args[0] === "follow") {
        return followBody(args);
      }
      return execText("");
    });

    const run = await vm.agents.send("s-1", "Again");
    expect(run.name).toBe("agent-known");
    expect(run.session).toBe("s-1");
    const received = [];
    for await (const event of run.events()) {
      received.push(event);
    }
    expect(received[0]).toEqual({ type: "status", state: "working" });
    expect(received.at(-1)).toEqual({ type: "done", session: "s-1", exitCode: 0 });
    expect(requests.map(argsOf)).toEqual([
      ["send", "s-1", "--json", "--", "Again"],
      ["sessions", "--json"],
      ["follow", "agent-known", "--from", "2", "--json"],
    ]);
  });
  await step("passes cwd and a resumed session and does not look the session up", async () => {
    const { vm, requests } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "run") {
        return sse([
          stdout(LINES[0] ?? ""),
          stdout(`${JSON.stringify({ type: "done", session: "s-9", exit_code: 0 })}\n`),
          exit(),
        ]);
      }
      return execText("");
    });

    const run = await vm.agents.run({
      agent: "codex",
      prompt: "Add tests",
      cwd: "/home/user/app",
      session: "s-9",
    });
    expect(run.session).toBe("s-9");
    expect(await run.wait()).toEqual({ exitCode: 0, session: "s-9" });
    expect(requests.map(argsOf)).toEqual([
      [
        "run",
        "--agent",
        "codex",
        "--name",
        run.name,
        "--cwd",
        "/home/user/app",
        "--session",
        "s-9",
        "--json",
        "--",
        "Add tests",
      ],
    ]);
  });
  await step("interrupts the run and lists the sessions", async () => {
    const { vm, requests } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "sessions") {
        return execText(
          JSON.stringify([sessionRow("agent-known", { state: "done", updated_ms: 7 })]),
        );
      }
      if (args[0] === "run") {
        return sse([stdout(LINES[0] ?? ""), stdout(LINES[4] ?? ""), exit()]);
      }
      return execText("");
    });

    const sessions = await vm.agents.sessions();
    expect(sessions).toEqual([
      {
        session: "s-1",
        agent: "claude",
        state: "done",
        name: "agent-known",
        cwd: "/home/user",
        updatedMs: 7,
      },
    ]);
    const run = await vm.agents.run({ agent: "claude", prompt: "Say hi", session: "s-1" });
    await run.interrupt();
    expect(requests.map(argsOf)).toEqual([
      ["sessions", "--json"],
      [
        "run",
        "--agent",
        "claude",
        "--name",
        run.name,
        "--session",
        "s-1",
        "--json",
        "--",
        "Say hi",
      ],
      ["interrupt", run.name],
    ]);
  });
  await step("raises not_found when the agent program has no run or session", async () => {
    const { vm } = await createVm(() =>
      sse([`event: stderr\ndata: ${JSON.stringify("no agent run agent-x\n")}\n\n`, exit(3)]),
    );
    let caught: unknown;
    try {
      await vm.agents.run({ agent: "claude", prompt: "hi" });
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(NotFoundError);
    expect(caught).toMatchObject({
      status: 404,
      code: "not_found",
      summary: "no agent run agent-x",
    });

    const sendVm = await createVm(() =>
      sse([`event: stderr\ndata: ${JSON.stringify("no agent session s-9\n")}\n\n`, exit(3)]),
    );
    let sendError: unknown;
    try {
      await sendVm.vm.agents.send("s-9", "hi");
    } catch (error) {
      sendError = error;
    }
    expect(sendError).toBeInstanceOf(NotFoundError);
    expect(sendError).toMatchObject({ summary: "no agent session s-9" });
  });
  await step("rejects an answer that is not the contract", async () => {
    const { vm } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "sessions") {
        return execText(JSON.stringify([{ session: 3 }]));
      }
      return sse([stdout(`${JSON.stringify({ type: "mystery" })}\n`), exit()]);
    });
    let caught: unknown;
    try {
      await vm.agents.run({ agent: "claude", prompt: "hi" });
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(caught).toMatchObject({ status: 0, code: "invalid_response" });

    let sessionsError: unknown;
    try {
      await vm.agents.sessions();
    } catch (error) {
      sessionsError = error;
    }
    expect(sessionsError).toMatchObject({ status: 0, code: "invalid_response" });
  });
  await step("fails when send finds no run for the session", async () => {
    const { vm } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "send") {
        return sse([stdout(LINES[0] ?? ""), exit()]);
      }
      if (args[0] === "sessions") {
        return execText("[]");
      }
      return execText("");
    });

    let caught: unknown;
    try {
      await vm.agents.send("s-9", "Again");
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(caught).toMatchObject({
      status: 0,
      code: "invalid_response",
      summary: "The agent session s-9 has no run.",
    });
  });
  await step("fails the run when the caller aborts while it waits for the session", async () => {
    const controller = new AbortController();
    const { vm } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "run") {
        return sse([stdout(LINES[0] ?? ""), exit()]);
      }
      if (args[0] === "sessions") {
        controller.abort();
        return execText("[]");
      }
      return execText("");
    });

    let caught: unknown;
    try {
      await vm.agents.run({ agent: "claude", prompt: "Say hi", signal: controller.signal });
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(caught).toMatchObject({ status: 0, code: "aborted" });
  });
  await step("rejects sessions that are not JSON or not a list", async () => {
    const broken = await createVm(() => execText("not json"));
    let caught: unknown;
    try {
      await broken.vm.agents.sessions();
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(caught).toMatchObject({
      status: 0,
      code: "invalid_response",
      summary: "agent sessions did not return JSON.",
    });

    const object = await createVm(() => execText("{}"));
    let listError: unknown;
    try {
      await object.vm.agents.sessions();
    } catch (error) {
      listError = error;
    }
    expect(listError).toBeInstanceOf(SlashinfraError);
    expect(listError).toMatchObject({
      status: 0,
      code: "invalid_response",
      summary: "agent sessions returned an invalid list.",
    });
  });
  await step("fails the run with the agent's exit code and stderr", async () => {
    const { vm } = await createVm(() =>
      sse([
        stdout(LINES[0] ?? ""),
        `event: stderr\ndata: ${JSON.stringify("the model refused")}\n\n`,
        exit(1),
      ]),
    );

    const run = await vm.agents.run({ agent: "claude", prompt: "hi", session: "s-1" });
    const events = run.events();
    await events[Symbol.asyncIterator]().next();

    let caught: unknown;
    try {
      await run.wait();
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(caught).toMatchObject({
      status: 0,
      code: "agent_failed",
      summary: "the model refused",
    });
  });
}, 60_000);
