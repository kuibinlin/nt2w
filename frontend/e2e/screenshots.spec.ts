import { expect, test, type Page } from "@playwright/test";

import { SIGNED_OUT } from "./session";

// Screenshots for looking at, not for comparing: `make screenshots` writes them
// to frontend/screenshots/ (not committed), named page-width-theme-position.
// Each is one screen, as a person sees it: a full-page capture would draw the
// phone's fixed navigation bar in the middle of the page.

const pages = [
  { name: "home", path: "/" },
  { name: "not-found", path: "/search" },
  { name: "change-password", path: "/change-password" },
];

// Made-up channels in each state the Channels page shows, with a long name and a Chinese one.
function sampleSubscription(
  id: string,
  name: string | null,
  enabled = true,
  initialSyncCompletedAt: string | null = null,
) {
  const youtubeChannelId = `UC${id.padEnd(22, "0")}`;
  return {
    id: `00000000-0000-4000-8000-${id.padStart(12, "0")}`,
    enabled,
    created_at: "2026-12-08T09:00:00Z",
    initial_sync_completed_at: initialSyncCompletedAt,
    channel: {
      youtube_channel_id: youtubeChannelId,
      name,
      youtube_url: `https://www.youtube.com/channel/${youtubeChannelId}`,
    },
  };
}

const sampleSubscriptions = [
  sampleSubscription("1", "AI Technology Weekly"),
  sampleSubscription("2", "科技新闻频道"),
  sampleSubscription("3", null),
  sampleSubscription(
    "4",
    "The Extraordinarily Long-Winded Channel About Southeast Asian Ports, Logistics and Supply Chains",
    false,
  ),
  sampleSubscription("5", "Morning Markets", true, "2026-12-07T12:46:00Z"),
];

// Made-up destinations on each platform, one turned off, with a long name and a Chinese one.
function sampleDestination(
  id: string,
  platform: "telegram" | "google_chat" | "slack",
  name: string,
  credentialHint: string,
  enabled = true,
) {
  return {
    id: `00000000-0000-4000-8000-${id.padStart(12, "0")}`,
    platform,
    name,
    enabled,
    credential_hint: credentialHint,
    created_at: "2026-12-08T09:00:00Z",
  };
}

const sampleDestinations = [
  sampleDestination(
    "1",
    "telegram",
    "家庭群组",
    "Chat -1001234567890, bot token ending …x9Qa",
  ),
  sampleDestination("2", "slack", "Work Slack", "Webhook ending …uvwx"),
  sampleDestination(
    "3",
    "google_chat",
    "The research team's very long-named Google Chat space for video summaries",
    "Space AAAAexample1, webhook ending …789=",
    false,
  ),
];

// Made-up checks in every state the Schedule page shows: each status, a
// pending run whose job failed (shown as failed), a shortened window, and a
// long name and a Chinese one.
function sampleRun(
  name: string | null,
  status: string,
  discoveredCount: number | null = null,
  windowShortened = false,
) {
  const youtubeChannelId = `UC${(name ?? "unnamed").length.toString().padEnd(22, "0")}`;
  return {
    channel: {
      youtube_channel_id: youtubeChannelId,
      name,
      youtube_url: `https://www.youtube.com/channel/${youtubeChannelId}`,
    },
    status,
    window_start: windowShortened
      ? "2026-11-07T20:00:00Z"
      : "2026-12-07T12:00:00Z",
    window_end: "2026-12-08T08:00:00Z",
    window_shortened: windowShortened,
    discovered_count: discoveredCount,
    completed_at: status === "succeeded" ? "2026-12-08T08:01:00Z" : null,
  };
}

function sampleCheck(
  id: string,
  trigger: "initial" | "scheduled" | "manual",
  status: string,
  createdAt: string,
  runs: ReturnType<typeof sampleRun>[],
  dates: [string, string] | null = null,
) {
  return {
    id: `00000000-0000-4000-8000-${id.padStart(12, "0")}`,
    trigger,
    status,
    created_at: createdAt,
    from_date: dates?.[0] ?? null,
    to_date: dates?.[1] ?? null,
    runs,
  };
}

const sampleChecks = [
  sampleCheck(
    "1",
    "manual",
    "running",
    "2026-12-08T09:30:00Z",
    [
      sampleRun("AI Technology Weekly", "succeeded", 2),
      sampleRun("科技新闻频道", "running"),
      sampleRun("Morning Markets", "pending"),
    ],
    ["2026-11-20", "2026-11-26"],
  ),
  sampleCheck(
    "2",
    "manual",
    "pending",
    "2026-12-08T09:29:00Z",
    [sampleRun("Morning Markets", "pending")],
    ["2026-12-07", "2026-12-07"],
  ),
  sampleCheck("3", "scheduled", "succeeded", "2026-12-08T08:00:00Z", [
    sampleRun("AI Technology Weekly", "succeeded", 1),
    sampleRun("科技新闻频道", "succeeded", 3),
    sampleRun(null, "succeeded", 0),
  ]),
  sampleCheck("4", "scheduled", "failed", "2026-12-07T20:00:00Z", [
    sampleRun("AI Technology Weekly", "succeeded", 0),
    sampleRun("科技新闻频道", "failed"),
  ]),
  sampleCheck(
    "5",
    "manual",
    "failed",
    "2026-12-07T14:10:00Z",
    [sampleRun("Morning Markets", "failed")],
    ["2026-12-01", "2026-12-01"],
  ),
  sampleCheck("6", "scheduled", "succeeded", "2026-12-07T12:00:00Z", [
    sampleRun("Morning Markets", "succeeded", 5, true),
  ]),
  sampleCheck("7", "initial", "cancelled", "2026-12-06T18:00:00Z", [
    sampleRun(
      "The Extraordinarily Long-Winded Channel About Southeast Asian Ports, Logistics and Supply Chains",
      "cancelled",
    ),
  ]),
  sampleCheck("8", "initial", "succeeded", "2026-12-06T09:00:00Z", [
    sampleRun("科技新闻频道", "succeeded", 12),
  ]),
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

    test(
      `request an account in ${colourScheme}`,
      { tag: "@screenshot" },
      async ({ page }, testInfo) => {
        const prefix = `register-${testInfo.project.name}-${colourScheme}`;
        await page.emulateMedia({ colorScheme: colourScheme });
        await page.goto("/register");
        await capture(page, prefix);

        await page.getByLabel("Username").fill(`asker-${prefix}`);
        await page.getByLabel("Email").fill(`asker-${prefix}@example.org`);
        await page
          .getByLabel("Password", { exact: true })
          .fill("a passphrase of my own choosing");
        await page.getByRole("button", { name: "Request an account" }).click();
        await page.getByRole("status").waitFor();
        await capture(page, `${prefix}-sent`);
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
    `channels in ${colourScheme}`,
    { tag: "@screenshot" },
    async ({ page }, testInfo) => {
      const prefix = `channels-${testInfo.project.name}-${colourScheme}`;
      await page.emulateMedia({ colorScheme: colourScheme });

      // The list is made up here, so that every screenshot shows the same
      // states and names; the browser tests use the real list.
      let listed: unknown[] = [];
      await page.route("**/api/subscriptions", (route) =>
        route.request().method() === "GET"
          ? route.fulfill({ json: { items: listed, next_cursor: null } })
          : route.fallback(),
      );

      await page.goto("/channels");
      await page.getByText("No channels yet").waitFor();
      await capture(page, `${prefix}-empty`);

      listed = sampleSubscriptions;
      await page.reload();
      const firstChannel = page.getByRole("main").getByRole("listitem").first();
      await firstChannel.waitFor();
      await capture(page, `${prefix}-list`);

      await page.getByLabel("Channel link, handle or ID").fill("youtu.be/abc");
      await page.getByRole("button", { name: "Follow channel" }).click();
      await page.getByRole("main").getByRole("alert").waitFor();
      await firstChannel.getByRole("button", { name: "Remove" }).click();
      await capture(page, `${prefix}-refused-and-removing`);
    },
  );

  test(
    `notifications in ${colourScheme}`,
    { tag: "@screenshot" },
    async ({ page }, testInfo) => {
      const prefix = `notifications-${testInfo.project.name}-${colourScheme}`;
      await page.emulateMedia({ colorScheme: colourScheme });

      // The list and the test's outcome are made up here, so that every
      // screenshot shows the same states and no test message is ever sent.
      let listed: unknown[] = [];
      await page.route("**/api/notification-destinations", (route) =>
        route.request().method() === "GET"
          ? route.fulfill({ json: { items: listed, next_cursor: null } })
          : route.fallback(),
      );
      await page.route("**/api/notification-destinations/*/test", (route) =>
        route.fulfill({
          json: {
            sent: false,
            detail:
              "Telegram refused the message (HTTP 400): “Bad Request: chat not found”. " +
              "Check this destination in Telegram, or remove it and add it again.",
          },
        }),
      );

      await page.goto("/notifications");
      await page.getByText("No destinations yet").waitFor();
      await capture(page, `${prefix}-empty`);

      // Adding is real (it sends nothing); the list then shows the same row.
      listed = sampleDestinations.slice(0, 1);
      await page.getByLabel("Name (optional)").fill("家庭群组");
      await page
        .getByLabel("Bot token")
        .fill("123456789:AAExampleExampleExampleExample_x9Qa");
      await page.getByLabel("Chat ID").fill("-1001234567890");
      await page.getByRole("button", { name: "Add destination" }).click();
      await page.getByRole("main").getByRole("listitem").first().waitFor();
      await capture(page, `${prefix}-added`);

      listed = sampleDestinations;
      await page.reload();
      const firstDestination = page
        .getByRole("main")
        .getByRole("listitem")
        .first();
      await firstDestination.waitFor();
      await capture(page, `${prefix}-list`);

      await firstDestination
        .getByRole("button", { name: "Send test message" })
        .click();
      await firstDestination
        .getByRole("alert")
        .filter({ hasText: "chat not found" })
        .waitFor();
      await page
        .getByRole("main")
        .getByRole("listitem")
        .nth(1)
        .getByRole("button", { name: "Remove" })
        .click();
      await capture(page, `${prefix}-tested-and-removing`);

      await page.getByLabel("Slack", { exact: true }).check();
      await page.getByLabel("Webhook URL").fill("https://example.org/hook");
      await page.getByRole("button", { name: "Add destination" }).click();
      await page.getByText("Only Slack webhook URLs").waitFor();
      await page
        .getByRole("button", { name: "Add destination" })
        .scrollIntoViewIfNeeded();
      await capture(page, `${prefix}-refused`);
    },
  );

  test(
    `schedule in ${colourScheme}`,
    { tag: "@screenshot" },
    async ({ page }, testInfo) => {
      const prefix = `schedule-${testInfo.project.name}-${colourScheme}`;
      await page.emulateMedia({ colorScheme: colourScheme });

      // The checks are made up here, so that every screenshot shows the same
      // states and no check ever reaches YouTube; the schedule is the real one.
      let listed: unknown[] = [];
      await page.route("**/api/sync-requests*", (route) =>
        route.request().method() === "GET"
          ? route.fulfill({ json: { items: listed, next_cursor: null } })
          : route.fulfill({
              status: 202,
              json: { ...sampleChecks[1], already_requested: false },
            }),
      );

      await page.goto("/schedule");
      await page.getByText("No checks yet").waitFor();
      await capture(page, `${prefix}-top`);
      await page.getByText("No checks yet").scrollIntoViewIfNeeded();
      await capture(page, `${prefix}-empty`);

      listed = sampleChecks;
      await page.reload();
      const recent = page.getByRole("region", { name: "Recent checks" });
      await recent.getByRole("listitem").first().waitFor();
      await page
        .getByRole("heading", { name: "Recent checks" })
        .evaluate((heading) => heading.scrollIntoView());
      await capture(page, `${prefix}-checks`);
      await recent.getByText("Each of the 3 channels").first().click();
      await recent
        .getByText("Morning Markets", { exact: true })
        .first()
        .scrollIntoViewIfNeeded();
      await capture(page, `${prefix}-checks-details`);
      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
      await capture(page, `${prefix}-checks-end`);

      const automatic = page.getByRole("region", { name: "Automatic checks" });
      await automatic.getByRole("button", { name: "Add a time" }).click();
      await automatic.getByRole("button", { name: "Save schedule" }).click();
      await automatic.getByText("Choose a time, or remove this one.").waitFor();
      await automatic.getByLabel("Every so often").scrollIntoViewIfNeeded();
      await capture(page, `${prefix}-refused-time`);

      const check = page.getByRole("region", { name: "Check a date" });
      await check.getByLabel("Several dates").check();
      await check.getByLabel("From").fill("2026-01-01");
      await check.getByLabel("To", { exact: true }).fill("2026-12-07");
      await page.unroute("**/api/sync-requests*");
      await check.getByRole("button", { name: "Check for videos" }).click();
      await check.getByText(/Choose at most/).waitFor();
      await check.getByLabel("Which channels").scrollIntoViewIfNeeded();
      await capture(page, `${prefix}-refused-dates`);
    },
  );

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

// The Admin page with a request waiting and a temporary password shown; then
// the page the new account must use first, and what it sees of Admin.
for (const colourScheme of ["light", "dark"] as const) {
  test(
    `admin in ${colourScheme}`,
    { tag: "@screenshot" },
    async ({ page, browser }, testInfo) => {
      const prefix = `admin-${testInfo.project.name}-${colourScheme}`;
      await page.emulateMedia({ colorScheme: colourScheme });
      await page.request.post("/api/auth/register", {
        data: {
          username: `waiting-${prefix}`,
          email: `waiting-${prefix}@example.org`,
          password: "a passphrase of my own choosing",
        },
      });
      await page.goto("/admin");
      await capture(page, `${prefix}-top`);

      const username = `new-${prefix}`;
      const create = page.getByRole("region", { name: "Create an account" });
      await create.getByLabel("Username").fill(username);
      await create.getByLabel("Email").fill(`${username}@example.org`);
      await create.getByRole("button", { name: "Create account" }).click();
      const shown = page.getByLabel(`Temporary password for ${username}`);
      await shown.scrollIntoViewIfNeeded();
      await capture(page, `${prefix}-temporary-password`);
      const temporaryPassword = (await shown.textContent()) ?? "";

      const { baseURL, viewport, isMobile, hasTouch, deviceScaleFactor } =
        testInfo.project.use;
      const context = await browser.newContext({
        baseURL,
        viewport,
        isMobile,
        hasTouch,
        deviceScaleFactor,
        colorScheme: colourScheme,
        storageState: SIGNED_OUT,
      });
      const newcomer = await context.newPage();
      await newcomer.goto("/login");
      await newcomer.getByLabel("Username").fill(username);
      await newcomer
        .getByLabel("Password", { exact: true })
        .fill(temporaryPassword);
      await newcomer.getByRole("button", { name: "Sign in" }).click();
      await expect(newcomer).toHaveURL("/change-password");
      await capture(
        newcomer,
        `change-password-forced-${testInfo.project.name}-${colourScheme}`,
      );

      const ownPassword = "a passphrase of my own choosing";
      await newcomer
        .getByLabel("Temporary password", { exact: true })
        .fill(temporaryPassword);
      await newcomer
        .getByLabel("New password", { exact: true })
        .fill(ownPassword);
      await newcomer
        .getByLabel("New password again", { exact: true })
        .fill(ownPassword);
      await newcomer.getByRole("button", { name: "Change password" }).click();
      await expect(newcomer).toHaveURL("/");
      await newcomer.goto("/admin");
      await capture(
        newcomer,
        `admin-not-permitted-${testInfo.project.name}-${colourScheme}`,
      );
      await context.close();
    },
  );
}
