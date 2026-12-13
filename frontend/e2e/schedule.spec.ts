import { expect, test, type Page, type Route } from "@playwright/test";

import { checkWithAxe } from "./axe";
import { SIGNED_OUT } from "./session";

// WI-019 C13, AC-04: the Schedule page in a real browser, against the
// real API, at phone and desktop widths (one per project).
//
// No check may reach YouTube: every accepted request for a check is answered
// here, in the browser, before it reaches NT2W (acceptCheck). Refusals are
// the real API's, since a refused check starts nothing. The phone and desktop
// projects run at once as the same user, who has one schedule, so only the
// desktop project changes it.

const CHECK_ID = "00000000-0000-4000-8000-0000000000c1";

/** A made-up, still waiting check of one date for one made-up channel. */
function waitingCheck(date: string) {
  return {
    id: CHECK_ID,
    trigger: "manual",
    status: "pending",
    created_at: new Date().toISOString(),
    from_date: date,
    to_date: date,
    runs: [
      {
        channel: {
          youtube_channel_id: "UCmadeUpChannelForTheBrowser",
          name: "Made-up channel",
          youtube_url:
            "https://www.youtube.com/channel/UCmadeUpChannelForTheBrowser",
        },
        status: "pending",
        window_start: `${date}T00:00:00Z`,
        window_end: `${date}T23:59:59Z`,
        window_shortened: false,
        discovered_count: null,
        completed_at: null,
      },
    ],
  };
}

/** Answer the request for a check, and list it as waiting from then on. */
async function acceptCheck(page: Page) {
  const asked: unknown[] = [];
  let listed: unknown[] = [];
  await page.route("**/api/sync-requests*", (route: Route) => {
    const request = route.request();
    if (request.method() === "POST") {
      const body = request.postDataJSON() as { from_date: string };
      asked.push(body);
      listed = [waitingCheck(body.from_date)];
      return route.fulfill({
        status: 202,
        json: { ...waitingCheck(body.from_date), already_requested: false },
      });
    }
    return route.fulfill({ json: { items: listed, next_cursor: null } });
  });
  return asked;
}

function timeField(page: Page, position: number) {
  return page.getByRole("textbox", { name: `Check time ${position}` });
}

test("WI-041 C5 (UX-057): a check's badge stays on its title's first line, however long the title", async ({
  page,
}) => {
  const longRange = { ...waitingCheck("2026-11-20"), to_date: "2026-11-26" };
  await page.route("**/api/sync-requests*", (route: Route) =>
    route.fulfill({ json: { items: [longRange], next_cursor: null } }),
  );
  await page.goto("/schedule");

  const check = page
    .getByRole("region", { name: "Recent checks" })
    .getByRole("listitem")
    .first();
  const title = await check
    .getByText("Check of 20 Nov 2026 to 26 Nov 2026")
    .boundingBox();
  const badge = await check.getByText("Waiting", { exact: true }).boundingBox();
  if (title === null || badge === null)
    throw new Error("title or badge not shown");
  expect(Math.abs(badge.y - title.y)).toBeLessThan(8);
});

test("UX-107: a check's title breaks between its dates, never inside one", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name !== "phone", "the title fits on one line");
  const longRange = { ...waitingCheck("2026-11-20"), to_date: "2026-11-26" };
  await page.route("**/api/sync-requests*", (route: Route) =>
    route.fulfill({ json: { items: [longRange], next_cursor: null } }),
  );
  await page.goto("/schedule");

  const title = page
    .getByRole("region", { name: "Recent checks" })
    .getByText("Check of 20 Nov 2026 to 26 Nov 2026");
  await expect(title).toBeVisible();
  // A range of text broken across lines has one rectangle for each line.
  const lines = await title.evaluate((element) => {
    const text = element.firstChild;
    if (!(text instanceof Text)) throw new Error("the title is not plain text");
    const words = text.data.replaceAll("\u00a0", " ");
    const linesOf = (phrase: string) => {
      const range = document.createRange();
      range.setStart(text, words.indexOf(phrase));
      range.setEnd(text, words.indexOf(phrase) + phrase.length);
      return range.getClientRects().length;
    };
    return {
      title: linesOf(words),
      dates: [linesOf("20 Nov 2026"), linesOf("26 Nov 2026")],
    };
  });
  // Only a title that wraps can break inside a date.
  expect(lines.title).toBeGreaterThan(1);
  expect(lines.dates).toEqual([1, 1]);
});

test("C13: times of day are saved, then an interval, and both survive a reload", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name !== "desktop", "one schedule per user");
  await page.goto("/schedule");
  const automatic = page.getByRole("region", { name: "Automatic checks" });

  await automatic.getByLabel("At set times each day").check();
  // Down to one time, whatever the schedule held, then two of our own.
  const removeSecond = automatic.getByRole("button", {
    name: "Remove check time 2",
  });
  while ((await removeSecond.count()) > 0) await removeSecond.click();
  await timeField(page, 1).fill("07:30");
  await automatic.getByRole("button", { name: "Add a time" }).click();
  await timeField(page, 2).fill("19:00");
  await automatic.getByRole("button", { name: "Save schedule" }).click();

  await expect(automatic.getByRole("status")).toContainText(
    "Schedule saved. Next check:",
  );
  await page.reload();
  await expect(timeField(page, 1)).toHaveValue("07:30");
  await expect(timeField(page, 2)).toHaveValue("19:00");
  await expect(timeField(page, 3)).toHaveCount(0);

  await automatic.getByLabel("Every so often").check();
  await automatic.getByLabel("How often").selectOption("Every 2 hours");
  await automatic.getByRole("button", { name: "Save schedule" }).click();
  await expect(automatic.getByRole("status")).toContainText("Schedule saved.");
  await page.reload();
  await expect(automatic.getByLabel("Every so often")).toBeChecked();
  await expect(automatic.getByLabel("How often")).toHaveValue("120");

  await automatic.getByLabel("Check my channels automatically").uncheck();
  await automatic.getByRole("button", { name: "Save schedule" }).click();
  await expect(automatic.getByRole("status")).toHaveText(
    "Schedule saved. Automatic checks are paused. Your times are kept for when you switch them back on.",
  );
  await automatic.getByLabel("Check my channels automatically").check();
  await automatic.getByRole("button", { name: "Save schedule" }).click();
  await expect(automatic.getByRole("status")).toContainText("Next check:");
});

test("AC-04: a check of yesterday is asked for and shows under Recent checks as waiting", async ({
  page,
}) => {
  const asked = await acceptCheck(page);
  await page.goto("/schedule");
  const check = page.getByRole("region", { name: "Check a date" });

  await check.getByLabel("Yesterday").check();
  await check.getByRole("button", { name: "Check for videos" }).click();

  await expect(check.getByRole("status")).toHaveText(
    "Checking 1 channel. You can leave this page: the result appears just below, under Recent checks.",
  );
  expect(asked).toHaveLength(1);
  expect(asked[0]).toMatchObject({ subscription_id: null });
  const recent = page.getByRole("region", { name: "Recent checks" });
  await expect(recent.getByRole("listitem")).toContainText([/Waiting/]);
});

test("C6: dates the API refuses are explained under their field, and what was chosen is kept", async ({
  page,
}) => {
  await page.goto("/schedule");
  const check = page.getByRole("region", { name: "Check a date" });

  await check.getByLabel("Several dates").check();
  await check.getByLabel("From").fill("2026-01-01");
  await check.getByLabel("To", { exact: true }).fill("2026-03-01");
  await check.getByRole("button", { name: "Check for videos" }).click();

  await expect(
    check.getByText(/Choose at most \d+ days at a time\./),
  ).toBeVisible();
  await expect(check.getByLabel("From")).toHaveValue("2026-01-01");
  await expect(check.getByLabel("To", { exact: true })).toHaveValue(
    "2026-03-01",
  );
  await expect(check.getByRole("status")).toHaveText("");
});

for (const colourScheme of ["light", "dark"] as const) {
  test(`C13: the Schedule page passes axe in ${colourScheme}, with a waiting check and a refusal`, async ({
    page,
  }) => {
    await acceptCheck(page);
    await page.emulateMedia({ colorScheme: colourScheme });
    await page.goto("/schedule");
    await expect(
      page.getByRole("button", { name: "Save schedule" }),
    ).toBeVisible();
    await checkWithAxe(page);

    const check = page.getByRole("region", { name: "Check a date" });
    await check.getByRole("button", { name: "Check for videos" }).click();
    await expect(
      page.getByRole("region", { name: "Recent checks" }).getByRole("listitem"),
    ).toContainText([/Waiting/]);
    await check.getByLabel("Another date").check();
    await check.getByRole("button", { name: "Check for videos" }).click();
    await expect(check.getByText("Choose a date.")).toBeVisible();
    await checkWithAxe(page);
  });
}

test.describe("signed out", () => {
  test.use({ storageState: SIGNED_OUT });

  test("C8: the Schedule page sends a person who is not signed in to sign in, and back", async ({
    page,
  }) => {
    await page.goto("/schedule");

    await expect(page).toHaveURL("/login?next=%2Fschedule");
  });
});
