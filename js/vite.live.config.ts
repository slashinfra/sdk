import { playwright } from "@vitest/browser-playwright";
import { defineConfig } from "vite-plus";

import { createGrant, deleteSvm } from "./test/live/browser.commands.js";

const live = process.env.SI_API_KEY !== undefined && process.env.SI_BASE_URL !== undefined;

export default defineConfig({
  define: {
    SI_LIVE_TEST: JSON.stringify(live),
  },
  test: {
    include: ["test/live/browser.live.ts"],
    testTimeout: 60_000,
    browser: {
      enabled: true,
      headless: true,
      screenshotFailures: false,
      provider: playwright(),
      instances: [{ browser: "chromium" }],
      commands: {
        createGrant: () => createGrant(),
        deleteSvm: (_context, id: string) => deleteSvm(id),
      },
    },
  },
});
