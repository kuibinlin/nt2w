import { defineConfig } from "@playwright/test";

/**
 * Browser tests and screenshots of the pages, at phone and desktop widths.
 *
 * Run them with `make browser-test` and `make screenshots`: scripts/browser-test.sh
 * starts the frontend image and runs Playwright in its official image, so no
 * browser is installed on the host.
 */
export default defineConfig({
  testDir: "e2e",
  forbidOnly: true,
  reporter: "list",
  use: {
    baseURL: process.env.N2WATCH_BROWSER_TEST_URL ?? "http://127.0.0.1:3000",
    browserName: "chromium",
  },
  projects: [
    {
      name: "phone",
      use: {
        viewport: { width: 375, height: 812 },
        deviceScaleFactor: 2,
        isMobile: true,
        hasTouch: true,
      },
    },
    {
      name: "desktop",
      use: { viewport: { width: 1440, height: 900 } },
    },
  ],
});
