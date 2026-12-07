import { test, type Page } from "@playwright/test";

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
