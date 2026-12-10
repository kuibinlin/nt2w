import { expect, test } from "@playwright/test";

import { checkWithAxe, finishAnimations } from "./axe";
import { SIGNED_OUT } from "./session";

// WI-004 C6: axe finds nothing at WCAG 2.2 A and AA, target size included, on
// every page the shell has, in both themes, at both widths (one per project).
// WI-010 C9, C10: and on the Admin, Change password and Request an account pages.
// WI-026 C3: and on the Admin jobs page. WI-029 C12 (UX-085): and on the Admin
// page of channels no one follows.

const pages = [
  { name: "home", path: "/" },
  { name: "not found", path: "/no-such-page" },
  { name: "Search", path: "/search" },
  { name: "Channels", path: "/channels" },
  { name: "Notifications", path: "/notifications" },
  { name: "Admin", path: "/admin" },
  { name: "Admin jobs", path: "/admin/jobs" },
  { name: "Admin channels", path: "/admin/channels" },
  { name: "Change password", path: "/change-password" },
];
const colourSchemes = ["light", "dark"] as const;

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

    test(`the Request an account page passes axe in ${colourScheme}, also with errors shown`, async ({
      page,
    }) => {
      await page.emulateMedia({ colorScheme: colourScheme });
      await page.goto("/register");
      await checkWithAxe(page);

      await page.getByRole("button", { name: "Request an account" }).click();
      await expect(page.getByText("Enter an email address")).toBeVisible();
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
    await finishAnimations(page);

    await checkWithAxe(page);
  });
}
