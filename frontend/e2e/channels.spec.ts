import { randomBytes } from "node:crypto";

import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { SIGNED_OUT } from "./session";

// WI-009 C8, C10: the Channels page in a real browser, against the real API,
// at phone and desktop widths (one per project).
//
// Every channel is followed by its ID, which needs no YouTube. The phone and
// desktop projects run at once as the same made-up user, so each test follows
// channels of its own and looks only at their rows.

/** A made-up channel ID in YouTube's format, new for each call. */
function newChannelId() {
  const characters = randomBytes(22)
    .toString("base64url")
    .replace(/[^A-Za-z0-9]/g, "a");
  return `UC${characters.slice(0, 22)}`;
}

async function follow(page: Page, link: string) {
  await page.getByLabel("Channel link, handle or ID").fill(link);
  await page.getByRole("button", { name: "Follow channel" }).click();
}

function rowOf(page: Page, channelId: string) {
  return page.getByRole("listitem").filter({ hasText: channelId });
}

const wcagTags = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

test("C10: a channel followed by its ID appears at once, waiting for its first sync, and can be paused, resumed and removed", async ({
  page,
}) => {
  const channelId = newChannelId();
  await page.goto("/channels");

  await follow(page, `https://www.youtube.com/channel/${channelId}`);

  await expect(page.getByRole("status").first()).toHaveText(
    `Now following ${channelId}. Its videos will appear in your feed after its first sync.`,
  );
  const row = rowOf(page, channelId);
  await expect(row).toContainText("Waiting for first sync");
  await expect(page.getByLabel("Channel link, handle or ID")).toHaveValue("");

  await row.getByRole("button", { name: "Pause" }).click();
  await expect(row).toContainText(
    "Paused: hidden from your feed and search, and not checked",
  );
  await row.getByRole("button", { name: "Resume" }).click();
  await expect(row).toContainText("Waiting for first sync");

  await row.getByRole("button", { name: "Remove" }).click();
  await expect(row.getByRole("button", { name: "Keep channel" })).toBeFocused();
  await row.getByRole("button", { name: "Remove channel" }).click();
  await expect(rowOf(page, channelId)).toHaveCount(0);

  // It stays gone after a reload: the API removed it, not only the page.
  await page.reload();
  await expect(page.getByLabel("Channel link, handle or ID")).toBeVisible();
  await expect(rowOf(page, channelId)).toHaveCount(0);
});

test("C10: a link that is not a channel is refused with the reason, and what was typed is kept", async ({
  page,
}) => {
  await page.goto("/channels");

  await follow(page, "https://example.org/@someone");

  await expect(page.getByRole("main").getByRole("alert")).toHaveText(
    "Only channel links on youtube.com can be followed.",
  );
  await expect(page.getByLabel("Channel link, handle or ID")).toHaveValue(
    "https://example.org/@someone",
  );
});

test("C10: following the same channel twice says it is already followed", async ({
  page,
}) => {
  const channelId = newChannelId();
  await page.goto("/channels");

  await follow(page, channelId);
  await expect(rowOf(page, channelId)).toHaveCount(1);
  await follow(page, `youtube.com/channel/${channelId}`);

  await expect(page.getByRole("main").getByRole("alert")).toHaveText(
    "You already follow this channel.",
  );
  await expect(rowOf(page, channelId)).toHaveCount(1);
});

for (const colourScheme of ["light", "dark"] as const) {
  test(`C10: the Channels page passes axe in ${colourScheme}, with a channel and with the removal question open`, async ({
    page,
  }) => {
    const channelId = newChannelId();
    await page.emulateMedia({ colorScheme: colourScheme });
    await page.goto("/channels");
    await follow(page, channelId);
    const row = rowOf(page, channelId);
    await expect(row).toBeVisible();

    const check = async () => {
      const results = await new AxeBuilder({ page })
        .withTags(wcagTags)
        .analyze();
      expect(results.violations).toEqual([]);
    };
    await check();
    await row.getByRole("button", { name: "Remove" }).click();
    await expect(row.getByRole("group")).toBeVisible();
    await check();
  });
}

test.describe("signed out", () => {
  test.use({ storageState: SIGNED_OUT });

  test("C8: the Channels page sends a person who is not signed in to sign in, and back", async ({
    page,
  }) => {
    await page.goto("/channels");

    await expect(page).toHaveURL("/login?next=%2Fchannels");
  });
});
