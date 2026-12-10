import { expect, test, type Page } from "@playwright/test";

import { checkWithAxe } from "./axe";
import { SIGNED_OUT } from "./session";

// WI-020 C9: the Search page in a real browser, against the real API and
// database, at phone and desktop widths (one per project). The content is made
// up in library-seed.sql: browser-test follows "Example Science Weekly" and
// not the channel of e2eHidden01, whose text must never be found.

const ENGLISH = "How ports in Southeast Asia are adopting automation";

function searchBox(page: Page) {
  return page.getByRole("searchbox", { name: "Word or phrase" });
}

async function searchFor(page: Page, text: string) {
  await searchBox(page).fill(text);
  await searchBox(page).press("Enter");
}

function results(page: Page) {
  return page.getByRole("main").getByRole("article");
}

test("C9, AC-14, AC-16: a phrase is found at its moment, the time opens YouTube three seconds early, and back returns to the results (T2)", async ({
  page,
}) => {
  await page.goto("/search");
  await searchFor(page, "Point 7:");

  await expect(page).toHaveURL("/search?q=Point+7%3A");
  await expect(results(page)).toHaveCount(1);
  const result = results(page).first();
  await expect(result.getByRole("heading", { level: 3 })).toHaveText(ENGLISH);
  await expect(result).toContainText("Said once");
  const play = result.getByRole("link", { name: /^Play from 00:38/ });
  await expect(play).toHaveAttribute(
    "href",
    "https://www.youtube.com/watch?v=e2eEnglish1&t=35s",
  );
  await expect(play).toHaveAttribute("target", "_blank");
  await expect(result.locator("mark")).toHaveText(["Point 7:"]);

  await result.getByRole("link", { name: ENGLISH }).click();
  await expect(page).toHaveURL("/videos/e2eEnglish1");
  await page.goBack();
  await expect(page).toHaveURL("/search?q=Point+7%3A");
  await expect(searchBox(page)).toHaveValue("Point 7:");
  await expect(results(page)).toHaveCount(1);
});

test("C9, AC-14: a phrase across two segments is found, in English and in Chinese", async ({
  page,
}) => {
  await page.goto("/search?q=" + encodeURIComponent("data systems. Point 2:"));
  const english = results(page).first();
  await expect(english.locator("mark")).toHaveText(["data systems. Point 2:"]);
  await expect(english.getByRole("link", { name: /^Play from/ })).toHaveCount(
    1,
  );
  await expect(
    english.getByRole("link", { name: /^Play from 00:02/ }),
  ).toBeVisible();

  await page.goto("/search?q=" + encodeURIComponent("人工智能。很多公司"));
  const chinese = results(page).first();
  await expect(chinese.locator("mark")).toHaveText(["人工智能。很多公司"]);
  await expect(
    chinese.locator('p[lang="zh"]', { hasText: "很多公司" }),
  ).toHaveCount(1);
});

test("C3: many places in one video are counted, shown three at a time, then pointed to the transcript", async ({
  page,
}) => {
  await page.goto("/search?q=automated+cranes");

  const result = results(page).filter({ hasText: ENGLISH });
  await expect(result).toContainText("Said 40 times");
  await expect(result.getByRole("link", { name: /^Play from/ })).toHaveCount(3);
  await result
    .getByRole("button", { name: "Show the first 20 places in this video" })
    .click();
  await expect(result.getByRole("link", { name: /^Play from/ })).toHaveCount(
    20,
  );
  await expect(
    result.getByRole("link", { name: "Read the timestamped transcript" }),
  ).toHaveAttribute("href", "/videos/e2eEnglish1?tab=timestamps");
});

test("WI-032 C6 (UX-064): back from a video returns the places that were shown, at the same place on the page", async ({
  page,
}) => {
  await page.goto("/search?q=automated+cranes");
  const result = results(page).filter({ hasText: ENGLISH });
  await result
    .getByRole("button", { name: "Show the first 20 places in this video" })
    .click();
  const places = result.getByRole("link", { name: /^Play from/ });
  await expect(places).toHaveCount(20);
  // Read down to the end of the places, and follow the link found there.
  const transcript = result.getByRole("link", {
    name: "Read the timestamped transcript",
  });
  await transcript.scrollIntoViewIfNeeded();
  const scrolledTo = await page.evaluate(() => window.scrollY);
  expect(scrolledTo).toBeGreaterThan(0);
  await transcript.click();
  await expect(page).toHaveURL("/videos/e2eEnglish1?tab=timestamps");

  await page.goBack();

  await expect(page).toHaveURL("/search?q=automated+cranes");
  await expect(places).toHaveCount(20);
  await expect
    .poll(() => page.evaluate(() => window.scrollY))
    .toBeCloseTo(scrolledTo, -1);
});

test("C4: text that looks like markup is shown as text, and nothing in it runs", async ({
  page,
}) => {
  const dialogs: string[] = [];
  page.on("dialog", (dialog) => {
    dialogs.push(dialog.message());
    void dialog.dismiss();
  });

  await page.goto("/search");
  await searchFor(page, "onerror=");
  const segment = results(page).first();
  await expect(segment).toContainText(
    'Some say <img src=x onerror=alert("segment")> is how ports talk.',
  );
  await expect(segment.locator("mark")).toHaveText(["onerror="]);

  await searchFor(page, "<script>");
  const title = results(page).first().getByRole("heading", { level: 3 });
  await expect(title).toHaveText(
    'Why <b>bold</b> claims about ports & <script>alert("title")</script> fail',
  );
  await expect(
    page.getByRole("main").locator("article img, article script, article b"),
  ).toHaveCount(0);
  expect(dialogs).toEqual([]);
});

test("AC-15: wildcard characters are searched for literally", async ({
  page,
}) => {
  for (const text of ["%", "_", "Point _:"]) {
    await page.goto("/search?q=" + encodeURIComponent(text));
    await expect(
      page.getByRole("heading", { name: `Nothing found for “${text}”` }),
    ).toBeVisible();
  }
});

test("C7, AC-18: nothing of a channel the person does not follow is found, even when asked for by its ID", async ({
  page,
}) => {
  await page.goto("/search?q=" + encodeURIComponent("never be shown"));
  await expect(
    page.getByRole("heading", { name: "Nothing found for “never be shown”" }),
  ).toBeVisible();

  await page.goto(
    "/search?q=" +
      encodeURIComponent("A video") +
      "&channel=UCe2eunfollowedchannel00",
  );
  await expect(
    page.getByRole("heading", { name: "Nothing found for “A video”" }),
  ).toBeVisible();
  await expect(page.getByText("never be shown")).toHaveCount(0);
  await page.getByRole("button", { name: "Remove the filters" }).click();
  await expect(page).toHaveURL("/search?q=A+video");
  // Found by its title; its words are not searched until it is transcribed.
  await expect(
    results(page).filter({
      hasText: "A video still waiting for its transcript",
    }),
  ).toContainText("Not transcribed yet: only its title was searched.");
  await expect(
    page.getByText("A video of a channel nobody here follows"),
  ).toHaveCount(0);
});

test("Results follow the typing without Enter, and the field keeps the cursor and every letter typed", async ({
  page,
}) => {
  await page.goto("/search");
  await searchBox(page).pressSequentially("automated cra");

  await expect(page).toHaveURL("/search?q=automated+cra");
  await expect(results(page).filter({ hasText: ENGLISH })).toHaveCount(1);

  // Typing on while the address changes under it: the field must not be
  // rebuilt, or the cursor and the letters typed meanwhile would be lost.
  await searchBox(page).pressSequentially("nes");
  await expect(page).toHaveURL("/search?q=automated+cranes");
  await expect(searchBox(page)).toHaveValue("automated cranes");
  await expect(searchBox(page)).toBeFocused();
  await expect(results(page).filter({ hasText: ENGLISH })).toContainText(
    "Said 40 times",
  );
});

test("C9: on a phone the results fit 320 px", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "phone", "narrowest phone");
  await page.setViewportSize({ width: 320, height: 640 });

  await page.goto("/search?q=ports");
  await expect(results(page).first()).toBeVisible();
  const overflow = await page.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  expect(overflow).toBe(0);
});

for (const colourScheme of ["light", "dark"] as const) {
  test(`C9: the Search page with results, and with none, passes axe in ${colourScheme}`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: colourScheme });

    await page.goto("/search?q=" + encodeURIComponent("新加坡"));
    await expect(results(page).first()).toBeVisible();
    await checkWithAxe(page);

    await page.goto("/search?q=automated+cranes&from=2026-01-01");
    await expect(results(page).first()).toBeVisible();
    await checkWithAxe(page);

    await page.goto("/search?q=nothing+says+this");
    await expect(page.getByText("Nothing found")).toBeVisible();
    await checkWithAxe(page);
  });
}

test.describe("signed out", () => {
  test.use({ storageState: SIGNED_OUT });

  test("C9: a person who is not signed in is sent to sign in, and back to the search", async ({
    page,
  }) => {
    await page.goto("/search?q=ports");
    await expect(page).toHaveURL("/login?next=%2Fsearch%3Fq%3Dports");
  });
});
