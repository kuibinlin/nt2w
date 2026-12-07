import { expect, test, type Page } from "@playwright/test";

import { checkWithAxe } from "./axe";
import { SIGNED_OUT } from "./session";

// WI-021 C8: the Settings page in a real browser, against the real API, at
// phone and desktop widths (one per project).
//
// Both projects run at once as the same user, and other tests read that
// user's dates and playback links, so the real API only ever saves the
// settings the user already has. A save that changes them is answered here,
// in the browser (answerSave), after checking what the page sent.

const SAVED_NOW =
  /^Settings saved\. Times are in Singapore \(GMT\+8\), and links start 3 seconds before the moment\.$/;
// London's offset depends on the date, and browsers write GMT+0 either way.
const LONDON = String.raw`London \(GMT(\+0|\+1)?\)`;
const DEVICE_IN_LONDON = new RegExp(`^This device is set to ${LONDON}\\.$`);

/** Answer a save here, as the API would, and keep what the page sent. */
async function answerSave(page: Page) {
  const sent: unknown[] = [];
  await page.route("**/api/preferences", async (route) => {
    const request = route.request();
    if (request.method() !== "PUT") return route.fallback();
    const body = request.postDataJSON() as Record<string, unknown>;
    sent.push(body);
    const current = (await (
      await route.fetch({ method: "GET" })
    ).json()) as Record<string, unknown>;
    return route.fulfill({ json: { ...current, ...body } });
  });
  return sent;
}

test("C8: Settings opens from the Account menu and shows the user's own settings", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Account" }).click();
  await page.getByRole("menuitem", { name: "Settings" }).click();

  await expect(page).toHaveURL("/settings");
  await expect(
    page.getByRole("heading", { name: "Settings", level: 1 }),
  ).toBeVisible();
  await expect(page.getByLabel("Your time zone")).toHaveValue("Asia/Singapore");
  await expect(
    page.getByLabel("Start before the moment, in seconds"),
  ).toHaveValue("3");
  await expect(page.getByText(/opens at 02:31\./)).toBeVisible();
});

test("C8: saving the settings one has goes through the real API and says so", async ({
  page,
}) => {
  await page.goto("/settings");
  await page.getByRole("button", { name: "Save settings" }).click();

  await expect(
    page.getByRole("status").filter({ hasText: SAVED_NOW }),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Your time zone")).toHaveValue("Asia/Singapore");
});

test.describe("on a device in another time zone", () => {
  test.use({ timezoneId: "Europe/London" });

  test("C8: the device's zone is offered, and a new zone and lead-in are sent to be saved", async ({
    page,
  }) => {
    const sent = await answerSave(page);
    await page.goto("/settings");

    await expect(page.getByText(DEVICE_IN_LONDON)).toBeVisible();
    await page.getByRole("button", { name: "Use London" }).click();
    await expect(page.getByLabel("Your time zone")).toHaveValue(
      "Europe/London",
    );
    // The button goes away once used; focus stays on the field.
    await expect(page.getByLabel("Your time zone")).toBeFocused();
    await page.getByLabel("Start before the moment, in seconds").fill("10");
    await expect(
      page.getByRole("status").filter({ hasText: "Not saved yet." }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Save settings" }).click();

    await expect(
      page.getByRole("status").filter({
        hasText: new RegExp(
          `^Settings saved\\. Times are in ${LONDON}, and links start 10 seconds before the moment\\.$`,
        ),
      }),
    ).toBeVisible();
    expect(sent).toEqual([{ timezone: "Europe/London", lead_in_seconds: 10 }]);
    await expect(page.getByText(DEVICE_IN_LONDON)).toBeHidden();
  });
});

test("C8: a lead-in out of bounds is refused where it was typed, and nothing is sent", async ({
  page,
}) => {
  const sent = await answerSave(page);
  await page.goto("/settings");
  await page.getByLabel("Start before the moment, in seconds").fill("31");
  await page.getByRole("button", { name: "Save settings" }).click();

  await expect(
    page.getByText("Enter whole seconds, from 0 to 30."),
  ).toBeVisible();
  await expect(
    page.getByLabel("Start before the moment, in seconds"),
  ).toHaveAttribute("aria-invalid", "true");
  expect(sent).toEqual([]);
});

test.describe("signed out", () => {
  test.use({ storageState: SIGNED_OUT });

  test("C8: the Settings page sends a stranger to sign in", async ({
    page,
  }) => {
    await page.goto("/settings");
    await expect(page).toHaveURL("/login?next=%2Fsettings");
  });
});

for (const colourScheme of ["light", "dark"] as const) {
  test.describe(`in ${colourScheme}`, () => {
    test.use({ timezoneId: "Europe/London" });

    test(`C8: the Settings page passes axe in ${colourScheme}, with a suggestion and a refusal shown`, async ({
      page,
    }) => {
      await page.emulateMedia({ colorScheme: colourScheme });
      await page.goto("/settings");
      await page.getByText(DEVICE_IN_LONDON).waitFor();
      await checkWithAxe(page);

      await page.getByLabel("Start before the moment, in seconds").fill("31");
      await page.getByRole("button", { name: "Save settings" }).click();
      await page.getByText("Enter whole seconds, from 0 to 30.").waitFor();
      await checkWithAxe(page);
    });
  });
}
