import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { SIGNED_OUT } from "./session";

// WI-004 C6: axe finds nothing at WCAG 2.2 A and AA, target size included, on
// every page the shell has, in both themes, at both widths (one per project).

const wcagTags = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const pages = [
  { name: "home", path: "/" },
  { name: "not found", path: "/search" },
  { name: "Channels", path: "/channels" },
];
const colourSchemes = ["light", "dark"] as const;

async function checkWithAxe(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(wcagTags).analyze();

  // A rule that did not run cannot fail; make sure the two that matter most did.
  const rulesThatRan = [
    ...results.passes,
    ...results.violations,
    ...results.incomplete,
  ].map((rule) => rule.id);
  expect(rulesThatRan).toContain("target-size");
  expect(rulesThatRan).toContain("color-contrast");

  expect(results.violations).toEqual([]);
}

for (const { name, path } of pages) {
  for (const colourScheme of colourSchemes) {
    test(`the ${name} page passes axe in ${colourScheme}`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: colourScheme });
      await page.goto(path);

      await checkWithAxe(page);
    });
  }
}

test.describe("signed out", () => {
  test.use({ storageState: SIGNED_OUT });

  for (const colourScheme of colourSchemes) {
    test(`the Login page passes axe in ${colourScheme}, also with an error shown`, async ({
      page,
    }) => {
      await page.emulateMedia({ colorScheme: colourScheme });
      await page.goto("/login");
      await checkWithAxe(page);

      await page.getByRole("button", { name: "Sign in" }).click();
      await expect(page.getByText("Enter your username.")).toBeVisible();
      await checkWithAxe(page);
    });
  }
});

for (const colourScheme of colourSchemes) {
  test(`the open account menu passes axe in ${colourScheme}`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: colourScheme });
    await page.goto("/");
    await page.getByRole("button", { name: "Account" }).click();
    await expect(page.getByRole("menu")).toBeVisible();
    // Measure the menu as it stays, not half-way through fading in.
    await page
      .getByRole("menu")
      .evaluate((menu) =>
        Promise.all(
          menu.getAnimations().map((animation) => animation.finished),
        ),
      );

    await checkWithAxe(page);
  });
}
