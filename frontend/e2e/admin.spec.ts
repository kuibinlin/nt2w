import {
  expect,
  test,
  type Browser,
  type Page,
  type TestInfo,
} from "@playwright/test";

import { checkWithAxe, finishAnimations } from "./axe";
import { SIGNED_OUT } from "./session";

// WI-010: administering accounts, at phone and desktop widths (one per
// project). The administrator is the shared browser-test session; each new
// person gets a browser of their own, at the same width.

const PASSWORD = "a passphrase of my own choosing";

/** A username no other test, project or earlier run uses. */
function uniqueName(prefix: string, testInfo: TestInfo) {
  return `${prefix}-${testInfo.project.name}-${Date.now().toString(36)}`;
}

/** A signed-out browser at the same width as the project's. */
async function anotherPerson(browser: Browser, testInfo: TestInfo) {
  const { baseURL, viewport, isMobile, hasTouch, deviceScaleFactor } =
    testInfo.project.use;
  const context = await browser.newContext({
    baseURL,
    viewport,
    isMobile,
    hasTouch,
    deviceScaleFactor,
    storageState: SIGNED_OUT,
  });
  return context.newPage();
}

function mainNavigation(page: Page) {
  return page.getByRole("navigation", { name: "Main" });
}

async function signInWith(page: Page, username: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

test("an account an administrator creates must choose its own password, and sees no Admin (C5, C8)", async ({
  page,
  browser,
}, testInfo) => {
  const username = uniqueName("carol", testInfo);
  await page.goto("/admin");
  const create = page.getByRole("region", { name: "Create an account" });
  await create.getByLabel("Username").fill(username);
  await create.getByLabel("Email").fill(`${username}@example.org`);
  await create.getByRole("button", { name: "Create account" }).click();

  const shown = page.getByLabel(`Temporary password for ${username}`);
  const temporaryPassword = (await shown.textContent()) ?? "";
  expect(temporaryPassword.length).toBeGreaterThanOrEqual(16);
  // Focus moves to it, so that it is neither off screen nor unannounced.
  await expect(
    page.getByText(`Temporary password for ${username}`),
  ).toBeFocused();
  await expect(page.getByText("It will not be shown again")).toBeVisible();
  await checkWithAxe(page);
  await page.getByRole("button", { name: "Done, I have passed it on" }).click();
  await expect(shown).toBeHidden();

  const carol = await anotherPerson(browser, testInfo);
  await signInWith(carol, username, temporaryPassword);
  await expect(carol).toHaveURL("/change-password");
  await expect(
    carol.getByRole("heading", { name: "Choose your own password" }),
  ).toBeVisible();
  // Every other page sends them back here until they have chosen.
  await carol.goto("/search");
  await expect(carol).toHaveURL("/change-password?next=%2Fsearch");
  await checkWithAxe(carol);

  await carol
    .getByLabel("Temporary password", { exact: true })
    .fill(temporaryPassword);
  await carol.getByLabel("New password", { exact: true }).fill(PASSWORD);
  await carol.getByLabel("New password again", { exact: true }).fill(PASSWORD);
  await carol.getByRole("button", { name: "Change password" }).click();
  await expect(carol).toHaveURL("/search");

  // WI-006: a regular user is not offered Admin.
  await mainNavigation(carol).getByRole("button", { name: "Account" }).click();
  const items = carol.getByRole("menu").getByRole("menuitem");
  await expect(items.filter({ hasText: "Change password" })).toHaveCount(1);
  await expect(items.filter({ hasText: "Admin" })).toHaveCount(0);
  // And if they go there anyway, the API refuses them.
  await carol.goto("/admin");
  await expect(
    carol.getByRole("heading", {
      name: "Only administrators can open this page",
    }),
  ).toBeVisible();
  await expect(carol.getByText(username)).toHaveCount(0);
  // UX-085: nor the channels no one follows, on their own Admin page.
  await carol.goto("/admin/channels");
  await expect(
    carol.getByRole("heading", {
      name: "Only administrators can open this page",
    }),
  ).toBeVisible();
  await expect(
    carol.getByRole("heading", { name: /^Channels no one follows/ }),
  ).toHaveCount(0);
  await carol.context().close();
});

test("a request for an account waits, and approving it takes three actions from signing in (C6, C9, T8)", async ({
  page,
  browser,
}, testInfo) => {
  const username = uniqueName("dave", testInfo);
  const dave = await anotherPerson(browser, testInfo);
  await dave.goto("/login");
  await dave.getByRole("link", { name: "Request an account" }).click();
  await expect(dave).toHaveURL("/register");
  await dave.getByLabel("Username").fill(username);
  await dave.getByLabel("Email").fill(`${username}@example.org`);
  await dave.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await dave.getByRole("button", { name: "Request an account" }).click();
  await expect(dave.getByRole("status")).toContainText("Your request is sent");
  await signInWith(dave, username, PASSWORD);
  await expect(dave.getByRole("main").getByRole("alert")).toHaveText(
    "This account is waiting for an administrator's approval. Try again later.",
  );

  // The administrator, from the feed: Account, Admin, Approve.
  await page.goto("/");
  await mainNavigation(page)
    .getByRole("button", {
      name: /^Account ?, \d+ accounts? waiting for approval$/,
    })
    .click();
  await page.getByRole("menuitem", { name: /^Admin \d+ waiting$/ }).click();
  const waiting = page.getByRole("region", { name: /^Waiting for approval/ });
  await expect(waiting.getByText(username, { exact: true })).toBeVisible();
  const row = waiting.getByRole("listitem").filter({ hasText: username });
  const heightBefore = (await row.boundingBox())?.height ?? 0;
  await waiting.getByRole("button", { name: `Approve ${username}` }).click();
  // WI-039 C7 (UX-101): the row stays, as tall as before, saying what was
  // done where its buttons were, so that nothing below it moves.
  await expect(
    row.getByText(`Approved ${username}: they can sign in now.`),
  ).toBeFocused();
  await expect(row.getByRole("button")).toHaveCount(0);
  const heightAfter = (await row.boundingBox())?.height ?? 0;
  expect(Math.abs(heightAfter - heightBefore)).toBeLessThanOrEqual(1);

  await expect(
    page
      .getByRole("region", { name: "Accounts" })
      .getByText(username, { exact: true }),
  ).toBeVisible();
  await signInWith(dave, username, PASSWORD);
  await expect(dave).toHaveURL("/");
  await dave.context().close();
});

test("an action the API refuses says why, after asking once (C9)", async ({
  page,
}) => {
  // Answered here, so that the shared administrator is never really suspended.
  await page.route("**/api/admin/accounts/*/suspend", (route) =>
    route.fulfill({
      status: 409,
      contentType: "application/problem+json",
      body: JSON.stringify({
        title: "Conflict",
        status: 409,
        code: "last_administrator",
        detail:
          "This is the last active administrator. Make another account an administrator first.",
      }),
    }),
  );
  const username = process.env.NT2W_BROWSER_TEST_USERNAME ?? "";
  await page.goto("/admin");

  await page.getByRole("button", { name: `Actions for ${username}` }).click();
  await page.getByRole("menuitem", { name: "Suspend" }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText("Suspend your own account?");
  await finishAnimations(page);
  await checkWithAxe(page);
  await dialog.getByRole("button", { name: `Suspend ${username}` }).click();

  await expect(
    page.getByRole("region", { name: "Accounts" }).getByRole("alert"),
  ).toHaveText(
    "This is the last active administrator. Make another account an administrator first.",
  );
});

test("an administrator goes from Accounts to Jobs and sees alerts, the scheduler and the queue (WI-026 C3)", async ({
  page,
}) => {
  await page.goto("/admin");
  const sections = page.getByRole("navigation", { name: "Admin" });
  await expect(
    sections.getByRole("link", { name: "Accounts" }),
  ).toHaveAttribute("aria-current", "page");

  await sections.getByRole("link", { name: "Jobs" }).click();

  await expect(page).toHaveURL(/\/admin\/jobs$/);
  for (const name of [/^Open alerts/, "Scheduler", "Queue", "Last 24 hours"]) {
    await expect(page.getByRole("heading", { name })).toBeVisible();
  }
  await expect(
    page
      .getByRole("region", { name: "Queue" })
      .getByRole("row", { name: /^Download and transcription/ }),
  ).toBeVisible();
  await checkWithAxe(page);
});

test("an administrator purges a channel no one follows, after one question naming what is lost (WI-029 C12)", async ({
  page,
}, testInfo) => {
  // Each project has its own channel to purge, in library-seed.sql.
  const name = `Old Channel (${testInfo.project.name})`;
  // UX-085: a page of their own, one of the Admin sections.
  await page.goto("/admin");
  await page
    .getByRole("navigation", { name: "Admin" })
    .getByRole("link", { name: "Channels" })
    .click();
  await expect(page).toHaveURL(/\/admin\/channels$/);
  const section = page.getByRole("region", {
    name: /^Channels no one follows/,
  });
  await expect(section.getByRole("heading")).toHaveText(
    /^Channels no one follows \(\d+\)$/,
  );
  await expect(
    section.getByText("A Channel Nobody Here Follows", { exact: true }),
  ).toBeVisible();

  await section
    .getByRole("button", { name: `Purge ${name}`, exact: true })
    .click();
  const dialog = page.getByRole("alertdialog", { name: `Purge ${name}?` });
  await expect(dialog).toContainText(
    "Its 1 video, every transcript and summary, and its sync history are deleted for everyone.",
  );
  await finishAnimations(page);
  await checkWithAxe(page);
  await dialog.getByRole("button", { name: "Purge channel" }).click();

  await expect(section.getByRole("status")).toHaveText(
    `Purged ${name} and its 1 video.`,
  );
  await expect(section.getByText(name, { exact: true })).toBeHidden();
  await expect(
    section.getByRole("heading", { name: /^Channels no one follows/ }),
  ).toBeFocused();
  await checkWithAxe(page);
});
