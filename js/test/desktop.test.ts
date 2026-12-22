import { expect, it } from "vitest";

import { Browser } from "../src/svm/desktop.js";
import type { Exec } from "../src/index.js";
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

function programOf(request: Request): string {
  return new URL(request.url).pathname;
}

it("runs the desktop scenarios", async () => {
  await step("starts, stops and links the desktop", async () => {
    const { vm, requests } = await createVm((request) => {
      const path = new URL(request.url).pathname;
      if (path.endsWith("/ports/6080/url")) {
        return json({
          url: "https://6080-6f1c0f0e8a.slashinfra.dev/?si_access=tok",
          expires_at: 1767229200000,
        });
      }
      return execText("Desktop: https://6080-6f1c0f0e8a.slashinfra.dev/vnc.html\n");
    });

    await vm.desktop.start();
    await vm.desktop.start({ width: 1600, height: 900 });
    await vm.desktop.stop();
    const view = await vm.desktop.link({ ttl: 3600 });

    expect(view.expiresAt).toBe(1767229200000);
    const viewUrl = new URL(view.url);
    expect(viewUrl.pathname).toBe("/vnc.html");
    expect(viewUrl.searchParams.get("autoconnect")).toBe("1");
    expect(viewUrl.searchParams.get("resize")).toBe("remote");
    expect(viewUrl.searchParams.get("si_access")).toBe("tok");

    const execs = requests.filter((request) => programOf(request) === "/usr/bin/desktop");
    expect(execs.map(argsOf)).toEqual([["start"], ["start", "1600x900"], ["stop"]]);
    const presign = requests.find((request) =>
      new URL(request.url).pathname.endsWith("/ports/6080/url"),
    );
    expect(await presign?.json()).toEqual({ ttl_s: 3600 });
  });
  await step("sends input commands with the exact argv", async () => {
    const { vm, requests } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "cursor") {
        return execText('{"x":500,"y":300}\n');
      }
      if (args[0] === "launch") {
        return execText("4242\n");
      }
      return execText("");
    });

    await vm.desktop.click(500, 300);
    await vm.desktop.click(500, 300, { button: "right", double: true });
    await vm.desktop.move(10, 20);
    await vm.desktop.drag([100, 100], [400, 300]);
    await vm.desktop.scroll({ dy: 3 });
    await vm.desktop.scroll({ dx: -1, dy: 2 });
    await vm.desktop.type("Hello");
    await vm.desktop.press(["ctrl", "l"]);
    const cursor = await vm.desktop.cursor();
    const pid = await vm.desktop.launch(["xterm"]);
    const pid2 = await vm.desktop.launch("xterm -ls");

    expect(cursor).toEqual({ x: 500, y: 300 });
    expect(pid).toBe(4242);
    expect(pid2).toBe(4242);
    expect(requests.map(argsOf)).toEqual([
      ["click", "500", "300"],
      ["click", "500", "300", "--button", "right", "--double"],
      ["move", "10", "20"],
      ["drag", "100", "100", "400", "300"],
      ["scroll", "--dy", "3"],
      ["scroll", "--dx", "-1", "--dy", "2"],
      ["type", "Hello"],
      ["key", "ctrl", "l"],
      ["cursor"],
      ["launch", "--", "xterm"],
      ["launch", "--", "/bin/bash", "-c", "xterm -ls"],
    ]);
  });
  await step("validates start size, scroll steps and press keys before a request", async () => {
    const { vm, requests } = await createVm(() => execText(""));

    await expect(vm.desktop.start({ width: 1280 })).rejects.toBeInstanceOf(RangeError);
    await expect(vm.desktop.scroll({})).rejects.toBeInstanceOf(RangeError);
    await expect(vm.desktop.press([])).rejects.toBeInstanceOf(RangeError);
    expect(requests).toHaveLength(0);
  });
  await step("surfaces a desktop failure with its message", async () => {
    const { vm } = await createVm(() => execError("desktop: not started; run desktop start\n", 1));

    await expect(vm.desktop.click(1, 2)).rejects.toMatchObject({
      code: "desktop_failed",
      summary: "desktop: not started; run desktop start",
    });
  });
  await step("screenshots to a file, reads the bytes and removes the file", async () => {
    const png = new Uint8Array([137, 80, 78, 71]);
    const { vm, requests } = await createVm((request) => {
      const path = new URL(request.url).pathname;
      if (path.startsWith("/tmp/si-screenshot-")) {
        return new Response(png, { headers: { "content-type": "image/png" } });
      }
      return execText("");
    });

    const bytes = await vm.desktop.screenshot();

    expect(bytes).toEqual(png);
    const shot = argsOf(requests[0]!);
    expect(shot[0]).toBe("screenshot");
    expect(shot[1]).toMatch(/^\/tmp\/si-screenshot-[0-9a-f-]+\.png$/u);
    expect(new URL(requests[1]?.url ?? "").pathname).toBe(shot[1]);
    expect(argsOf(requests[2]!)).toEqual(["rm", "-f", shot[1]]);
  });
  await step("parses the cdp and mcp addresses the guest program prints", async () => {
    const { vm, requests } = await createVm((request) => {
      const args = argsOf(request);
      if (args[0] === "cdp") {
        return execText(
          "Chromium DevTools protocol: https://9222-6f1c0f0e8a.slashinfra.dev\n" +
            "  playwright: chromium.connectOverCDP('https://9222-6f1c0f0e8a.slashinfra.dev')\n",
        );
      }
      if (args[0] === "mcp") {
        return execText(
          "Playwright MCP (streamable HTTP): https://8931-6f1c0f0e8a.slashinfra.dev/mcp\n",
        );
      }
      return execText("browser: stopped\n");
    });

    const cdp = await vm.browser.cdp();
    const headed = await vm.browser.cdp({ headed: true });
    const mcp = await vm.browser.mcp();
    await vm.browser.stop();

    expect(cdp).toEqual({ url: "https://9222-6f1c0f0e8a.slashinfra.dev" });
    expect(headed).toEqual({ url: "https://9222-6f1c0f0e8a.slashinfra.dev" });
    expect(mcp).toEqual({ url: "https://8931-6f1c0f0e8a.slashinfra.dev/mcp" });
    expect(requests.map(argsOf)).toEqual([["cdp"], ["cdp", "--headed"], ["mcp"], ["stop"]]);
    for (const request of requests) {
      expect(programOf(request)).toBe("/usr/bin/browser");
    }
  });
  await step("connects Playwright to the rewritten CDP websocket address", async () => {
    const seen: {
      argv?: string[];
      fetchUrl?: string;
      fetchHeaders?: Headers;
      wsUrl?: string;
      wsOptions?: unknown;
    } = {};
    const exec: Exec = Object.assign(
      async (command: string | string[]) => {
        seen.argv = Array.isArray(command) ? command : [command];
        return {
          exitCode: 0,
          stdout: "Chromium DevTools protocol: https://9222-6f1c0f0e8a.slashinfra.dev\n",
          stderr: "",
          timedOut: false,
        };
      },
      {
        stream: () => {
          throw new Error("unused");
        },
      },
    );
    const fakeBrowser = { name: "fake-browser" };
    const browser = new Browser(
      {
        exec,
        token: async () => "si_test",
        fetch: async (input, init) => {
          seen.fetchUrl =
            input instanceof Request ? input.url : input instanceof URL ? input.href : input;
          seen.fetchHeaders = new Headers(init?.headers);
          return json({ webSocketDebuggerUrl: "ws://localhost:9222/devtools/browser/abc123" });
        },
      },
      async () => ({
        chromium: {
          connectOverCDP: async (url: string, options: unknown) => {
            seen.wsUrl = url;
            seen.wsOptions = options;
            return fakeBrowser;
          },
        },
      }),
    );

    const connected = await browser.connect({ headed: true });

    expect(connected).toBe(fakeBrowser);
    expect(seen.argv).toEqual(["/usr/bin/browser", "cdp", "--headed"]);
    expect(seen.fetchUrl).toBe("https://9222-6f1c0f0e8a.slashinfra.dev/json/version");
    expect(seen.fetchHeaders?.get("x-si-authorization")).toBe("Bearer si_test");
    expect(seen.wsUrl).toBe("wss://9222-6f1c0f0e8a.slashinfra.dev/devtools/browser/abc123");
    expect(seen.wsOptions).toEqual({
      headers: {
        Authorization: "Bearer si_test",
        "X-Si-Authorization": "Bearer si_test",
      },
    });
  });
  await step("names playwright-core when it is not installed", async () => {
    const exec: Exec = Object.assign(
      async () => ({
        exitCode: 0,
        stdout: "Chromium DevTools protocol: https://9222-6f1c0f0e8a.slashinfra.dev\n",
        stderr: "",
        timedOut: false,
      }),
      {
        stream: () => {
          throw new Error("unused");
        },
      },
    );
    const browser = new Browser(
      {
        exec,
        token: async () => "si_test",
        fetch: async () =>
          json({ webSocketDebuggerUrl: "ws://localhost:9222/devtools/browser/abc123" }),
      },
      async () => {
        throw new Error("Cannot find module 'playwright-core'");
      },
    );

    await expect(browser.connect()).rejects.toThrow(/playwright-core/u);
  });
}, 60_000);
