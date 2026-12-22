import { step } from "../helpers.js";
import { describe, expect, it } from "vitest";

import { PreconditionFailedError, Slashinfra, type Svm } from "../../src/index.js";

const enabled = process.env.SI_API_KEY !== undefined && process.env.SI_BASE_URL !== undefined;
const live = enabled ? describe : describe.skip;

let counter = 0;

function unique(prefix: string): string {
  counter += 1;
  return `${prefix}-${Date.now().toString(36)}-${counter}`.toLowerCase();
}

// An agent answers only where it is signed in: SI_LIVE_AGENT_BASE names a VM with Claude Code signed in, and the test forks it.

async function waitForScreenshotChange(
  vm: Svm,
  before: Uint8Array,
  timeout: number,
): Promise<boolean> {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    const current = await vm.desktop.screenshot();
    if (Buffer.compare(current, before) !== 0) {
      return true;
    }
    await new Promise((resolve) => {
      setTimeout(resolve, 250);
    });
  }
  return false;
}

async function poll(url: string, timeout: number): Promise<Response> {
  const deadline = Date.now() + timeout;
  let lastError: unknown;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(url);
      if (response.ok) {
        return response;
      }
      lastError = new Error(`HTTP ${response.status}`);
    } catch (error) {
      lastError = error;
    }
    await new Promise((resolve) => {
      setTimeout(resolve, 1000);
    });
  }
  throw lastError instanceof Error ? lastError : new Error("The preview did not answer.");
}

live("live SDK", () => {
  it("runs the live SDK scenarios", async () => {
    await step("gets or creates an SVM by name", async () => {
      const si = new Slashinfra();
      const name = unique("live-get");
      let vm: Svm | undefined;
      try {
        vm = await si.svms.create({ name });
        const again = await si.svms.getOrCreate({ name });
        expect(again.id).toBe(vm.id);
      } finally {
        await vm?.delete();
      }
    });
    await step("execs a string and a list with exit, stdout and stderr", async () => {
      const si = new Slashinfra();
      const vm = await si.svms.create({ name: unique("live-exec") });
      try {
        const string = await vm.exec('printf "out"; printf "err" >&2; exit 3');
        expect(string).toMatchObject({
          exitCode: 3,
          stdout: "out",
          stderr: "err",
          timedOut: false,
        });

        const list = await vm.exec(["printf", "list"]);
        expect(list).toMatchObject({ exitCode: 0, stdout: "list" });
      } finally {
        await vm.delete();
      }
    });
    await step("streams events in order and ends with exit", async () => {
      const si = new Slashinfra();
      const vm = await si.svms.create({ name: unique("live-stream") });
      try {
        const events = [];
        for await (const event of vm.exec.stream('printf "a"; printf "b" >&2; exit 0')) {
          events.push(event);
        }
        expect(events.at(-1)).toEqual({ type: "exit", exitCode: 0, timedOut: false });
        expect(events.some((event) => event.type === "stdout" && event.data === "a")).toBe(true);
        expect(events.some((event) => event.type === "stderr" && event.data === "b")).toBe(true);
      } finally {
        await vm.delete();
      }
    });
    await step("runs a coding agent and ends done with text", async () => {
      if (process.env.SI_LIVE_AGENT_BASE === undefined) return;

      const si = new Slashinfra();
      const vm = await si.svms.create({
        name: unique("live-agent"),
        fork_of: process.env.SI_LIVE_AGENT_BASE,
      });
      try {
        const run = await vm.agents.run({ agent: "claude", prompt: "Say hi in one word." });
        const events = [];
        for await (const event of run.events()) {
          events.push(event);
        }
        const result = await run.wait();
        expect(result.exitCode).toBe(0);
        expect(result.session).toBe(run.session);
        expect(events.some((event) => event.type === "text")).toBe(true);
        expect(events.at(-1)).toEqual({ type: "done", session: result.session, exitCode: 0 });
      } finally {
        await vm.delete();
      }
    });
    await step("writes, reads and refuses a stale If-Match", async () => {
      const si = new Slashinfra();
      const vm = await si.svms.create({ name: unique("live-files") });
      const path = "/home/user/sdk-live.txt";
      try {
        await vm.files.write(path, "one");
        const file = await vm.files.get(path);
        expect(file.text()).toBe("one");
        expect(file.etag).not.toBeNull();

        await vm.files.write(path, "two", { ifMatch: file.etag ?? "" });
        let caught: unknown;
        try {
          await vm.files.write(path, "three", { ifMatch: file.etag ?? "" });
        } catch (error) {
          caught = error;
        }
        expect(caught).toBeInstanceOf(PreconditionFailedError);
        expect(await vm.files.read(path)).toBe("two");
      } finally {
        await vm.delete();
      }
    });
    await step("waits for a job and reads its log", async () => {
      const si = new Slashinfra();
      const vm = await si.svms.create({ name: unique("live-job") });
      try {
        const job = await vm.jobs.start("sleep 0.2; echo done");
        const result = await job.wait({ timeout: 60 });
        expect(result).toEqual({ exitCode: 0, state: "exited" });
        expect(await job.logs()).toContain("done");
      } finally {
        await vm.delete();
      }
    });
    await step("opens a port and answers on its preview URL", async () => {
      const si = new Slashinfra();
      const vm = await si.svms.create({ name: unique("live-port") });
      const job = await vm.jobs.start("python3 -m http.server 3000 --bind 0.0.0.0");
      try {
        const preview = await vm.ports.open(3000, { access: "public" });
        const response = await poll(preview.url, 60_000);
        expect(response.ok).toBe(true);
      } finally {
        await vm.ports.close(3000);
        await job.kill();
        await vm.delete();
      }
      // Longer than the 60 s poll of the preview URL, which the default 5 s test timeout cuts short.
    });
    await step("limits a grant to its path scope", async () => {
      const si = new Slashinfra();
      const vm = await si.svms.create({ name: unique("live-grant") });
      try {
        await vm.exec("mkdir -p /home/user/allowed");
        await vm.files.write("/home/user/allowed/ok.txt", "ok");
        await vm.files.write("/home/user/secret.txt", "secret");
        const grant = await vm.grants.create({
          methods: ["GET"],
          paths: ["/home/user/allowed/**"],
          ttl: 600,
        });
        const token = new URL(grant.url).searchParams.get("si_access");
        expect(token).not.toBeNull();

        // The token travels in a header: a grant URL is only for a page navigation, which the gate turns into a fragment and a cookie.
        const headers = { "x-si-authorization": `Bearer ${token ?? ""}` };
        const inside = new URL("/home/user/allowed/ok.txt", vm.url);
        const outside = new URL("/home/user/secret.txt", vm.url);

        expect((await fetch(inside, { headers })).status).toBe(200);
        expect((await fetch(outside, { headers })).status).toBe(403);
      } finally {
        await vm.delete();
      }
    });
    await step("keeps a terminal across detach and reattach", async () => {
      const si = new Slashinfra();
      const vm = await si.svms.create({ name: unique("live-terminal") });
      let terminal: Awaited<ReturnType<typeof vm.terminals.create>> | undefined;
      try {
        terminal = await vm.terminals.create({ name: "dev" });
        await terminal.send("echo hi");
        await terminal.wait({ output: "hi", timeout: 30 });
        const first = await vm.terminals.attach("dev");
        first.close();
        const second = await vm.terminals.attach("dev");
        second.close();
        expect(await terminal.read()).toContain("hi");
        expect((await vm.terminals.get("dev")).info.state).toBe("running");
      } finally {
        await terminal?.kill().catch(() => {});
        await terminal?.remove().catch(() => {});
        await vm.delete();
      }
      // A create, a terminal start and two attaches take longer than the default 5 s test timeout.
    });
    await step("drives the desktop and connects a headed browser", async () => {
      const si = new Slashinfra();
      const vm = await si.svms.create({
        name: unique("live-desktop"),
        toolsets: ["desktop", "browser"],
      });
      try {
        await vm.desktop.start({ width: 1024, height: 768 });
        const before = await vm.desktop.screenshot();
        const pid = await vm.desktop.launch(["xterm"]);
        expect(pid).toBeGreaterThan(0);
        const changed = await waitForScreenshotChange(vm, before, 3000);
        expect(changed).toBe(true);
        await vm.desktop.type("echo ok");
        await vm.desktop.press(["enter"]);
        const png = await vm.desktop.screenshot();
        expect(Array.from(png.subarray(0, 4))).toEqual([137, 80, 78, 71]);
        const view = new DataView(png.buffer, png.byteOffset, png.byteLength);
        expect(view.getUint32(16)).toBe(1024);
        expect(view.getUint32(20)).toBe(768);

        const browser = await vm.browser.connect({ headed: true });
        const page = await browser.newPage();
        await page.goto("data:text/html,<title>live-ok</title>");
        expect(await page.title()).toBe("live-ok");
      } finally {
        await vm.desktop.stop().catch(() => {});
        await vm.browser.stop().catch(() => {});
        await vm.delete();
      }
      // Longer than the desktop start, the screenshot poll and the headed connect.
    });
    await step("lists past one page", async () => {
      const si = new Slashinfra();
      const label = { live: unique("page") };
      const first = await si.svms.create({ name: unique("live-page-a"), labels: label });
      const second = await si.svms.create({ name: unique("live-page-b"), labels: label });
      try {
        const names: (string | null)[] = [];
        for await (const vm of si.svms.list({ label, limit: 1 })) {
          names.push(vm.name);
        }
        expect(names).toContain(first.name);
        expect(names).toContain(second.name);
      } finally {
        await first.delete();
        await second.delete();
      }
    });
  }, 600_000);
});
