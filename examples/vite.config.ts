import { defineConfig } from "vite-plus";

export default defineConfig({
  fmt: {
    printWidth: 120,
    ignorePatterns: ["*/index.html", "*/patches/**"],
  },
  lint: {
    ignorePatterns: ["*/patches/**"],
    categories: {
      correctness: "error",
      suspicious: "warn",
      perf: "warn",
    },
    rules: {
      "typescript/no-explicit-any": "error",
      "no-await-in-loop": "off",
    },
    options: {
      typeAware: true,
      typeCheck: true,
    },
  },
});
