import { defineConfig } from "@playwright/test";

import { SESSION_FILE } from "./e2e/session";

/**
 * Browser tests and screenshots of the pages, at phone and desktop widths.
 *
 * Run them with `make browser-test` and `make screenshots`: scripts/browser-test.sh
 * starts a stack of its own with a made-up administrator and runs Playwright
 * in its official image, so no browser is installed on the host. The "sign in"
 * project signs in once; the others start signed in, with its session.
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
    { name: "sign in", testMatch: /sign-in\.setup\.ts/ },
    {
      name: "phone",
      dependencies: ["sign in"],
      grepInvert: /@scroll-bars/,
      use: {
        storageState: SESSION_FILE,
        viewport: { width: 375, height: 812 },
        deviceScaleFactor: 2,
        isMobile: true,
        hasTouch: true,
      },
    },
    {
      name: "desktop",
      dependencies: ["sign in"],
      grepInvert: /@scroll-bars/,
      use: {
        storageState: SESSION_FILE,
        viewport: { width: 1440, height: 900 },
      },
    },
    {
      // Scroll bars that take room, as on a desktop with a mouse. Playwright
      // hides them by default, which would hide a page that shifts sideways.
      name: "desktop with scroll bars",
      dependencies: ["sign in"],
      grep: /@scroll-bars/,
      use: {
        storageState: SESSION_FILE,
        viewport: { width: 1440, height: 900 },
        launchOptions: { ignoreDefaultArgs: ["--hide-scrollbars"] },
      },
    },
  ],
});
