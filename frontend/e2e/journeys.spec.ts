import { randomBytes } from "node:crypto";

import { expect, test, type Page } from "@playwright/test";

import { SIGNED_OUT, signIn } from "./session";

// AC-33: the four key journeys (sign in, read a summary, search and jump to the
// moment, follow a channel) run end to end at phone width and at desktop
// width, and no page on the way scrolls sideways at 320 px.
//
// The phone project runs each journey at 375 px and again at 320 px; the
// desktop project runs it at 1440 px. The videos are made up in
// library-seed.sql, and the channel is followed by a made-up ID, which needs
// no YouTube.

const ENGLISH = "How ports in Southeast Asia are adopting automation";

const WIDTHS = [
  { project: "phone", width: 375, height: 812 },
  { project: "phone", width: 320, height: 640 },
  { project: "desktop", width: 1440, height: 900 },
];

/** No sideways scroll on the page as it stands, once what it loads has arrived. */
async function expectToFit(page: Page, where: string) {
  await page.waitForLoadState("networkidle");
  const overflow = await page.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  // Below zero on a desktop, where the page keeps room for a scroll bar.
  expect(overflow, `${where} scrolls sideways`).toBeLessThanOrEqual(0);
}

function mainNavigation(page: Page) {
  return page.getByRole("navigation", { name: "Main" });
}

/** A made-up channel ID in YouTube's format, new for each call. */
function newChannelId() {
  const characters = randomBytes(22)
    .toString("base64url")
    .replace(/[^A-Za-z0-9]/g, "a");
  return `UC${characters.slice(0, 22)}`;
}

for (const { project, width, height } of WIDTHS) {
  test.describe(`at ${width} px`, () => {
    test.beforeEach(async ({ page }, testInfo) => {
      test.skip(testInfo.project.name !== project, `${project} only`);
      await page.setViewportSize({ width, height });
    });

    test.describe("signed out", () => {
      test.use({ storageState: SIGNED_OUT });

      test("AC-33: sign in", async ({ page }) => {
        await page.goto("/");
        await expect(page).toHaveURL("/login");
        await expectToFit(page, "the Login page");

        await signIn(page);

        await expect(
          mainNavigation(page).getByRole("link", { name: "Feed" }),
        ).toHaveAttribute("aria-current", "page");
        await expect(
          page.getByRole("main").getByRole("article").first(),
        ).toBeVisible();
        await expectToFit(page, "the Feed");
      });
    });

    test("AC-33: read a summary, then what was said at a moment", async ({
      page,
    }) => {
      await page.goto("/");
      await expectToFit(page, "the Feed");

      await page.getByRole("main").getByRole("link", { name: ENGLISH }).click();

      await expect(page).toHaveURL("/videos/e2eEnglish1");
      const summary = page.getByRole("region", { name: "Summary" });
      await expect(summary).toContainText("Ports across Southeast Asia");
      await expect(
        summary.getByRole("heading", { name: "Key takeaways" }),
      ).toBeVisible();
      await expectToFit(page, "the summary");

      await page.getByRole("tab", { name: "Timestamped" }).click();
      await expect(
        page.getByRole("link", { name: /^Play from 00:38/ }),
      ).toHaveAttribute(
        "href",
        "https://www.youtube.com/watch?v=e2eEnglish1&t=35s",
      );
      await expectToFit(page, "the timestamped transcript");
    });

    test("AC-33: search, jump to the moment, and come back", async ({
      page,
    }) => {
      await page.goto("/");
      await mainNavigation(page).getByRole("link", { name: "Search" }).click();
      await expect(page).toHaveURL("/search");
      await expectToFit(page, "the empty Search page");

      const searchBox = page.getByRole("searchbox", { name: "Word or phrase" });
      await searchBox.fill("Point 7:");
      await searchBox.press("Enter");

      const result = page.getByRole("main").getByRole("article").first();
      // The jump: YouTube at the moment, three seconds early (FR-14).
      await expect(
        result.getByRole("link", { name: /^Play from 00:38/ }),
      ).toHaveAttribute(
        "href",
        "https://www.youtube.com/watch?v=e2eEnglish1&t=35s",
      );
      await expectToFit(page, "the search results");

      await result.getByRole("link", { name: ENGLISH }).click();
      await expect(page).toHaveURL("/videos/e2eEnglish1");
      await page.goBack();
      await expect(page).toHaveURL("/search?q=Point+7%3A");
      await expect(searchBox).toHaveValue("Point 7:");
      await expect(
        result.getByRole("link", { name: /^Play from 00:38/ }),
      ).toBeVisible();
      await expectToFit(page, "the results, after going back");
    });

    test("AC-33: follow a channel", async ({ page }) => {
      const channelId = newChannelId();
      await page.goto("/");
      await mainNavigation(page)
        .getByRole("link", { name: "Channels" })
        .click();
      await expect(page).toHaveURL("/channels");
      await expect(
        page.getByRole("main").getByRole("listitem").first(),
      ).toBeVisible();
      await expectToFit(page, "the Channels page");

      await page.getByLabel("Channel link, handle or ID").fill(channelId);
      await page.getByRole("button", { name: "Follow channel" }).click();

      const row = page.getByRole("listitem").filter({ hasText: channelId });
      await expect(row).toContainText("Waiting for first sync");
      await expectToFit(page, "the Channels page with the new channel");

      // Leave nothing behind for the other tests, which share this account.
      await row.getByRole("button", { name: "Remove" }).click();
      await row.getByRole("button", { name: "Remove channel" }).click();
      await expect(row).toHaveCount(0);
    });
  });
}
