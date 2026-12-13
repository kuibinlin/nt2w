import { expect, test, type Page } from "@playwright/test";

import { checkWithAxe } from "./axe";
import { SIGNED_OUT } from "./session";

// WI-018 C5, C7: the Feed, Videos and Video details pages in a real browser,
// against the real API, at phone and desktop widths (one per project). The
// content is made up in library-seed.sql: browser-test follows "Example
// Science Weekly" and not the channel of e2eHidden01.

const ENGLISH = "How ports in Southeast Asia are adopting automation";
const CHINESE = "新加坡的人工智能投资";
const QUEUED = "A video still waiting for its transcript";
const HIDDEN = "A video of a channel nobody here follows";

function videoLink(page: Page, title: string) {
  return page.getByRole("main").getByRole("link", { name: title });
}

test("C7: the feed shows the followed channel's videos with their summaries or their state, and nothing of other channels", async ({
  page,
}) => {
  await page.goto("/");

  const articles = page.getByRole("main").getByRole("article");
  await expect(videoLink(page, ENGLISH)).toBeVisible();
  // The start of the summary: its overview, without the heading over it.
  const english = articles.filter({ hasText: ENGLISH });
  await expect(english).toContainText("Ports across Southeast Asia");
  await expect(english).not.toContainText("Overview");
  await expect(articles.filter({ hasText: QUEUED })).toContainText(
    "Waiting to be transcribed",
  );
  await expect(articles.filter({ hasText: CHINESE })).toContainText(
    "Example Science Weekly",
  );
  await expect(page.getByText(HIDDEN)).toHaveCount(0);
  await expect(page.getByText("You are caught up")).toBeVisible();
});

test("WI-040 C1 (UX-093), UX-110: Watch on YouTube is a link a thumb can hit, and the page says once that a machine wrote the overviews", async ({
  page,
}, testInfo) => {
  await page.goto("/");

  const english = page
    .getByRole("main")
    .getByRole("article")
    .filter({ hasText: ENGLISH });
  const watch = english.getByRole("link", { name: /Watch on YouTube/ });
  await expect(watch).toHaveAttribute("target", "_blank");
  await expect(watch).toHaveAttribute(
    "href",
    /^https:\/\/www\.youtube\.com\/watch\?v=/,
  );
  const height = (await watch.boundingBox())?.height ?? 0;
  const isPhone = testInfo.project.name === "phone";
  expect(height).toBeGreaterThanOrEqual(isPhone ? 44 : 24);
  await expect(english).toContainText("Ports across");
  await expect(english).not.toContainText("Machine-written summary:");
  await expect(
    page.getByText(/Summaries are written by a machine\./),
  ).toBeVisible();
});

test("C7: a video opens on its summary; its tabs are in the address, survive a reload, and every timestamp links to YouTube", async ({
  page,
}) => {
  await page.goto("/");
  await videoLink(page, ENGLISH).click();

  await expect(page).toHaveURL("/videos/e2eEnglish1");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(ENGLISH);
  const summary = page.getByRole("region", { name: "Summary" });
  await expect(
    summary.getByRole("heading", { level: 2, name: "Key takeaways" }),
  ).toBeVisible();
  await expect(summary.getByRole("listitem")).toHaveCount(2);

  await page.getByRole("tab", { name: "Timestamped" }).click();
  await expect(page).toHaveURL("/videos/e2eEnglish1?tab=timestamps");
  const first = page.getByRole("link", { name: "Play from 00:02" });
  await expect(first).toHaveAttribute(
    "href",
    // Three seconds early, clamped to zero (FR-14, AC-17).
    "https://www.youtube.com/watch?v=e2eEnglish1&t=0s",
  );
  await expect(first).toHaveAttribute("target", "_blank");
  await expect(page.getByRole("link", { name: /^Play from/ })).toHaveCount(40);

  await page.reload();
  await expect(page.getByRole("tab", { name: "Timestamped" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.getByRole("tab", { name: "Full transcript" }).click();
  await expect(page).toHaveURL("/videos/e2eEnglish1?tab=transcript");
  await expect(page.getByRole("region", { name: "Transcript" })).toContainText(
    "Point 40: ports in the region",
  );
});

test("C6: on a phone the tabs fit 320 px, stay on screen while a long transcript scrolls, and each tab keeps its place", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto("/videos/e2eEnglish1?tab=timestamps");
  const tabs = page.getByRole("tablist");
  await expect(page.getByRole("link", { name: /^Play from/ })).toHaveCount(40);
  // All three tabs, with nothing cut off or scrolled sideways.
  const fits = await tabs.evaluate(
    (list) =>
      list.scrollWidth <= list.clientWidth &&
      list.getBoundingClientRect().right <= window.innerWidth,
  );
  expect(fits).toBe(true);

  // Scrolled well into the transcript, the tabs are still on screen.
  const reading = page.getByRole("link", { name: /^Play from 03:/ }).first();
  await reading.scrollIntoViewIfNeeded();
  expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  await expect(tabs).toBeInViewport();

  // Away and back: the same part of the transcript is in view again.
  await page.getByRole("tab", { name: "Summary" }).click();
  await expect(reading).toHaveCount(0);
  await page.getByRole("tab", { name: /^Timestamped/ }).click();
  await expect(reading).toBeInViewport();
});

test("C7: a Chinese transcript and summary are marked as Chinese", async ({
  page,
}) => {
  await page.goto("/videos/e2eChinese1?tab=transcript");

  const panel = page.getByRole("tabpanel");
  await expect(
    panel.getByText("新加坡在过去十年大力投资人工智能。", { exact: false }),
  ).toBeVisible();
  await expect(
    panel.locator('[lang="zh"]', { hasText: "新加坡在过去十年" }),
  ).toHaveCount(1);
  await page.getByRole("tab", { name: "Summary" }).click();
  await expect(panel.locator('[lang="zh"]', { hasText: "概述" })).toHaveCount(
    1,
  );
});

test("C7: the Videos page lists the followed channel's videos and filters by channel in the address", async ({
  page,
}) => {
  await page.goto("/videos");

  await expect(videoLink(page, ENGLISH)).toBeVisible();
  await expect(page.getByText(HIDDEN)).toHaveCount(0);
  await page
    .getByLabel("Channel")
    .selectOption({ label: "Example Science Weekly" });
  await expect(page).toHaveURL("/videos?channel=UCe2efollowedchannel0000");
  await expect(videoLink(page, CHINESE)).toBeVisible();

  await page.goto("/videos?channel=UCe2eunfollowedchannel00");
  await expect(
    page.getByRole("heading", { name: "No videos from this channel" }),
  ).toBeVisible();
});

test("WI-038 C4: the Videos page narrows to publication dates in the address, and says when none match", async ({
  page,
}) => {
  // A month either side of today holds every seeded video, whatever the zone.
  const day = (offsetDays: number) =>
    new Date(Date.now() + offsetDays * 86_400_000).toISOString().slice(0, 10);
  await page.goto(`/videos?from=${day(-30)}&to=${day(30)}`);
  await expect(videoLink(page, ENGLISH)).toBeVisible();
  await expect(page.getByText(/^Published \d/)).toBeVisible();

  await page.goto("/videos?from=2005-01-01&to=2005-01-31");
  await expect(
    page.getByRole("heading", { name: "No videos published on these dates" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Show all dates" }).first().click();
  await expect(page).toHaveURL("/videos");
  await expect(videoLink(page, ENGLISH)).toBeVisible();
});

test("C7, AC-18: a video of a channel the person does not follow looks exactly like one that does not exist", async ({
  page,
}) => {
  await page.goto("/videos/e2eHidden01");
  await expect(
    page.getByRole("heading", {
      level: 1,
      name: "This video is not in your library",
    }),
  ).toBeVisible();
  const hidden = await page.getByRole("main").innerText();
  await expect(page.getByText("never be shown")).toHaveCount(0);

  await page.goto("/videos/missingVid0?tab=transcript");
  await expect(
    page.getByRole("heading", {
      level: 1,
      name: "This video is not in your library",
    }),
  ).toBeVisible();
  expect(await page.getByRole("main").innerText()).toBe(hidden);
});

for (const colourScheme of ["light", "dark"] as const) {
  test(`C7: the Feed, Videos and Video details pages pass axe in ${colourScheme}`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: colourScheme });

    await page.goto("/");
    await expect(videoLink(page, ENGLISH)).toBeVisible();
    await checkWithAxe(page);

    await page.goto("/videos");
    await expect(videoLink(page, ENGLISH)).toBeVisible();
    await checkWithAxe(page);

    // WI-038: dates chosen, their fields open, and none matching.
    await page.goto("/videos?from=2005-01-01&to=2005-01-31");
    await expect(
      page.getByRole("heading", { name: "No videos published on these dates" }),
    ).toBeVisible();
    await page.getByText("Change dates").click();
    await expect(page.getByLabel("Published from")).toBeVisible();
    await checkWithAxe(page);

    for (const tab of ["summary", "transcript", "timestamps"]) {
      await page.goto(`/videos/e2eEnglish1?tab=${tab}`);
      await expect(page.getByRole("tabpanel")).toContainText(/\w/);
      await checkWithAxe(page);
    }

    await page.goto("/videos/e2eQueued01");
    await expect(page.getByRole("tabpanel")).toContainText(
      "Waiting to be transcribed",
    );
    await checkWithAxe(page);
  });
}

test.describe("signed out", () => {
  test.use({ storageState: SIGNED_OUT });

  for (const path of ["/", "/videos", "/videos/e2eEnglish1?tab=timestamps"]) {
    test(`C5: ${path} sends a person who is not signed in to sign in, and back`, async ({
      page,
    }) => {
      await page.goto(path);

      // The feed is where signing in leads anyway, so it needs no `next`.
      await expect(page).toHaveURL(
        path === "/" ? "/login" : `/login?next=${encodeURIComponent(path)}`,
      );
    });
  }
});
