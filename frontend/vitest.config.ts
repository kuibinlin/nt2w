import { fileURLToPath } from "node:url";

import { defineConfig } from "vitest/config";

export default defineConfig({
  // The same "@/" alias as tsconfig.json.
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  test: {
    include: ["src/**/*.test.ts", "src/**/*.test.tsx"],
    // A browser-like DOM for component tests. The browser tests in e2e/ run
    // separately, in Playwright.
    environment: "jsdom",
    setupFiles: ["./vitest.setup.ts"],
  },
});
