import { expect, test, type Locator, type Page } from "@playwright/test";

import { SIGNED_OUT } from "./session";

// WI-032 C2 and C3: Search and every form, by keyboard alone and as a screen
// reader hears them. Each test moves only with Tab, arrow keys and Enter; no
// test clicks. On every stop the focus must be visible. After a refusal the
// cursor must be on the first wrong field, which names its error in its
// accessible description, so that a screen reader reads it out.
//
// Desktop only: the keyboard is a desktop's way in (design brief, "Where it is
// used"). Refusals are chosen so that nothing is created and the shared
// account is not changed.

test.beforeEach(({}, testInfo) => {
  test.skip(testInfo.project.name !== "desktop", "keyboard: desktop only");
});

/**
 * The focused element shows the focus outline (globals.css), the one focus
 * indicator: a box shadow is no sign, since fields and buttons always have one.
 * The exception is the picker button inside a date or time field, its last
 * Tab stop, on which the browser draws a focus box of its own.
 */
async function expectVisibleFocus(page: Page) {
  const style = await page.evaluate(() => {
    const focused = document.activeElement;
    if (!(focused instanceof HTMLElement)) return null;
    const computed = getComputedStyle(focused);
    return {
      element: focused.outerHTML.slice(0, 80),
      outline:
        computed.outlineStyle !== "none" && computed.outlineWidth !== "0px",
      onPickerButton:
        focused instanceof HTMLInputElement &&
        (focused.type === "date" || focused.type === "time") &&
        !focused.matches(":focus-visible"),
    };
  });
  expect(style, "something has the focus").not.toBeNull();
  expect(
    style !== null && (style.outline || style.onPickerButton),
    `visible focus on ${style?.element}`,
  ).toBe(true);
}

async function isFocused(locator: Locator) {
  return locator.evaluate((element) => element === document.activeElement);
}

/** Press Tab until `target` has the focus, checking each stop's focus is visible. */
async function tabTo(page: Page, target: Locator) {
  for (let stop = 0; stop < 40; stop++) {
    await page.keyboard.press("Tab");
    await expectVisibleFocus(page);
    if (await isFocused(target)) return;
  }
  throw new Error(`${target.toString()} is not reached by Tab`);
}

/** Press Tab once and check that `next` is where the focus went. */
async function tabOnTo(page: Page, next: Locator) {
  await page.keyboard.press("Tab");
  await expect(next).toBeFocused();
  await expectVisibleFocus(page);
}

/** The field has the cursor and a screen reader hears its error. */
async function expectRefusedAt(field: Locator, error: RegExp | string) {
  await expect(field).toBeFocused();
  await expect(field).toHaveAttribute("aria-invalid", "true");
  await expect(field).toHaveAccessibleDescription(
    typeof error === "string" ? new RegExp(error) : error,
  );
}

test.describe("signed out", () => {
  test.use({ storageState: SIGNED_OUT });

  test("C2, C3: sign in by keyboard; after a refusal the password is ready to type again", async ({
    page,
  }) => {
    await page.goto("/login");
    const username = page.getByRole("textbox", { name: "Username" });
    const password = page.getByLabel("Password", { exact: true });

    await tabTo(page, username);
    await page.keyboard.type("nobody-here");
    await tabOnTo(page, password);
    await page.keyboard.type("not the password");
    await page.keyboard.press("Enter");

    // Within the page: Next.js keeps an empty alert of its own for route changes.
    await expect(page.getByRole("main").getByRole("alert")).toHaveText(
      "The username or password is incorrect.",
    );
    await expect(password).toBeFocused();
    await expect(password).toHaveValue("");
  });

  test("C2, C3: request an account by keyboard; a refused username takes the cursor and is read out", async ({
    page,
  }) => {
    await page.goto("/register");
    const username = page.getByRole("textbox", { name: "Username" });

    await tabTo(page, username);
    await page.keyboard.type("x");
    await tabOnTo(page, page.getByRole("textbox", { name: "Email" }));
    await page.keyboard.type("x@example.org");
    await tabOnTo(page, page.getByLabel("Password", { exact: true }));
    await page.keyboard.type("a passphrase of my own");
    await page.keyboard.press("Enter");

    await expectRefusedAt(username, "Use 3 to 32 letters");
  });
});

test("C2, C3: search by keyboard; the count is announced and Tab reaches the moment", async ({
  page,
}) => {
  await page.goto("/search");
  const searchBox = page.getByRole("searchbox", { name: "Word or phrase" });

  await tabTo(page, searchBox);
  await page.keyboard.type("Point 7:");
  await page.keyboard.press("Enter");

  await expect(
    page.getByRole("status").filter({ hasText: "match" }),
  ).toHaveText("1 video matches.");
  await tabTo(page, page.getByRole("link", { name: /^Play from 00:38/ }));
});

test("C2, C3: follow a channel by keyboard; the API's refusal takes the cursor and is read out", async ({
  page,
}) => {
  await page.goto("/channels");
  const channel = page.getByRole("textbox", {
    name: "Channel link, handle or ID",
  });

  await tabTo(page, channel);
  await page.keyboard.type("https://example.org/@someone");
  // Sent from the button, so that the cursor must come back to the field.
  await tabTo(page, page.getByRole("button", { name: "Follow channel" }));
  await page.keyboard.press("Enter");

  await expectRefusedAt(channel, "Only channel links on youtube.com");
  await expect(channel).toHaveValue("https://example.org/@someone");
});

test("C2, C3: ask for a range of dates by keyboard; the API's refusal takes the cursor to From", async ({
  page,
}) => {
  await page.goto("/schedule");
  const severalDates = page.getByRole("radio", { name: "Several dates" });

  await tabTo(
    page,
    page
      .getByRole("group", { name: "Which dates" })
      .getByRole("radio", { checked: true }),
  );
  for (let step = 0; step < 3 && !(await severalDates.isChecked()); step++) {
    await page.keyboard.press("ArrowDown");
  }
  await expect(severalDates).toBeChecked();
  const from = page.getByLabel("From");
  await tabOnTo(page, from);
  await from.fill("2026-01-01");
  // Tab first moves through the date's own parts (month, day, year).
  await tabTo(page, page.getByLabel("To", { exact: true }));
  await page.getByLabel("To", { exact: true }).fill("2026-12-05");
  // Sent from the button, so that the cursor must come back to the field.
  await tabTo(page, page.getByRole("button", { name: "Check for videos" }));
  await page.keyboard.press("Enter");

  await expectRefusedAt(from, "at most 31 days");
});

test("C2, C3: add a destination by keyboard; the API's refusal takes the cursor to the URL", async ({
  page,
}) => {
  await page.goto("/notifications");
  const slack = page.getByRole("radio", { name: "Slack" });

  await tabTo(page, page.getByRole("radio", { checked: true }).first());
  for (let step = 0; step < 3 && !(await slack.isChecked()); step++) {
    await page.keyboard.press("ArrowDown");
  }
  await expect(slack).toBeChecked();
  const webhook = page.getByRole("textbox", { name: "Webhook URL" });
  await tabTo(page, webhook);
  await page.keyboard.type("https://evil.example/hook");
  // Sent from the button, so that the cursor must come back to the field.
  await tabTo(page, page.getByRole("button", { name: "Add destination" }));
  await page.keyboard.press("Enter");

  await expectRefusedAt(webhook, "hooks.slack.com");
});

test("C2, C3: a lead-in out of bounds, typed by keyboard, keeps the cursor and is read out", async ({
  page,
}) => {
  await page.goto("/settings");
  const leadIn = page.getByLabel("Start before the moment, in seconds");

  await tabTo(page, leadIn);
  await page.keyboard.press("ControlOrMeta+A");
  await page.keyboard.type("31");
  await page.keyboard.press("Enter");

  await expectRefusedAt(leadIn, "Enter whole seconds, from 0 to");
});

test("C2, C3: change the password by keyboard; two different new passwords are refused at the second", async ({
  page,
}) => {
  await page.goto("/change-password");
  const current = page.getByLabel("Current password", { exact: true });

  await tabTo(page, current);
  await page.keyboard.type("not used: the form refuses first");
  // Each password field is followed by its own "Show" button.
  await tabTo(page, page.getByLabel("New password", { exact: true }));
  await page.keyboard.type("a new passphrase of mine");
  await tabTo(page, page.getByLabel("New password again", { exact: true }));
  await page.keyboard.type("a different passphrase");
  await page.keyboard.press("Enter");

  await expectRefusedAt(
    page.getByLabel("New password again", { exact: true }),
    "The two new passwords differ.",
  );
});

test("C2, C3: create an account by keyboard; a bad username takes the cursor and is read out", async ({
  page,
}) => {
  await page.goto("/admin");
  const username = page.getByRole("textbox", { name: "Username" });

  await tabTo(page, username);
  await page.keyboard.type("x");
  await tabOnTo(page, page.getByRole("textbox", { name: "Email" }));
  await page.keyboard.type("x@example.org");
  await page.keyboard.press("Enter");

  await expectRefusedAt(username, "Use 3 to 32 letters");
});
