import { expect, test, type Page } from "@playwright/test";

import { SIGNED_OUT } from "./session";

// Screenshots for looking at, not for comparing: `make screenshots` writes them
// to frontend/screenshots/ (not committed), named page-width-theme-position.
// Each is one screen, as a person sees it: a full-page capture would draw the
// phone's fixed navigation bar in the middle of the page.

const pages = [
  { name: "home", path: "/" },
  { name: "not-found", path: "/no-such-page" },
  { name: "change-password", path: "/change-password" },
  { name: "admin-jobs", path: "/admin/jobs" },
];

// Made-up channels in each state the Channels page shows, with a long name and a Chinese one.
function sampleSubscription(
  id: string,
  name: string | null,
  enabled = true,
  initialSyncCompletedAt: string | null = null,
  firstSyncFailed = false,
) {
  const youtubeChannelId = `UC${id.padEnd(22, "0")}`;
  return {
    id: `00000000-0000-4000-8000-${id.padStart(12, "0")}`,
    enabled,
    created_at: "2026-12-08T09:00:00Z",
    initial_sync_completed_at: initialSyncCompletedAt,
    first_sync_failed: firstSyncFailed,
    channel: {
      youtube_channel_id: youtubeChannelId,
      name,
      youtube_url: `https://www.youtube.com/channel/${youtubeChannelId}`,
    },
  };
}

const sampleSubscriptions = [
  sampleSubscription("1", "AI Technology Weekly"),
  sampleSubscription("6", "Robotics Daily", true, null, true),
  sampleSubscription("2", "科技新闻频道"),
  sampleSubscription("3", null),
  sampleSubscription(
    "4",
    "The Extraordinarily Long-Winded Channel About Southeast Asian Ports, Logistics and Supply Chains",
    false,
  ),
  sampleSubscription("5", "Morning Markets", true, "2026-12-07T12:46:00Z"),
];

// Made-up destinations on each platform, one turned off, with a long name and
// a Chinese one; the latest summary sent to one, refused by another.
interface LastDelivery {
  sent: boolean;
  at: string;
  reason: string | null;
  video: { youtube_video_id: string; title: string | null } | null;
}

function sampleDestination(
  id: string,
  platform: "telegram" | "google_chat" | "slack",
  name: string,
  credentialHint: string,
  enabled = true,
  lastDelivery: LastDelivery | null = null,
) {
  return {
    id: `00000000-0000-4000-8000-${id.padStart(12, "0")}`,
    platform,
    name,
    enabled,
    credential_hint: credentialHint,
    created_at: "2026-12-08T09:00:00Z",
    last_delivery: lastDelivery,
  };
}

// Its latest summary failed; a test message to it then works (UX-071).
const failedGoogleChat = sampleDestination(
  "3",
  "google_chat",
  "The research team's very long-named Google Chat space for video summaries",
  "Space AAAAexample1, webhook ending …789=",
  false,
  {
    sent: false,
    at: "2026-12-07T12:05:00Z",
    reason:
      "Google Chat refused the message (HTTP 404): “Requested entity was not found.”. " +
      "Check this destination in Google Chat, or remove it and add it again.",
    video: {
      youtube_video_id: "EXAMPLE_ID1",
      title: "The Future of AI in Singapore",
    },
  },
);
const sampleDestinations = [
  sampleDestination(
    "1",
    "telegram",
    "家庭群组",
    "Chat -1001234567890, bot token ending …x9Qa",
  ),
  sampleDestination("2", "slack", "Work Slack", "Webhook ending …uvwx", true, {
    sent: true,
    at: "2026-12-08T04:00:00Z",
    reason: null,
    video: null,
  }),
  failedGoogleChat,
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
      let canAdd = true;
      await page.route("**/api/notification-destinations", (route) =>
        route.request().method() === "GET"
          ? route.fulfill({
              json: { items: listed, next_cursor: null, can_add: canAdd },
            })
          : route.fallback(),
      );
      // The failed Google Chat space now works; the others refuse.
      await page.route("**/api/notification-destinations/*/test", (route) =>
        route.fulfill({
          json: route.request().url().includes(failedGoogleChat.id)
            ? {
                sent: true,
                detail:
                  "Test message sent. Check that it arrived where you expect.",
              }
            : {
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

      // The latest summaries: one sent, one refused (UX-017).
      await page
        .getByRole("main")
        .getByRole("listitem")
        .nth(2)
        .scrollIntoViewIfNeeded();
      await capture(page, `${prefix}-last-delivery`);

      const failedDestination = page
        .getByRole("main")
        .getByRole("listitem")
        .nth(2);
      await failedDestination
        .getByRole("button", { name: "Send test message" })
        .click();
      await failedDestination
        .getByText("A test message went through")
        .waitFor();
      await capture(page, `${prefix}-tested-after-failure`);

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

      // A server with no notification key: the page says so before any form (UX-018).
      canAdd = false;
      await page.reload();
      await page
        .getByText("Notifications are not set up on this server yet")
        .waitFor();
      await capture(page, `${prefix}-not-set-up`);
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

      // UX-070: the unsaved time is not lost by following the Settings link.
      await automatic
        .getByRole("link", { name: "Change it in Settings" })
        .click();
      await automatic
        .getByRole("group", { name: "Leave without saving?" })
        .waitFor();
      await capture(page, `${prefix}-leaving`);
      await automatic
        .getByRole("button", { name: "Stay and keep editing" })
        .click();

      const check = page.getByRole("region", { name: "Check a date" });
      await check.getByLabel("Several dates").check();
      await check.getByLabel("From").fill("2026-01-01");
      await check.getByLabel("To", { exact: true }).fill("2026-12-07");
      await page.unroute("**/api/sync-requests*");
      await check.getByRole("button", { name: "Check for videos" }).click();
      await check.getByText(/Choose at most/).waitFor();
      await check.getByLabel("Which channels").scrollIntoViewIfNeeded();
      await capture(page, `${prefix}-refused-dates`);

      // UX-054: with no channel switched on there is nothing to check. A new
      // page, so that the unsaved schedule above is left as it is.
      const empty = await page.context().newPage();
      await empty.route("**/api/subscriptions*", (route) =>
        route.fulfill({ json: { items: [], next_cursor: null } }),
      );
      await empty.goto("/schedule");
      await empty.getByText(/You have no channels switched on/).waitFor();
      await empty
        .getByRole("heading", { name: "Check a date" })
        .evaluate((heading) => heading.scrollIntoView());
      await capture(empty, `${prefix}-no-channels`);
      await empty.close();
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

      // UX-101: the decision stays in the row where Approve was pressed.
      await page
        .getByRole("button", { name: `Approve waiting-${prefix}` })
        .click();
      await page
        .getByText(`Approved waiting-${prefix}: they can sign in now.`)
        .waitFor();
      await capture(page, `${prefix}-approved`);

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

// The channels no one follows, on their Admin page (UX-085), and the
// question a purge asks. Nothing is purged: the channels are kept.
for (const colourScheme of ["light", "dark"] as const) {
  test(
    `channels no one follows in ${colourScheme}`,
    { tag: "@screenshot" },
    async ({ page }, testInfo) => {
      const prefix = `admin-unreferenced-${testInfo.project.name}-${colourScheme}`;
      await page.emulateMedia({ colorScheme: colourScheme });
      await page.goto("/admin/channels");
      const section = page.getByRole("region", {
        name: /^Channels no one follows/,
      });
      await section.getByRole("button").first().waitFor();
      await capture(page, `${prefix}-list`);

      await section
        .getByRole("button", {
          name: "Purge A Channel Nobody Here Follows",
          exact: true,
        })
        .click();
      await expect(page.getByRole("alertdialog")).toBeVisible();
      await capture(page, `${prefix}-confirm`);
      await page.getByRole("button", { name: "Keep channel" }).click();
    },
  );
}

// The Admin jobs page when things go wrong (UX-082 to UX-087): the scheduler
// not ticking, an administrator with no destination, a queue that waits, and
// failed jobs with their videos, one in a channel the administrator does not
// follow. Made up here; the browser tests read the real API.
const troubledJobs = {
  queues: [
    {
      stage: "discovery",
      waiting: 0,
      waiting_to_retry: 0,
      running: 0,
      oldest_due_seconds: null,
    },
    {
      stage: "process_video",
      waiting: 12,
      waiting_to_retry: 2,
      running: 1,
      oldest_due_seconds: 5 * 3600 + 120,
    },
    {
      stage: "summarise_video",
      waiting: 3,
      waiting_to_retry: 0,
      running: 0,
      oldest_due_seconds: 40,
    },
    {
      stage: "delivery",
      waiting: 0,
      waiting_to_retry: 0,
      running: 0,
      oldest_due_seconds: null,
    },
  ],
  outcomes: [
    { stage: "discovery", succeeded: 48, failed: 0, retried: 1 },
    { stage: "process_video", succeeded: 9, failed: 2, retried: 3 },
    { stage: "summarise_video", succeeded: 9, failed: 0, retried: 0 },
    { stage: "delivery", succeeded: 27, failed: 0, retried: 0 },
  ],
  window_hours: 24,
  scheduler: {
    last_beat_at: new Date(Date.now() - 42 * 60_000).toISOString(),
    age_seconds: 42 * 60,
    is_stale: true,
    stale_after_minutes: 10,
  },
  alerts: [],
  failed_jobs: [
    {
      id: "6f1c8a5e-1d0b-4b8e-9d55-0a2f3c4d5e6f",
      stage: "process_video",
      error_class: "DownloadFailed",
      attempts: 5,
      finished_at: new Date(Date.now() - 3_600_000).toISOString(),
      video: {
        youtube_video_id: "queued00000",
        title:
          "Live from the Singapore FinTech Festival: panel on regional payments",
        youtube_url: "https://www.youtube.com/watch?v=queued00000",
        can_open: true,
      },
    },
    {
      id: "0b7d2c9e-4a3f-4e21-8c6d-9f0e1a2b3c4d",
      stage: "process_video",
      error_class: "AlignmentMismatch",
      attempts: 3,
      finished_at: new Date(Date.now() - 7_200_000).toISOString(),
      video: {
        youtube_video_id: "elsewhere01",
        title: "港口自动化：东南亚的码头正在发生什么",
        youtube_url: "https://www.youtube.com/watch?v=elsewhere01",
        can_open: false,
      },
    },
  ],
  alert_destinations: 0,
};

for (const colourScheme of ["light", "dark"] as const) {
  test(
    `admin jobs in trouble in ${colourScheme}`,
    { tag: "@screenshot" },
    async ({ page }, testInfo) => {
      const prefix = `admin-jobs-trouble-${testInfo.project.name}-${colourScheme}`;
      await page.emulateMedia({ colorScheme: colourScheme });
      await page.route("**/api/admin/jobs", (route) =>
        route.fulfill({ json: troubledJobs }),
      );
      await page.goto("/admin/jobs");
      await page.getByRole("heading", { name: "Queue" }).waitFor();
      await capture(page, `${prefix}-top`);

      await page
        .getByRole("heading", { name: "Last 24 hours" })
        .evaluate((element) => element.scrollIntoView());
      await capture(page, `${prefix}-middle`);

      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
      await capture(page, `${prefix}-end`);
    },
  );
}

// The Feed, Videos and Video details pages, with made-up videos in
// every state, a long title and Chinese text; the browser tests use the real API.
function sampleVideo(
  id: string,
  title: string,
  hoursAgo: number,
  changes: Record<string, unknown> = {},
) {
  const youtubeVideoId = id.padEnd(11, "0");
  return {
    youtube_video_id: youtubeVideoId,
    title,
    youtube_url: `https://www.youtube.com/watch?v=${youtubeVideoId}`,
    channel: {
      youtube_channel_id: "UCexamplechannel00000000",
      name: "AI Technology Weekly",
      youtube_url: "https://www.youtube.com/channel/UCexamplechannel00000000",
    },
    published_at: new Date(Date.now() - hoursAgo * 3_600_000).toISOString(),
    publication_date: "2026-12-07",
    publication_precision: "exact",
    duration_seconds: 2_520,
    language: "en",
    processing_state: "ready",
    summary: {
      text:
        "Overview: Ports across Southeast Asia are trying automated cranes and shared data systems, " +
        "and the speakers weigh what that means for jobs and for smaller ports that cannot afford them.\n\n" +
        "Key takeaways:\n- Singapore and Port Klang lead the trials.\n- Unions ask for retraining before machines arrive.\n" +
        "- Shared data cuts waiting times more than cranes do.\n\n" +
        "Important facts and arguments:\n- The first speaker says automated berths halve the time a ship waits.\n" +
        "- The second speaker argues that smaller ports should share one data system.",
      language: "en",
    },
    transcript_truncated: false,
    ...changes,
  };
}

const sampleVideos = [
  sampleVideo(
    "queued",
    "Live from the Singapore FinTech Festival: panel on regional payments",
    1,
    {
      processing_state: "transcribing",
      summary: null,
    },
  ),
  sampleVideo(
    "ports",
    "How ports in Southeast Asia are adopting automation",
    2,
  ),
  sampleVideo("chinese", "新加坡的人工智能投资：十年回顾与展望", 5, {
    language: "zh",
    channel: {
      youtube_channel_id: "UCchinesechannel00000000",
      name: "科技新闻频道",
      youtube_url: "https://www.youtube.com/channel/UCchinesechannel00000000",
    },
    summary: {
      text: "概述：新加坡在过去十年大力投资人工智能。演讲者认为，接下来的进步与其说来自新的模型，不如说来自把现有的模型用在医院、港口和学校里。",
      language: "zh",
    },
  }),
  sampleVideo(
    "long",
    "The Extraordinarily Long-Winded Video Title About Supply Chains, Shipping Lanes, Port Automation and Everything In Between, Part 3",
    26,
    { processing_state: "summarising", summary: null },
  ),
  sampleVideo("nosummary", "Quarterly results call, with questions", 40, {
    processing_state: "summary_failed",
    summary: null,
  }),
  sampleVideo("failed", "Members-only stream: behind the scenes", 50, {
    processing_state: "failed",
    summary: null,
  }),
  sampleVideo("nospeech", "Lo-fi beats to study to", 60, {
    language: null,
    processing_state: "no_speech",
    summary: null,
  }),
];

const sampleTranscript = {
  youtube_video_id: "ports000000",
  language: "en",
  truncated: false,
  paragraphs: Array.from({ length: 8 }, (_, paragraph) =>
    Array.from(
      { length: 5 },
      (_, sentence) =>
        `Point ${paragraph * 5 + sentence + 1}: ports in the region are testing automated cranes and shared data systems.`,
    ).join(" "),
  ),
  segments: Array.from({ length: 40 }, (_, index) => ({
    index,
    start_ms: index * 63_000 + 2_400,
    end_ms: index * 63_000 + 7_800,
    text: `Point ${index + 1}: ports in the region are testing automated cranes and shared data systems.`,
    playback_url: `https://www.youtube.com/watch?v=ports000000&t=${Math.floor((index * 63_000 + 2_400) / 1000)}s`,
  })),
};

for (const colourScheme of ["light", "dark"] as const) {
  test(
    `feed and videos in ${colourScheme}`,
    { tag: "@screenshot" },
    async ({ page }, testInfo) => {
      const width = testInfo.project.name;
      await page.emulateMedia({ colorScheme: colourScheme });
      let listed: unknown[] = [];
      await page.route(/\/api\/(feed|videos)\?/, (route) =>
        route.fulfill({ json: { items: listed, next_cursor: null } }),
      );

      await page.goto("/");
      await page.getByText("Nothing new this week").waitFor();
      await capture(page, `feed-${width}-${colourScheme}-empty`);

      listed = sampleVideos;
      await page.reload();
      await page.getByRole("main").getByRole("article").first().waitFor();
      await capture(page, `feed-${width}-${colourScheme}-list`);
      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
      await capture(page, `feed-${width}-${colourScheme}-end`);
      // Summaries switched off (UX-110), then on again for the rest.
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.getByRole("switch", { name: "Summaries" }).click();
      await capture(page, `feed-${width}-${colourScheme}-no-summaries`);
      await page.getByRole("switch", { name: "Summaries" }).click();

      await page.goto("/videos");
      await page.getByRole("main").getByRole("article").first().waitFor();
      await capture(page, `videos-${width}-${colourScheme}-list`);

      // Narrowed to the dates of a check of past dates (WI-038).
      await page.goto("/videos?from=2026-11-20&to=2026-11-26");
      await page.getByRole("main").getByRole("article").first().waitFor();
      await capture(page, `videos-${width}-${colourScheme}-dates`);
      await page.getByText("Change dates").click();
      await capture(page, `videos-${width}-${colourScheme}-dates-open`);

      listed = [];
      await page.reload();
      await page.getByText("No videos published on these dates").waitFor();
      await capture(page, `videos-${width}-${colourScheme}-dates-empty`);
    },
  );

  // The Settings page, on a device in another zone, so that the
  // suggestion shows; a save is answered here, so that the user's real
  // settings, which other tests read, never change.
  test.describe(`settings in ${colourScheme}`, () => {
    test.use({ timezoneId: "Europe/London" });

    test(
      `settings in ${colourScheme}`,
      { tag: "@screenshot" },
      async ({ page }, testInfo) => {
        const prefix = `settings-${testInfo.project.name}-${colourScheme}`;
        await page.emulateMedia({ colorScheme: colourScheme });
        await page.route("**/api/preferences", async (route) => {
          if (route.request().method() !== "PUT") return route.fallback();
          const current = (await (
            await route.fetch({ method: "GET" })
          ).json()) as Record<string, unknown>;
          const sent = route.request().postDataJSON() as Record<
            string,
            unknown
          >;
          return route.fulfill({ json: { ...current, ...sent } });
        });

        await page.goto("/settings");
        await page.getByText(/^This device is set to London/).waitFor();
        await capture(page, `${prefix}-top`);

        const leadIn = page.getByLabel("Start before the moment, in seconds");
        await leadIn.fill("31");
        await page.getByRole("button", { name: "Save settings" }).click();
        await page.getByText("Enter whole seconds, from 0 to 30.").waitFor();
        await capture(page, `${prefix}-refused`);

        await leadIn.fill("10");
        await page.getByRole("button", { name: "Use London" }).click();
        await page.getByRole("button", { name: "Save settings" }).click();
        await page.getByText(/^Settings saved\./).waitFor();
        await capture(page, `${prefix}-saved`);
      },
    );
  });

  test(
    `video details in ${colourScheme}`,
    { tag: "@screenshot" },
    async ({ page }, testInfo) => {
      const prefix = `video-${testInfo.project.name}-${colourScheme}`;
      await page.emulateMedia({ colorScheme: colourScheme });
      const byId = new Map(
        sampleVideos.map((video) => [video.youtube_video_id, video]),
      );
      await page.route(/\/api\/videos\/[^/?]+$/, (route) => {
        const id = new URL(route.request().url()).pathname.split("/").pop();
        const video = byId.get(id ?? "");
        return video
          ? route.fulfill({ json: video })
          : route.fulfill({ status: 404, json: { code: "not_found" } });
      });
      await page.route(/\/api\/videos\/[^/]+\/transcript$/, (route) =>
        route.fulfill({ json: sampleTranscript }),
      );

      await page.goto("/videos/ports000000");
      await page.getByRole("region", { name: "Summary" }).waitFor();
      await capture(page, `${prefix}-summary`);

      await page.getByRole("tab", { name: "Full transcript" }).click();
      await page.getByRole("button", { name: "Copy transcript" }).waitFor();
      await capture(page, `${prefix}-transcript`);

      await page.getByRole("tab", { name: "Timestamped" }).click();
      await page
        .getByRole("link", { name: /^Play from/ })
        .first()
        .waitFor();
      await capture(page, `${prefix}-timestamps`);

      await page.goto("/videos/queued00000");
      await page.getByText("Transcribing").first().waitFor();
      await capture(page, `${prefix}-processing`);

      await page.goto("/videos/nosummary00");
      await page
        .getByRole("tabpanel")
        .getByText("Summary could not be written", { exact: true })
        .waitFor();
      await capture(page, `${prefix}-summary-failed`);

      await page.goto("/videos/failed00000?tab=transcript");
      await page
        .getByRole("tabpanel")
        .getByText("Could not be processed")
        .waitFor();
      await capture(page, `${prefix}-failed`);

      await page.goto("/videos/nospeech000");
      await page.getByRole("tabpanel").getByText("No speech found").waitFor();
      await capture(page, `${prefix}-no-speech`);

      await page.goto("/videos/chinese0000");
      await page.getByRole("region", { name: "Summary" }).waitFor();
      await capture(page, `${prefix}-chinese`);

      await page.goto("/videos/missingVid0");
      await page.getByText("This video is not in your library").waitFor();
      await capture(page, `${prefix}-not-found`);
    },
  );
}

// The Search page, with made-up results: places with their times,
// a summary match, Chinese text, a long title and a video with many places.
// The browser tests search the seeded database instead.
function run(text: string, highlighted = false) {
  return { text, highlighted };
}

function samplePlace(
  index: number,
  startMs: number,
  before: string,
  after: string,
  id = "ports000000",
) {
  return {
    segment_index: index,
    start_ms: startMs,
    end_ms: startMs + 5_400,
    playback_url: `https://www.youtube.com/watch?v=${id}&t=${Math.max(0, Math.floor((startMs - 3_000) / 1000))}s`,
    text: [run(before), run("automated cranes", true), run(after)],
  };
}

function sampleResult(
  id: string,
  hoursAgo: number,
  changes: Record<string, unknown>,
) {
  const youtubeVideoId = id.padEnd(11, "0");
  return {
    youtube_video_id: youtubeVideoId,
    youtube_url: `https://www.youtube.com/watch?v=${youtubeVideoId}`,
    title: [run("How ports in Southeast Asia are adopting automation")],
    title_matches: false,
    channel: {
      youtube_channel_id: "UCexamplechannel00000000",
      name: "AI Technology Weekly",
    },
    published_at: new Date(Date.now() - hoursAgo * 3_600_000).toISOString(),
    publication_date: "2026-12-07",
    publication_precision: "exact",
    language: "en",
    transcript_ready: true,
    occurrence_count: 0,
    places: [],
    more_places: false,
    summary_excerpt: null,
    summary_language: null,
    ...changes,
  };
}

const sampleResults = [
  sampleResult("ports", 2, {
    occurrence_count: 143,
    places: Array.from({ length: 20 }, (_, index) =>
      samplePlace(
        index,
        index * 63_000 + 2_400,
        `Point ${index + 1}: ports in the region are testing `,
        " and shared data systems.",
      ),
    ),
    more_places: true,
    summary_excerpt: [
      run("Overview\nPorts across Southeast Asia are trying "),
      run("automated cranes", true),
      run(
        " and shared data systems, and the speakers weigh what that means for jobs…",
      ),
    ],
    summary_language: "en",
  }),
  sampleResult("chinese", 5, {
    title: [
      run("新加坡的人工智能投资：港口的"),
      run("automated cranes", true),
      run("与十年展望"),
    ],
    title_matches: true,
    channel: {
      youtube_channel_id: "UCchinesechannel00000000",
      name: "科技新闻频道",
    },
    language: "zh",
    occurrence_count: 1,
    places: [
      {
        segment_index: 12,
        start_ms: 754_000,
        end_ms: 760_000,
        playback_url: "https://www.youtube.com/watch?v=chinese0000&t=751s",
        text: [
          run("演讲者说，港口里的"),
          run("automated cranes", true),
          run("已经把等待时间缩短了一半。"),
        ],
      },
    ],
  }),
  sampleResult("long", 26, {
    title: [
      run(
        "The Extraordinarily Long-Winded Video Title About Supply Chains, Shipping Lanes, Port Automation and Everything In Between, Part 3",
      ),
    ],
    occurrence_count: 2,
    places: [
      samplePlace(
        3,
        3_725_000,
        "…and then, after a very long pause, the second speaker said that ",
        " are only half of the story, because without the shared data nobody knows when the ship will arrive.",
        "long0000000",
      ),
      samplePlace(9, 4_100_000, "", ".", "long0000000"),
    ],
  }),
  sampleResult("queued", 30, {
    title: [
      run("Live from the port: "),
      run("automated cranes", true),
      run(" at night"),
    ],
    title_matches: true,
    transcript_ready: false,
  }),
  sampleResult("summaryonly", 50, {
    title: [run("A night shift at a container terminal")],
    summary_excerpt: [
      run("…the hosts tour a terminal where "),
      run("automated cranes", true),
      run(" work through the night."),
    ],
    summary_language: "en",
  }),
];

for (const colourScheme of ["light", "dark"] as const) {
  test(
    `search in ${colourScheme}`,
    { tag: "@screenshot" },
    async ({ page }, testInfo) => {
      const prefix = `search-${testInfo.project.name}-${colourScheme}`;
      await page.emulateMedia({ colorScheme: colourScheme });
      await page.route(/\/api\/search\?/, (route) => {
        const q = new URL(route.request().url()).searchParams.get("q") ?? "";
        if (q === "a") {
          return route.fulfill({
            status: 503,
            contentType: "application/problem+json",
            json: {
              title: "Service Unavailable",
              status: 503,
              code: "search_timed_out",
              detail:
                "Try a longer phrase, or narrow it to one channel or a few dates.",
            },
          });
        }
        return route.fulfill({
          json: {
            query: q,
            videos: q === "automated cranes" ? sampleResults : [],
            next_cursor: q === "automated cranes" ? "next" : null,
          },
        });
      });

      await page.goto("/search");
      await page.getByRole("searchbox", { name: "Word or phrase" }).waitFor();
      await capture(page, `${prefix}-start`);

      await page.goto("/search?q=automated+cranes");
      await page.getByRole("main").getByRole("article").first().waitFor();
      await capture(page, `${prefix}-results`);
      await page
        .getByRole("main")
        .getByRole("article")
        .nth(1)
        .scrollIntoViewIfNeeded();
      await capture(page, `${prefix}-results-more`);
      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
      await capture(page, `${prefix}-results-end`);

      await page.goto(
        "/search?q=zebra+crossing&channel=UCe2efollowedchannel0000&from=2026-12-01",
      );
      await page.getByText("Nothing found").waitFor();
      await capture(page, `${prefix}-nothing-found`);

      await page.goto("/search?q=a");
      await page.getByText("This search took too long").waitFor();
      await capture(page, `${prefix}-timed-out`);
    },
  );
}
