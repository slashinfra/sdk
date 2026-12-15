import { defineConfig } from "vite-plus";

export default defineConfig({
  fmt: {
    ignorePatterns: ["dist/**", "api/**", "CHANGELOG.md"],
  },
  lint: {
    ignorePatterns: ["dist/**", "src/generated/**", "api/**"],
    categories: {
      correctness: "error",
      suspicious: "error",
      perf: "error",
      pedantic: "warn",
    },
    rules: {
      "typescript/no-explicit-any": "error",
      "no-await-in-loop": "off",
      "typescript/consistent-type-imports": "error",
      "typescript/explicit-module-boundary-types": "error",
      "typescript/no-floating-promises": "error",
      "typescript/switch-exhaustiveness-check": "error",
      "import/no-cycle": "error",
      "max-lines": ["error", { max: 800 }],
      "max-lines-per-function": "off",
      "max-classes-per-file": "off",
      "typescript/prefer-readonly-parameter-types": "off",
      "require-await": "off",
      "typescript/require-await": "off",
      "unicorn/no-array-callback-reference": "off",
    },
    overrides: [
      {
        files: ["src/**"],
        rules: {
          "no-console": "error",
        },
      },
      {
        files: ["src/http.ts", "test/browser.test.ts"],
        rules: {
          "typescript/no-unsafe-type-assertion": "off",
        },
      },
    ],
    options: {
      typeAware: true,
      typeCheck: true,
    },
  },
  test: {
    include: ["test/**/*.test.ts"],
    coverage: {
      provider: "v8",
      include: ["src/**"],
      exclude: ["src/generated/**"],
      thresholds: {
        lines: 80,
        branches: 80,
      },
    },
  },
  pack: [
    {
      name: "index",
      entry: ["src/index.ts"],
      format: ["esm", "cjs"],
      dts: true,
      fixedExtension: false,
      platform: "neutral",
      clean: true,
      deps: { dts: { neverBundle: [/generated\/api/u] } },
    },
    {
      name: "api",
      entry: { "generated/api": "src/generated/api.ts" },
      dtsOnly: true,
      fixedExtension: false,
      platform: "neutral",
      clean: false,
    },
    {
      name: "browser",
      entry: ["src/browser.ts"],
      format: ["esm", "cjs"],
      dts: true,
      fixedExtension: false,
      platform: "browser",
      inputOptions: { platform: "browser" },
      clean: false,
    },
  ],
});
