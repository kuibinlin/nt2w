import { expect, test } from "@playwright/test";

import { SIGNED_OUT, signIn } from "./session";

// WI-006 C12: signing in and out, at both widths (one per project).

test.use({ storageState: SIGNED_OUT });

test("a page asks a signed-out person to sign in, then returns to it", async ({
  page,
}) => {
  await page.goto("/search?q=hello");

  await expect(page).toHaveURL("/login?next=%2Fsearch%3Fq%3Dhello");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();

  await signIn(page, "/search?q=hello");
  await expect(
    page
      .getByRole("navigation", { name: "Main" })
      .getByRole("link", { name: "Search" }),
  ).toHaveAttribute("aria-current", "page");
});

test("wrong details are refused without saying which was wrong", async ({
  page,
}) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("nobody");
  await page.getByLabel("Password", { exact: true }).fill("not the password");
  await page.getByRole("button", { name: "Sign in" }).click();

  // Within the page: Next.js keeps an empty alert of its own for route changes.
  await expect(page.getByRole("main").getByRole("alert")).toHaveText(
    "The username or password is incorrect.",
  );
  await expect(page).toHaveURL("/login");
  await expect(page.getByLabel("Username")).toHaveValue("nobody");
});

test("signing out returns to the Login page and ends the session", async ({
  page,
  context,
}) => {
  await page.goto("/login");
  await signIn(page);
  const sessionCookie = await context.cookies();

  await page.getByRole("button", { name: "Account" }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL("/login");

  // The old cookie, put back, no longer works: the session itself is gone.
  await context.addCookies(sessionCookie);
  await page.goto("/");
  await expect(page).toHaveURL("/login");
});

test("a failed sign-out says so and stays on the page", async ({ page }) => {
  await page.goto("/login");
  await signIn(page);
  await page.route("**/api/auth/logout", (route) =>
    route.fulfill({ status: 503 }),
  );

  await page.getByRole("button", { name: "Account" }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();

  await expect(
    page.getByRole("alert").filter({ hasText: "still signed in" }),
  ).toBeVisible();
  await expect(page).toHaveURL("/");
});

test("a link to another site is not followed after signing in", async ({
  page,
}) => {
  await page.goto("/login?next=//evil.example/");

  await signIn(page, "/");
});
