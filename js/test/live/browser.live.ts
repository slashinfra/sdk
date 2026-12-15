import { expect, it } from "vitest";
import { commands } from "vitest/browser";

import { Svm } from "../../src/browser.js";

declare const SI_LIVE_TEST: boolean;

declare module "vitest/browser" {
  interface BrowserCommands {
    createGrant(): Promise<{ id: string; url: string }>;
    deleteSvm(id: string): Promise<void>;
  }
}

const live = SI_LIVE_TEST ? it : it.skip;

live("execs, reads a file and opens a terminal from a foreign origin", async () => {
  const { id, url } = await commands.createGrant();
  try {
    const vm = Svm.fromGrant(url);

    const result = await vm.exec("echo hi");
    expect(result.stdout).toBe("hi\n");

    const path = "/home/user/browser-live.txt";
    await vm.files.write(path, "hello from the browser");
    expect(await vm.files.read(path)).toBe("hello from the browser");

    const socket = vm.terminalSocket({ program: "/bin/bash", cols: 80, rows: 24 });
    const output = new Promise<string>((resolve, reject) => {
      let text = "";
      const timer = setTimeout(() => {
        reject(new Error(`The terminal sent no output: ${JSON.stringify(text)}`));
      }, 30_000);
      socket.onData((bytes) => {
        text += new TextDecoder().decode(bytes);
        if (text.includes("ok")) {
          clearTimeout(timer);
          resolve(text);
        }
      });
      socket.onClose((reason) => {
        clearTimeout(timer);
        reject(new Error(`The terminal closed before output: ${reason}`));
      });
    });
    socket.send("echo ok\r");
    try {
      await expect(output).resolves.toContain("ok");
    } finally {
      socket.close();
    }
  } finally {
    await commands.deleteSvm(id);
  }
});
