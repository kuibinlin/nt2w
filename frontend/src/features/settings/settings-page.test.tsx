import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Preferences } from "@/features/settings/preferences-api";
import { SettingsPage } from "@/features/settings/settings-page";

// WI-021 C7: the Settings page in each of its states, from the person's side,
// with the API replaced by a stub.

const router = { refresh: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const fetchMock = vi.fn<typeof fetch>();

const PREFERENCES: Preferences = {
  timezone: "Asia/Singapore",
  timezone_is_default: false,
  lead_in_seconds: 3,
  max_lead_in_seconds: 30,
  timezones: [
    "America/Argentina/Buenos_Aires",
    "America/Los_Angeles",
    "Asia/Shanghai",
    "Asia/Singapore",
    "Europe/London",
    "UTC",
  ],
};

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

/** An API with these settings; `onSave` answers a PUT, by default saving what was sent. */
function serve(
  preferences: Preferences,
  onSave: (body: { timezone: string; lead_in_seconds: number }) => Response = (
    body,
  ) => json(200, { ...preferences, ...body }),
) {
  fetchMock.mockImplementation((_input, init) => {
    if (init?.method === "PUT") {
      return Promise.resolve(
        onSave(
          JSON.parse(init.body as string) as {
            timezone: string;
            lead_in_seconds: number;
          },
        ),
      );
    }
    return Promise.resolve(json(200, preferences));
  });
}

/** The zone this browser says it is in. */
function deviceIn(timeZone: string) {
  const options = new Intl.DateTimeFormat("en-GB").resolvedOptions();
  vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockReturnValue({
    ...options,
    timeZone,
  });
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  // Another page's answer, dated in the old zone, as if visited before.
  queryClient.setQueryData(["schedule"], { timezone: "Asia/Singapore" });
  render(
    <QueryClientProvider client={queryClient}>
      <SettingsPage />
    </QueryClientProvider>,
  );
  return queryClient;
}

function puts() {
  return fetchMock.mock.calls
    .filter(([, init]) => init?.method === "PUT")
    .map(([, init]) => JSON.parse(init?.body as string) as unknown);
}

function zoneSelect() {
  return screen.getByLabelText<HTMLSelectElement>("Your time zone");
}

function leadInField() {
  return screen.getByLabelText<HTMLInputElement>(
    "Start before the moment, in seconds",
  );
}

function statusTexts() {
  return screen.getAllByRole("status").map((status) => status.textContent);
}

beforeEach(() => {
  // Winter in London and Los Angeles, so that their offsets are known.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-08T04:00:00Z"));
  vi.stubGlobal("fetch", fetchMock);
  deviceIn("Asia/Singapore");
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  fetchMock.mockReset();
  router.refresh.mockReset();
});

describe("the Settings page", () => {
  it("says it is loading until the API answers", async () => {
    fetchMock.mockReturnValue(new Promise(() => undefined));
    renderPage();

    expect(
      (await screen.findAllByRole("status")).map(
        (status) => status.textContent,
      ),
    ).toContain("Loading your settings…");
  });

  it("says plainly when the settings cannot be loaded, and tries again", async () => {
    fetchMock.mockResolvedValueOnce(json(500, { code: "internal_error" }));
    renderPage();

    expect(
      await screen.findByText("Your settings could not be loaded"),
    ).toBeTruthy();
    serve(PREFERENCES);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByLabelText("Your time zone")).toBeTruthy();
  });

  it("shows the user's zone and lead-in, with what the lead-in does", async () => {
    serve(PREFERENCES);
    renderPage();

    expect(
      (await screen.findByLabelText<HTMLSelectElement>("Your time zone")).value,
    ).toBe("Asia/Singapore");
    expect(leadInField().value).toBe("3");
    expect(
      screen.getByText(
        /With 3 seconds, a sentence said at 02:34 opens at 02:31\./,
      ),
    ).toBeTruthy();
    expect(screen.getByText(/^Asia\/Singapore \(GMT\+8\)\./)).toBeTruthy();
    // Grouped by area, labelled by place and offset.
    const buenosAires = screen.getByRole<HTMLOptionElement>("option", {
      name: "Buenos Aires, Argentina (GMT-3)",
    });
    expect(buenosAires.value).toBe("America/Argentina/Buenos_Aires");
    expect(buenosAires.parentElement?.getAttribute("label")).toBe("America");
    // The device is in the same zone: nothing to suggest.
    expect(screen.queryByRole("button", { name: /^Use / })).toBeNull();
  });

  it("says the zone is NT2W's default until the user chooses one", async () => {
    serve({ ...PREFERENCES, timezone_is_default: true });
    renderPage();

    expect(
      await screen.findByText(
        /^NT2W's default, Asia\/Singapore \(GMT\+8\), until you choose yours\./,
      ),
    ).toBeTruthy();
    fireEvent.change(zoneSelect(), { target: { value: "Asia/Shanghai" } });
    expect(screen.getByText(/^Asia\/Shanghai \(GMT\+8\)\./)).toBeTruthy();
  });

  it("suggests the device's zone when it differs, and changes nothing until saved", async () => {
    deviceIn("Europe/London");
    serve(PREFERENCES);
    renderPage();

    expect(
      await screen.findByText(/^This device is set to London \(GMT(\+0)?\)\.$/),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Use London" }));

    expect(zoneSelect().value).toBe("Europe/London");
    // The button has gone; focus stays on the field rather than being lost.
    await waitFor(() => expect(document.activeElement).toBe(zoneSelect()));
    expect(statusTexts()).toContain("Not saved yet.");
    expect(puts()).toEqual([]);
    expect(screen.queryByText(/^This device is set to/)).toBeNull();
  });

  it("saves both settings, says so, and has the other pages read again", async () => {
    serve(PREFERENCES);
    const queryClient = renderPage();
    fireEvent.change(await screen.findByLabelText("Your time zone"), {
      target: { value: "America/Los_Angeles" },
    });
    fireEvent.change(leadInField(), { target: { value: "10" } });
    expect(
      screen.getByText(
        /With 10 seconds, a sentence said at 02:34 opens at 02:24\./,
      ),
    ).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));

    await waitFor(() =>
      expect(statusTexts()).toContain(
        "Settings saved. Times are in Los Angeles (GMT-8), and links start 10 seconds before the moment.",
      ),
    );
    expect(puts()).toEqual([
      { timezone: "America/Los_Angeles", lead_in_seconds: 10 },
    ]);
    expect(router.refresh).toHaveBeenCalled();
    expect(queryClient.getQueryState(["schedule"])?.isInvalidated).toBe(true);
  });

  it("says a lead-in of nothing starts at the moment itself", async () => {
    serve(PREFERENCES);
    renderPage();
    fireEvent.change(
      await screen.findByLabelText("Start before the moment, in seconds"),
      {
        target: { value: "0" },
      },
    );
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));

    await waitFor(() =>
      expect(statusTexts()).toContain(
        "Settings saved. Times are in Singapore (GMT+8), and links start at the moment itself.",
      ),
    );
  });

  it.each(["31", "-1", "2.5", ""])(
    "refuses a lead-in of %j before asking the API",
    async (value) => {
      serve(PREFERENCES);
      renderPage();
      fireEvent.change(
        await screen.findByLabelText("Start before the moment, in seconds"),
        {
          target: { value },
        },
      );
      fireEvent.click(screen.getByRole("button", { name: "Save settings" }));

      expect(
        await screen.findByText("Enter whole seconds, from 0 to 30."),
      ).toBeTruthy();
      expect(leadInField().getAttribute("aria-invalid")).toBe("true");
      expect(puts()).toEqual([]);
    },
  );

  it("shows the API's refusal of a zone beside the zone", async () => {
    serve(PREFERENCES, () =>
      json(422, {
        code: "validation_failed",
        errors: [
          {
            field: "body.timezone",
            message:
              "Choose a time zone from the list, such as Asia/Singapore.",
          },
        ],
      }),
    );
    renderPage();
    fireEvent.change(await screen.findByLabelText("Your time zone"), {
      target: { value: "Asia/Shanghai" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));

    expect(
      await screen.findByText(
        "Choose a time zone from the list, such as Asia/Singapore.",
      ),
    ).toBeTruthy();
    expect(zoneSelect().getAttribute("aria-invalid")).toBe("true");
    expect(zoneSelect().value).toBe("Asia/Shanghai");
    expect(document.activeElement).toBe(zoneSelect());
  });

  it("says when saving did not work, keeping what was chosen", async () => {
    serve(PREFERENCES, () =>
      json(500, { code: "internal_error", request_id: "abc123" }),
    );
    renderPage();
    fireEvent.change(await screen.findByLabelText("Your time zone"), {
      target: { value: "Europe/London" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Saving your settings did not work. Try again. If it keeps failing, give an administrator the reference abc123.",
    );
    expect(zoneSelect().value).toBe("Europe/London");
    expect(statusTexts()).toContain("Not saved yet.");
  });

  it("keeps a saved zone that the list does not offer", async () => {
    serve({ ...PREFERENCES, timezone: "US/Eastern" });
    renderPage();

    expect(
      (await screen.findByLabelText<HTMLSelectElement>("Your time zone")).value,
    ).toBe("US/Eastern");
  });
});
