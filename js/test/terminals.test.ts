import { expect, it } from "vitest";

import { ConnectionFailedError, NotFoundError } from "../src/index.js";
import { createVm, json, sse, step } from "./helpers.js";

function execText(text: string, exitCode = 0): Response {
  return sse([
    `event: stdout\ndata: ${JSON.stringify(text)}\n\n`,
    `event: exit\ndata: {"code":${exitCode},"timed_out":false}\n\n`,
  ]);
}

function execError(text: string, exitCode: number): Response {
  return sse([
    `event: stderr\ndata: ${JSON.stringify(text)}\n\n`,
    `event: exit\ndata: {"code":${exitCode},"timed_out":false}\n\n`,
  ]);
}

function argsOf(request: Request): string[] {
  return new URL(request.url).searchParams.getAll("arg");
}

const VIEW = {
  name: "dev",
  command: ["claude"],
  state: "running",
  exit_code: null,
  labels: { team: "core" },
  created_ms: 1767225600000,
};

interface FakeEvent {
  data?: string | ArrayBuffer;
  code?: number;
}

class FakeAttachWebSocket {
  static readonly all: FakeAttachWebSocket[] = [];

  readonly url: string;
  readonly options: unknown;
  readonly sent: (string | Uint8Array)[] = [];
  readonly #listeners = new Map<string, ((event: FakeEvent) => void)[]>();
  binaryType: BinaryType = "blob";
  readyState = 0;

  constructor(url: string | URL, options?: unknown) {
    this.url = String(url);
    this.options = options;
    FakeAttachWebSocket.all.push(this);
  }

  addEventListener(type: string, listener: (event: FakeEvent) => void): void {
    const listeners = this.#listeners.get(type) ?? [];
    listeners.push(listener);
    this.#listeners.set(type, listeners);
  }

  send(data: string | ArrayBufferView): void {
    this.sent.push(
      typeof data === "string"
        ? data
        : new Uint8Array(data.buffer, data.byteOffset, data.byteLength),
    );
  }

  close(): void {
    if (this.readyState === 3) {
      return;
    }
    this.readyState = 3;
    this.#dispatch("close", { code: 1000 });
  }

  open(): void {
    this.readyState = 1;
    this.#dispatch("open", {});
  }

  message(data: ArrayBuffer): void {
    this.#dispatch("message", { data });
  }

  fail(): void {
    this.#dispatch("error", {});
  }

  #dispatch(type: string, event: FakeEvent): void {
    for (const listener of this.#listeners.get(type) ?? []) {
      listener(event);
    }
  }
}

it("runs the terminals scenarios", async () => {
  await step("creates, lists, gets and drives a terminal with the exact argv", async () => {
    const { vm, requests } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "new") {
        return execText('{"name":"dev"}\n');
      }
      if (args[0] === "get") {
        return execText(JSON.stringify(VIEW));
      }
      if (args[0] === "ls") {
        return execText(JSON.stringify([VIEW]));
      }
      if (args[0] === "read") {
        return execText("screen text\n");
      }
      return execText("");
    });

    const terminal = await vm.terminals.create({
      name: "dev",
      command: ["claude"],
      cwd: "/home/user/app",
      labels: { team: "core" },
    });
    const listed = await vm.terminals.list({ label: { team: "core" } });
    const got = await vm.terminals.get("dev");
    const screen = await got.read({ lines: 50 });
    await got.send("npm test");
    await got.keys(["ctrl+c"]);
    await got.wait({ output: "ready", timeout: 60.2 });
    await got.kill();
    await got.remove();

    expect(terminal.name).toBe("dev");
    expect(terminal.info).toEqual({
      name: "dev",
      command: ["claude"],
      state: "running",
      exitCode: null,
      labels: { team: "core" },
      createdMs: 1767225600000,
    });
    expect(listed).toEqual([terminal.info]);
    expect(screen).toBe("screen text\n");
    expect(requests.map(argsOf)).toEqual([
      ["new", "--name", "dev", "--cwd", "/home/user/app", "--label", "team=core", "--", "claude"],
      ["get", "dev", "--json"],
      ["ls", "--label", "team=core", "--json"],
      ["get", "dev", "--json"],
      ["read", "dev", "--lines", "50"],
      ["send", "dev", "npm test"],
      ["keys", "dev", "ctrl+c"],
      ["wait", "dev", "--output", "ready", "--timeout", "61"],
      ["kill", "dev"],
      ["rm", "dev"],
    ]);
    for (const request of requests) {
      expect(new URL(request.url).pathname).toBe("/usr/local/bin/terminal");
    }
  });
  await step("creates with a string command through bash -c and no name owner picks", async () => {
    const { vm, requests } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "new") {
        return execText('{"name":"t3"}\n');
      }
      return execText(
        JSON.stringify({ ...VIEW, name: "t3", command: ["/bin/bash", "-c", "npm run dev"] }),
      );
    });

    const terminal = await vm.terminals.create({ command: "npm run dev" });

    expect(terminal.name).toBe("t3");
    expect(argsOf(requests[0]!)).toEqual(["new", "--", "/bin/bash", "-c", "npm run dev"]);
  });
  await step("maps exit 3 to NotFoundError and other failures to terminal_failed", async () => {
    const missing = await createVm((request) =>
      argsOf(request)[0] === "get" ? execError("terminal: no terminal gone\n", 3) : execText(""),
    );
    await expect(missing.vm.terminals.get("gone")).rejects.toBeInstanceOf(NotFoundError);

    const failing = await createVm(() => execError("terminal: name taken\n", 1));
    await expect(
      failing.vm.terminals.create({ name: "dev", command: ["claude"] }),
    ).rejects.toMatchObject({ code: "terminal_failed", summary: "terminal: name taken" });
  });
  await step("rejects empty keys and a non-positive wait timeout before a request", async () => {
    const { vm, requests } = await createVm((request) =>
      argsOf(request)[0] === "get" ? execText(JSON.stringify(VIEW)) : execText(""),
    );
    const terminal = await vm.terminals.get("dev");

    await expect(terminal.keys([])).rejects.toBeInstanceOf(RangeError);
    await expect(terminal.wait({ timeout: 0 })).rejects.toBeInstanceOf(RangeError);
    expect(requests).toHaveLength(1);
  });
  await step(
    "mints a GET-only grant for /bin/terminal with a ttl of at most 15 minutes",
    async () => {
      const { vm, requests } = await createVm(() => json({}));

      const grant = await vm.grants.terminal({ ttl: 900 });

      expect(grant.url).toMatch(/^https:\/\/6f1c0f0e8a\.slashinfra\.dev\/\?si_access=/u);
      expect(requests).toHaveLength(0);
      await expect(vm.grants.terminal({ ttl: 901 })).rejects.toMatchObject({
        code: "invalid_ttl",
      });
    },
  );
  await step("connects with the API key header and streams bytes both ways", async () => {
    const original = globalThis.WebSocket;
    Reflect.set(globalThis, "WebSocket", FakeAttachWebSocket);
    try {
      const { vm } = await createVm(() => json({}));
      const opening = vm.terminals.attach("dev");
      for (let tick = 0; tick < 20 && FakeAttachWebSocket.all.length === 0; tick += 1) {
        await Promise.resolve();
      }
      const fake = FakeAttachWebSocket.all[0];
      expect(fake?.url).toBe("wss://6f1c0f0e8a.slashinfra.dev/bin/terminal?name=dev");
      expect(fake?.options).toEqual({ headers: { Authorization: "Bearer si_test" } });

      fake?.open();
      const stream = await opening;
      stream.write("ls\r");
      stream.resize(120, 40);
      expect(fake?.sent).toEqual([
        new Uint8Array(new TextEncoder().encode("ls\r")),
        '{"cols":120,"rows":40}',
      ]);

      const iterator = stream[Symbol.asyncIterator]();
      const encoded = new TextEncoder().encode("hi");
      const buffer = new ArrayBuffer(encoded.byteLength);
      new Uint8Array(buffer).set(encoded);
      fake?.message(buffer);
      const first = await iterator.next();
      expect(first.done).toBe(false);
      const chunk = first.value instanceof Uint8Array ? first.value : new Uint8Array();
      expect(new TextDecoder().decode(chunk)).toBe("hi");

      stream.close();
      expect(await iterator.next()).toEqual({ done: true, value: undefined });
    } finally {
      Reflect.set(globalThis, "WebSocket", original);
      FakeAttachWebSocket.all.length = 0;
    }
  });
  await step("rejects attach when the connection fails before open", async () => {
    const original = globalThis.WebSocket;
    Reflect.set(globalThis, "WebSocket", FakeAttachWebSocket);
    try {
      const { vm } = await createVm(() => json({}));
      const opening = vm.terminals.attach("dev");
      for (let tick = 0; tick < 20 && FakeAttachWebSocket.all.length === 0; tick += 1) {
        await Promise.resolve();
      }
      FakeAttachWebSocket.all[0]?.fail();

      await expect(opening).rejects.toBeInstanceOf(ConnectionFailedError);
    } finally {
      Reflect.set(globalThis, "WebSocket", original);
      FakeAttachWebSocket.all.length = 0;
    }
  });
}, 60_000);
