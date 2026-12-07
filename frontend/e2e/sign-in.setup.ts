import { test as setup } from "@playwright/test";

import { SESSION_FILE, signIn } from "./session";

setup("sign in", async ({ page }) => {
  await page.goto("/login");
  await signIn(page);
  await page.context().storageState({ path: SESSION_FILE });
});
