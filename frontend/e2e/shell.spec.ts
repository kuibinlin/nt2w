import { expect, test, type Locator, type Page } from "@playwright/test";

// The page shell in a real browser, at phone and desktop widths (WI-004).

function mainNavigation(page: Page) {
  return page.getByRole("navigation", { name: "Main" });
}

async function box(locator: Locator) {
  const bounds = await locator.boundingBox();
  if (bounds === null) throw new Error(`${locator.toString()} is not visible`);
  return bounds;
}

async function computedStyle(locator: Locator, property: string) {
  return locator.evaluate(
    (element, name) => getComputedStyle(element).getPropertyValue(name),
    property,
  );
}

test("C1: the navigation and the account menu offer the same items at both widths", async ({
  page,
}) => {
  await page.goto("/");

  await expect(mainNavigation(page).getByRole("listitem")).toHaveText([
    "Search",
    "Feed",
    "Channels",
    // With a count while accounts wait for approval; other tests running at
    // the same time may have asked for one.
    /Account/,
  ]);
  await expect(
    mainNavigation(page).getByRole("link", { name: "Feed" }),
  ).toHaveAttribute("aria-current", "page");

  await page.getByRole("button", { name: "Account" }).click();
  const items = page.getByRole("menu").getByRole("menuitem");
  await expect(items).toHaveText([
    "Schedule",
    "Notifications",
    "Settings",
    "Change password",
    /^Admin/,
    "Sign out",
  ]);
  const hrefs = await items.evaluateAll((links) =>
    links.map((link) => link.getAttribute("href")),
  );
  expect(hrefs).toEqual([
    "/schedule",
    "/notifications",
    "/settings",
    "/change-password",
    "/admin",
    null,
  ]);
  await expect(page.getByRole("menu")).toContainText(
    `Signed in as ${process.env.NT2W_BROWSER_TEST_USERNAME ?? ""}`,
  );
});

test("C2: on a phone the navigation is a bottom bar of 44 px targets that hides no content", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name !== "phone", "phone layout");
  await page.goto("/");

  const viewportHeight = page.viewportSize()?.height ?? 0;
  const bar = await box(mainNavigation(page));
  expect(bar.y + bar.height).toBe(viewportHeight);

  const targets = mainNavigation(page).locator("a, button");
  await expect(targets).toHaveCount(4);
  for (const target of await targets.all()) {
    expect((await box(target)).height).toBeGreaterThanOrEqual(44);
  }

  // Scrolled to the end, the last piece of content sits above the bar.
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  const lastContent = page.locator("main > *").last();
  const last = await box(lastContent);
  expect(last.y + last.height).toBeLessThanOrEqual(
    (await box(mainNavigation(page))).y,
  );

  // A focused element is scrolled into view far enough to clear the bar.
  const scrollPadding = parseFloat(
    await computedStyle(page.locator("html"), "scroll-padding-bottom"),
  );
  expect(scrollPadding).toBeGreaterThanOrEqual(bar.height);
});

test("C2: on a desktop the navigation is a full-height sidebar beside the content", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name !== "desktop", "desktop layout");
  await page.goto("/");

  const sidebar = await box(mainNavigation(page));
  const content = await box(page.getByRole("main"));
  expect(sidebar.x).toBe(0);
  expect(sidebar.height).toBe(page.viewportSize()?.height);
  expect(content.x).toBeGreaterThanOrEqual(sidebar.x + sidebar.width);
});

test("C3: the colours follow the system's light or dark setting", async ({
  page,
}) => {
  // Contrast in each scheme is axe's job (accessibility.spec.ts); this checks
  // that the scheme is followed at all. Colours are compared, not spelled out:
  // the build rewrites the OKLCH tokens into another colour space.
  const body = page.locator("body");
  const colours = async () => [
    await computedStyle(body, "background-color"),
    await computedStyle(body, "color"),
  ];

  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  const [lightBackground, lightText] = await colours();

  await page.emulateMedia({ colorScheme: "dark" });
  const [darkBackground, darkText] = await colours();

  expect(darkBackground).not.toBe(lightBackground);
  expect(darkText).not.toBe(lightText);
});

/** The width of the first `count` characters of a paragraph's own text, set in its own font. */
async function widthOfCharacters(paragraph: Locator, count: number) {
  return paragraph.evaluate((element, length) => {
    const probe = document.createElement("span");
    probe.style.whiteSpace = "nowrap";
    probe.textContent = (element.textContent ?? "").slice(0, length);
    element.append(probe);
    const width = probe.getBoundingClientRect().width;
    probe.remove();
    return width;
  }, count);
}

test("C4: reading text is English-tagged by default, 16 px, about 65 English or 35 Chinese characters wide, and taller for Chinese", async ({
  page,
}, testInfo) => {
  // A summary in English and a transcript in Chinese, from library-seed.sql.
  async function readingParagraph(path: string, lang: string) {
    await page.goto(path);
    // In the panel on screen: the other tabs' panels are there but hidden.
    const paragraph = page
      .getByRole("tabpanel")
      .locator(`.text-reading[lang="${lang}"] > p`)
      .first();
    await expect(paragraph).toBeVisible();
    const fontSize = parseFloat(await computedStyle(paragraph, "font-size"));
    return {
      fontSize,
      leading:
        parseFloat(await computedStyle(paragraph, "line-height")) / fontSize,
      lineWidth: (await box(paragraph)).width,
      target: await widthOfCharacters(paragraph, lang === "en" ? 65 : 35),
    };
  }

  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  const english = await readingParagraph("/videos/e2eEnglish1", "en");
  const chinese = await readingParagraph(
    "/videos/e2eChinese1?tab=transcript",
    "zh",
  );

  expect(english.fontSize).toBeGreaterThanOrEqual(16);
  // "About": within 10% either way. A phone is narrower than the measure, so
  // there only the upper bound applies.
  for (const { lineWidth, target } of [english, chinese]) {
    expect(lineWidth).toBeLessThanOrEqual(target * 1.1);
    if (testInfo.project.name === "desktop") {
      expect(lineWidth).toBeGreaterThanOrEqual(target * 0.9);
    }
  }
  expect(english.leading).toBeGreaterThanOrEqual(1.5);
  expect(chinese.leading).toBeGreaterThan(english.leading);
});

test("C7: the keyboard reaches the skip link, every navigation item and the account menu, with a visible focus", async ({
  page,
}) => {
  await page.goto("/");

  await page.keyboard.press("Tab");
  const skipLink = page.getByRole("link", { name: "Skip to content" });
  await expect(skipLink).toBeFocused();
  expect((await box(skipLink)).width).toBeGreaterThan(24);

  for (const name of ["Search", "Feed", "Channels"]) {
    await page.keyboard.press("Tab");
    const link = mainNavigation(page).getByRole("link", { name });
    await expect(link).toBeFocused();
    expect(await computedStyle(link, "outline-style")).toBe("solid");
    expect(await computedStyle(link, "outline-width")).toBe("2px");
  }
  await page.keyboard.press("Tab");
  const account = page.getByRole("button", { name: "Account" });
  await expect(account).toBeFocused();
  expect(await computedStyle(account, "outline-style")).toBe("solid");

  await page.keyboard.press("Enter");
  await expect(page.getByRole("menuitem", { name: "Schedule" })).toBeFocused();
  await page.keyboard.press("ArrowDown");
  const notifications = page.getByRole("menuitem", { name: "Notifications" });
  await expect(notifications).toBeFocused();
  expect(await computedStyle(notifications, "outline-style")).toBe("solid");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("menu")).toBeHidden();
  await expect(account).toBeFocused();
});

test("C7: the skip link moves the keyboard past the navigation to the content", async ({
  page,
}) => {
  await page.goto("/");

  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();

  // The Feed's first link, the first of its two views under its heading.
  await page.keyboard.press("Tab");
  await expect(
    page.getByRole("link", { name: "Last 7 days", exact: true }),
  ).toBeFocused();
});

/** How far the page scrolls sideways, once what it loads has arrived. */
async function sidewaysOverflow(page: Page) {
  await page.waitForLoadState("networkidle");
  return page.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
}

test("C8, WI-032 C1: no signed-in page scrolls sideways at 320 px", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name !== "phone", "narrowest phone");
  await page.setViewportSize({ width: 320, height: 640 });

  for (const path of [
    "/",
    "/channels",
    "/schedule",
    "/notifications",
    "/settings",
    "/search",
    "/search?q=Point",
    "/search?q=" + encodeURIComponent("新加坡"),
    "/videos",
    "/videos/e2eEnglish1",
    "/videos/e2eEnglish1?tab=transcript",
    "/videos/e2eEnglish1?tab=timestamps",
    "/videos/e2eChinese1?tab=timestamps",
    "/videos/e2eQueued01",
    "/admin",
    "/admin/jobs",
    "/admin/channels",
    "/change-password",
    "/no-such-page",
  ]) {
    await page.goto(path);
    await expect(page.getByRole("main")).toBeVisible();
    expect(await sidewaysOverflow(page), path).toBe(0);
  }

  await page.goto("/");
  await page.getByRole("button", { name: "Account" }).click();
  await expect(page.getByRole("menu")).toBeVisible();
  expect(await sidewaysOverflow(page), "the open account menu").toBe(0);
});

test.describe("signed out", () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test("WI-032 C1: no signed-out page scrolls sideways at 320 px", async ({
    page,
  }, testInfo) => {
    test.skip(testInfo.project.name !== "phone", "narrowest phone");
    await page.setViewportSize({ width: 320, height: 640 });

    for (const path of ["/login", "/register"]) {
      await page.goto(path);
      await expect(page.getByRole("main")).toBeVisible();
      expect(await sidewaysOverflow(page), path).toBe(0);
    }
  });
});

test("C9: animations are switched off when reduced motion is asked for", async ({
  page,
}) => {
  async function menuAnimationSeconds() {
    await page.goto("/");
    await page.getByRole("button", { name: "Account" }).click();
    return parseFloat(
      await computedStyle(page.getByRole("menu"), "animation-duration"),
    );
  }

  await page.emulateMedia({ reducedMotion: "no-preference" });
  expect(await menuAnimationSeconds()).toBeGreaterThan(0.05);

  await page.emulateMedia({ reducedMotion: "reduce" });
  expect(await menuAnimationSeconds()).toBeLessThan(0.001);
});

test(
  "UX-080: on a desktop the page column stays put when the page grows past the window and when the account menu opens",
  { tag: "@scroll-bars" },
  async ({ page }) => {
    const column = page.getByRole("main");

    await page.goto("/search");
    const short = await box(column);
    await page.goto("/search?q=automated+cranes");
    await expect(
      page.getByRole("main").getByRole("article").first(),
    ).toBeVisible();
    const long = await box(column);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollHeight > window.innerHeight,
      ),
    ).toBe(true);
    expect(long.x).toBe(short.x);

    await page.getByRole("button", { name: "Account" }).click();
    await expect(page.getByRole("menu")).toBeVisible();
    expect((await box(column)).x).toBe(short.x);
  },
);
