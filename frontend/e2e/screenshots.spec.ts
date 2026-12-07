import { test, type Page } from "@playwright/test";

import { SIGNED_OUT } from "./session";

// Screenshots for looking at, not for comparing: `make screenshots` writes them
// to frontend/screenshots/ (not committed), named page-width-theme-position.
// Each is one screen, as a person sees it: a full-page capture would draw the
// phone's fixed navigation bar in the middle of the page.

const pages = [
  { name: "home", path: "/" },
  { name: "not-found", path: "/channels" },
];

async function capture(page: Page, file: string) {
  await page.screenshot({
    path: `screenshots/${file}.png`,
    animations: "disabled",
  });
}

test.describe("signed out", () => {
  test.use({ storageState: SIGNED_OUT });

  for (const colourScheme of ["light", "dark"] as const) {
    test(
      `login in ${colourScheme}`,
      { tag: "@screenshot" },
      async ({ page }, testInfo) => {
        const prefix = `login-${testInfo.project.name}-${colourScheme}`;
        await page.emulateMedia({ colorScheme: colourScheme });
        await page.goto("/login");
        await capture(page, prefix);

        // A name per screenshot, so that the attempt limit is never reached.
        await page.getByLabel("Username").fill(`nobody-${prefix}`);
        await page
          .getByLabel("Password", { exact: true })
          .fill("not the password");
        await page.getByRole("button", { name: "Sign in" }).click();
        await page.getByRole("main").getByRole("alert").waitFor();
        await capture(page, `${prefix}-refused`);
      },
    );
  }
});

for (const colourScheme of ["light", "dark"] as const) {
  for (const { name, path } of pages) {
    test(
      `${name} in ${colourScheme}`,
      { tag: "@screenshot" },
      async ({ page }, testInfo) => {
        const prefix = `${name}-${testInfo.project.name}-${colourScheme}`;
        await page.emulateMedia({ colorScheme: colourScheme });
        await page.goto(path);
        await capture(page, `${prefix}-top`);

        await page.evaluate(() =>
          window.scrollTo(0, document.body.scrollHeight),
        );
        await capture(page, `${prefix}-end`);
      },
    );
  }

  test(
    `account menu in ${colourScheme}`,
    { tag: "@screenshot" },
    async ({ page }, testInfo) => {
      await page.emulateMedia({ colorScheme: colourScheme });
      await page.goto("/");
      await page.getByRole("button", { name: "Account" }).click();
      await page.getByRole("menu").waitFor();
      await capture(
        page,
        `account-menu-${testInfo.project.name}-${colourScheme}`,
      );
    },
  );
}
