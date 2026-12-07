import { expect, type Page } from "@playwright/test";

/** The browser session the tests share, written by sign-in.setup.ts (not committed). */
export const SESSION_FILE = "e2e/.session.json";

/** For tests that must start signed out. */
export const SIGNED_OUT = { cookies: [], origins: [] };

/** Sign in as the made-up administrator scripts/browser-test.sh creates. */
export async function signIn(page: Page, next = "/") {
  await page
    .getByLabel("Username")
    .fill(process.env.N2WATCH_BROWSER_TEST_USERNAME ?? "");
  await page
    .getByLabel("Password", { exact: true })
    .fill(process.env.N2WATCH_BROWSER_TEST_PASSWORD ?? "");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(next);
}
