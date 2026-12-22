import { expect, it } from "vitest";

import { SlashinfraError } from "../src/index.js";
import { createVm, sse, step } from "./helpers.js";

const OUTPUT =
  'event: stdout\ndata: "out"\n\n' +
  'event: stderr\ndata: "err"\n\n' +
  'event: exit\ndata: {"code":3,"timed_out":false}\n\n';

it("runs the exec scenarios", async () => {
  await step(
    "runs a string through bash -c as an SSE request and collects the answer",
    async () => {
      const { vm, requests } = await createVm(() => sse([OUTPUT]));

      const result = await vm.exec('printf "out"; printf "err" >&2; exit 3');

      const url = new URL(requests[0]?.url ?? "");
      expect(requests[0]?.method).toBe("POST");
      expect(url.origin).toBe("https://6f1c0f0e8a.slashinfra.dev");
      expect(url.pathname).toBe("/bin/bash");
      expect(url.searchParams.getAll("arg")).toEqual([
        "-c",
        'printf "out"; printf "err" >&2; exit 3',
      ]);
      expect(requests[0]?.headers.get("accept")).toBe("text/event-stream");
      expect(requests[0]?.headers.get("authorization")).toBe("Bearer si_test");
      expect(result).toEqual({ exitCode: 3, stdout: "out", stderr: "err", timedOut: false });
    },
  );
  await step("runs a list through /usr/bin/env, or directly when argv0 is absolute", async () => {
    const { vm, requests } = await createVm(() =>
      sse(['event: exit\ndata: {"code":0,"timed_out":false}\n\n']),
    );

    await vm.exec(["npm", "run", "dev"]);
    await vm.exec(["/bin/echo", "hi"]);

    const envUrl = new URL(requests[0]?.url ?? "");
    expect(envUrl.pathname).toBe("/usr/bin/env");
    expect(envUrl.searchParams.getAll("arg")).toEqual(["npm", "run", "dev"]);
    const directUrl = new URL(requests[1]?.url ?? "");
    expect(directUrl.pathname).toBe("/bin/echo");
    expect(directUrl.searchParams.getAll("arg")).toEqual(["hi"]);
  });
  await step("encodes cwd, env and timeout in the query", async () => {
    const { vm, requests } = await createVm(() =>
      sse(['event: exit\ndata: {"code":0,"timed_out":false}\n\n']),
    );

    await vm.exec(["bash", "-c", "true"], {
      cwd: "/home/user/app",
      env: { DEBUG: "1", GREETING: "hello world" },
      timeout: 5,
      stdin: "input",
    });

    const url = new URL(requests[0]?.url ?? "");
    expect(url.searchParams.get("cwd")).toBe("/home/user/app");
    expect(url.searchParams.getAll("env")).toEqual(["DEBUG=1", "GREETING=hello world"]);
    expect(url.searchParams.get("timeout")).toBe("5");
    expect(await requests[0]?.text()).toBe("input");
  });
  await step("validates the timeout as 1 to 30 whole seconds", async () => {
    const { vm, requests } = await createVm(() =>
      sse(['event: exit\ndata: {"code":0,"timed_out":false}\n\n']),
    );

    await expect(vm.exec("true", { timeout: 0.999 })).rejects.toBeInstanceOf(RangeError);
    await expect(vm.exec("true", { timeout: 30.001 })).rejects.toBeInstanceOf(RangeError);
    expect(requests).toHaveLength(0);

    await vm.exec("true", { timeout: 1 });
    await vm.exec("true", { timeout: 30 });
    expect(new URL(requests[0]?.url ?? "").searchParams.get("timeout")).toBe("1");
    expect(new URL(requests[1]?.url ?? "").searchParams.get("timeout")).toBe("30");
  });
  await step("collects a program that exits non-zero or times out without throwing", async () => {
    const { vm } = await createVm(() =>
      sse([
        'event: stdout\ndata: "partial"\n\n' +
          'event: exit\ndata: {"code":124,"timed_out":true}\n\n',
      ]),
    );

    const result = await vm.exec("sleep 60", { timeout: 1 });

    expect(result).toEqual({
      exitCode: 124,
      stdout: "partial",
      stderr: "",
      timedOut: true,
    });
  });
  await step("is a function with a stream property", async () => {
    const { vm } = await createVm(() => sse([]));

    expect(typeof vm.exec).toBe("function");
    expect(typeof vm.exec.stream).toBe("function");
  });
  await step(
    "splits SSE across chunks, decodes UTF-8 across chunk boundaries and base64 chunks",
    async () => {
      const body =
        'event: stdout\ndata: "héllo"\n\n' +
        'event: stderr\ndata: {"encoding":"base64","data":"8J+YgA=="}\n\n' +
        'event: exit\ndata: {"code":0,"timed_out":false}\n\n';
      const bytes = new TextEncoder().encode(body);
      const accent = bytes.indexOf(0xc3) + 1;
      const chunks = [
        bytes.slice(0, 7),
        bytes.slice(7, accent),
        bytes.slice(accent, accent + 5),
        bytes.slice(accent + 5, 52),
        bytes.slice(52),
      ];
      const { vm } = await createVm(() => sse(chunks));

      const events = [];
      for await (const event of vm.exec.stream("true")) {
        events.push(event);
      }

      expect(events).toEqual([
        { type: "stdout", data: "héllo" },
        { type: "stderr", data: "😀" },
        { type: "exit", exitCode: 0, timedOut: false },
      ]);
    },
  );
  await step("raises stream_ended when the body ends without an exit event", async () => {
    const { vm } = await createVm(() => sse(['event: stdout\ndata: "cut"\n\n']));

    const events = [];
    let caught: unknown;
    try {
      for await (const event of vm.exec.stream("true")) {
        events.push(event);
      }
    } catch (error) {
      caught = error;
    }

    expect(events).toHaveLength(1);
    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(caught).toMatchObject({ status: 0, code: "stream_ended" });
  });
  await step("decodes a base64 stdout chunk", async () => {
    const chunk = JSON.stringify({ encoding: "base64", data: "aGk=" });
    const { vm } = await createVm(() =>
      sse([
        `event: stdout\ndata: ${chunk}\n\n`,
        'event: exit\ndata: {"code":0,"timed_out":false}\n\n',
      ]),
    );

    expect(await vm.exec("true")).toMatchObject({ stdout: "hi", exitCode: 0 });
  });
  await step("rejects an unknown chunk and an unknown exit event", async () => {
    const badChunk = await createVm(() => sse(['event: stdout\ndata: {"encoding":"utf16"}\n\n']));
    let chunkError: unknown;
    try {
      await badChunk.vm.exec("true");
    } catch (error) {
      chunkError = error;
    }
    expect(chunkError).toBeInstanceOf(SlashinfraError);
    expect(chunkError).toMatchObject({ status: 0, code: "invalid_response" });

    const badExit = await createVm(() =>
      sse(['event: exit\ndata: {"code":"three","timed_out":false}\n\n']),
    );
    let exitError: unknown;
    try {
      await badExit.vm.exec("true");
    } catch (error) {
      exitError = error;
    }
    expect(exitError).toBeInstanceOf(SlashinfraError);
    expect(exitError).toMatchObject({ status: 0, code: "invalid_response" });
  });
}, 60_000);
