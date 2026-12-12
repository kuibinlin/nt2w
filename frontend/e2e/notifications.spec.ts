import { randomBytes } from "node:crypto";

import { expect, test, type Page } from "@playwright/test";

import { checkWithAxe } from "./axe";
import { SIGNED_OUT } from "./session";

// WI-016 C8, C10: the Notifications page in a real browser, against the real
// API, at phone and desktop widths (one per project).
//
// No test message may leave this machine: every request to send one is
// answered here, in the browser, before it reaches NT2W (beforeEach). The
// destinations are made up, and each test adds its own, since the phone and
// desktop projects run at once as the same user.

const TEST_SENT = "Test message sent. Check that it arrived where you expect.";

let testRequests: string[] = [];

test.beforeEach(async ({ page }) => {
  testRequests = [];
  await page.route("**/api/notification-destinations/*/test", (route) => {
    testRequests.push(route.request().url());
    return route.fulfill({ json: { sent: true, detail: TEST_SENT } });
  });
});

/** A made-up Slack webhook URL and a name, new for each call. */
function newSlackDestination() {
  const secret = randomBytes(18).toString("hex").slice(0, 24);
  return {
    name: `Slack ${randomBytes(4).toString("hex")}`,
    url: `https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/${secret}`,
    secret,
  };
}

async function addSlack(page: Page, name: string, url: string) {
  await page.getByLabel("Slack", { exact: true }).check();
  await page.getByLabel("Name (optional)").fill(name);
  await page.getByLabel("Webhook URL").fill(url);
  await page.getByRole("button", { name: "Add destination" }).click();
}

function rowOf(page: Page, name: string) {
  return page.getByRole("listitem").filter({ hasText: name });
}

test("C10: a Slack destination is added, shown by its hint only, tested, turned off and on, and removed", async ({
  page,
}) => {
  const { name, url, secret } = newSlackDestination();
  await page.goto("/notifications");

  await addSlack(page, name, url);

  await expect(
    page.getByRole("region", { name: "Add a destination" }).getByRole("status"),
  ).toHaveText(
    `Added ${name}. Send it a test message, just below, to check that it arrives.`,
  );
  const row = rowOf(page, name);
  await expect(row).toContainText(
    `Slack · Webhook ending …${secret.slice(-4)}`,
  );
  await expect(page.getByLabel("Webhook URL")).toHaveValue("");
  // The secret is not on the page, and does not come back after a reload.
  await page.reload();
  await expect(row).toBeVisible();
  expect(await page.content()).not.toContain(secret.slice(0, 20));

  await row.getByRole("button", { name: "Send test message" }).click();
  await expect(row.getByRole("status")).toHaveText(TEST_SENT);
  expect(testRequests).toHaveLength(1);

  await row.getByRole("button", { name: "Turn off" }).click();
  await expect(row).toContainText("Off: nothing is sent here");
  await row.getByRole("button", { name: "Turn on" }).click();
  await expect(row).toContainText("On: new summaries are sent here");

  await row.getByRole("button", { name: "Remove" }).click();
  await expect(
    row.getByRole("button", { name: "Keep destination" }),
  ).toBeFocused();
  await row.getByRole("button", { name: "Remove destination" }).click();
  await expect(rowOf(page, name)).toHaveCount(0);
  await page.reload();
  await expect(
    page.getByRole("button", { name: "Add destination" }),
  ).toBeVisible();
  await expect(page.getByText("Loading your destinations…")).toHaveCount(0);
  await expect(rowOf(page, name)).toHaveCount(0);
});

test("C10: a webhook URL on another host is refused under its field, and what was typed is kept", async ({
  page,
}) => {
  const hostile = "https://hooks.slack.com@169.254.169.254/services/T1/B1/x";
  await page.goto("/notifications");

  await addSlack(page, "Sneaky", hostile);

  await expect(
    page.getByText(
      "Only Slack webhook URLs starting https://hooks.slack.com/services/ are accepted.",
    ),
  ).toBeVisible();
  await expect(page.getByLabel("Webhook URL")).toHaveValue(hostile);
  await expect(rowOf(page, "Sneaky")).toHaveCount(0);
});

for (const colourScheme of ["light", "dark"] as const) {
  test(`C10: the Notifications page passes axe in ${colourScheme}, with a destination, a test result and the removal question`, async ({
    page,
  }) => {
    const { name, url } = newSlackDestination();
    await page.emulateMedia({ colorScheme: colourScheme });
    await page.goto("/notifications");
    await addSlack(page, name, url);
    const row = rowOf(page, name);
    await expect(row).toBeVisible();

    await checkWithAxe(page);
    await row.getByRole("button", { name: "Send test message" }).click();
    await expect(row.getByRole("status")).toHaveText(TEST_SENT);
    await row.getByRole("button", { name: "Remove" }).click();
    await expect(row.getByRole("group")).toBeVisible();
    await checkWithAxe(page);

    await row.getByRole("button", { name: "Remove destination" }).click();
    await expect(rowOf(page, name)).toHaveCount(0);
  });
}

test.describe("signed out", () => {
  test.use({ storageState: SIGNED_OUT });

  test("C8: the Notifications page sends a person who is not signed in to sign in, and back", async ({
    page,
  }) => {
    await page.goto("/notifications");

    await expect(page).toHaveURL("/login?next=%2Fnotifications");
  });
});
