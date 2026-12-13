import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  Schedule,
  SyncRequest,
  SyncRun,
} from "@/features/schedule/schedule-api";
import { SchedulePage } from "@/features/schedule/schedule-page";

// WI-019 C12: the Schedule page in each of its states, from the person's side,
// with the API replaced by a stub.

const fetchMock = vi.fn<typeof fetch>();

const DEFAULT_SCHEDULE: Schedule = {
  check_times: ["08:00:00", "12:00:00", "20:00:00"],
  interval_minutes: null,
  enabled: true,
  next_check_at: "2026-12-08T12:00:00Z",
  is_default: true,
  timezone: "Asia/Singapore",
  timezone_is_default: false,
  min_interval_minutes: 5,
  max_check_days: 31,
};

function run(name: string | null, changes: Partial<SyncRun> = {}): SyncRun {
  return {
    channel: {
      youtube_channel_id: "UCabcdefghijklmnopqrstuv",
      name,
      youtube_url: "https://www.youtube.com/channel/UCabcdefghijklmnopqrstuv",
    },
    status: "succeeded",
    window_start: "2026-12-04T16:00:00Z",
    window_end: "2026-12-05T16:00:00Z",
    window_shortened: false,
    discovered_count: 2,
    completed_at: "2026-12-08T04:01:00Z",
    ...changes,
  };
}

function request(
  id: string,
  changes: Partial<SyncRequest> = {},
  runs: SyncRun[] = [run("Example Channel")],
): SyncRequest {
  return {
    id,
    trigger: "manual",
    status: "succeeded",
    created_at: "2026-12-08T04:00:00Z",
    from_date: "2026-12-05",
    to_date: "2026-12-05",
    runs,
    ...changes,
  };
}

function json(status: number, body: unknown, headers: HeadersInit = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

type Answer = (method: string, path: string, body: unknown) => Response | null;

/** An API with this schedule and these checks; `answer` may answer a request first. */
function serve(
  schedule: Schedule,
  checks: SyncRequest[],
  answer: Answer = () => null,
) {
  fetchMock.mockImplementation((input, init) => {
    const url = new URL(input as string, "http://nt2w.test");
    const method = init?.method ?? "GET";
    const body: unknown = init?.body ? JSON.parse(init.body as string) : null;
    const special = answer(method, url.pathname, body);
    if (special) return Promise.resolve(special);
    if (url.pathname === "/api/schedule") {
      if (method === "PUT") {
        const saved = {
          ...schedule,
          ...(body as Partial<Schedule>),
          check_times: (body as { check_times: string[] }).check_times.map(
            (time) => `${time}:00`,
          ),
          is_default: false,
        };
        return Promise.resolve(json(200, saved));
      }
      return Promise.resolve(json(200, schedule));
    }
    if (url.pathname === "/api/subscriptions") {
      return Promise.resolve(
        json(200, {
          items: [
            {
              id: "sub-1",
              enabled: true,
              created_at: "2026-12-01T00:00:00Z",
              initial_sync_completed_at: "2026-12-01T00:01:00Z",
              channel: run("Example Channel").channel,
            },
          ],
          next_cursor: null,
        }),
      );
    }
    if (method === "POST") {
      const created = {
        ...request("new", { status: "pending" }, [
          run("Example Channel", { status: "pending", discovered_count: null }),
        ]),
        already_requested: false,
      };
      checks.unshift(created);
      return Promise.resolve(json(202, created));
    }
    return Promise.resolve(json(200, { items: checks, next_cursor: null }));
  });
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <SchedulePage />
    </QueryClientProvider>,
  );
}

function sentBodies(method: string) {
  return fetchMock.mock.calls
    .filter(([, init]) => (init?.method ?? "GET") === method)
    .map(([, init]) => JSON.parse(init?.body as string) as unknown);
}

/** The paragraph whose whole text matches: outcomes hold channel names in their own spans. */
function paragraph(text: RegExp) {
  return screen.getByText(
    (_, element) =>
      element?.tagName === "P" && text.test(element.textContent ?? ""),
  );
}

function statusTexts() {
  return screen.getAllByRole("status").map((status) => status.textContent);
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

describe("the schedule", () => {
  it("says it is loading until the API answers", async () => {
    fetchMock.mockReturnValue(new Promise(() => undefined));
    renderPage();

    expect(
      (await screen.findAllByRole("status")).map(
        (status) => status.textContent,
      ),
    ).toContain("Loading your schedule…");
  });

  it("says plainly when the schedule cannot be loaded, and offers to try again", async () => {
    fetchMock.mockResolvedValue(json(500, { code: "internal_error" }));
    renderPage();

    expect(
      await screen.findByText("Your schedule could not be loaded"),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("says the zone is NT2W's default until the user chooses one, even while checks are off", async () => {
    serve(
      { ...DEFAULT_SCHEDULE, enabled: false, timezone_is_default: true },
      [],
    );
    renderPage();

    const line = await screen.findByText(
      /^Times are in NT2W's default time zone, Singapore \(GMT\+8\), until you choose yours\./,
    );
    // Not inside the switched-off fieldset, so neither it nor its link looks disabled.
    expect(line.closest("fieldset")).toBeNull();
    expect(
      within(line).getByRole("link", { name: "Change it in Settings" }),
    ).toBeTruthy();
  });

  it("shows the standard times, the time zone and the next check", async () => {
    serve(DEFAULT_SCHEDULE, []);
    renderPage();

    expect(
      await screen.findByText(
        /Next check: .*20:00\. These are the standard times until you save your own\./,
      ),
    ).toBeTruthy();
    // The user's own zone (UX-055), with the way to change it.
    expect(
      screen.getByText(/^Times are in your time zone, Singapore \(GMT\+8\)\./),
    ).toBeTruthy();
    expect(
      screen
        .getByRole("link", { name: "Change it in Settings" })
        .getAttribute("href"),
    ).toBe("/settings");
    const times = within(screen.getByRole("list", { name: "Check times" }))
      .getAllByLabelText(/Check time/)
      .map((input) => (input as HTMLInputElement).value);
    expect(times).toEqual(["08:00", "12:00", "20:00"]);
  });

  it("keeps the focus where a removed time was, and says a change is not saved yet", async () => {
    serve(DEFAULT_SCHEDULE, []);
    renderPage();
    await screen.findByLabelText("Check time 1");

    fireEvent.click(
      screen.getByRole("button", { name: "Remove check time 2" }),
    );

    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByLabelText("Check time 2"),
      ),
    );
    expect(screen.getByLabelText<HTMLInputElement>("Check time 2").value).toBe(
      "20:00",
    );
    expect(statusTexts()).toContain("Not saved yet.");
  });

  it("saves changed times and says when the next check is", async () => {
    serve(DEFAULT_SCHEDULE, []);
    renderPage();
    await screen.findByLabelText("Check time 1");

    fireEvent.click(
      screen.getByRole("button", { name: "Remove check time 2" }),
    );
    fireEvent.change(screen.getByLabelText("Check time 1"), {
      target: { value: "07:30" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save schedule" }));

    await waitFor(() =>
      expect(
        statusTexts().some((text) => text?.startsWith("Schedule saved.")),
      ).toBe(true),
    );
    expect(sentBodies("PUT")).toEqual([
      {
        enabled: true,
        check_times: ["07:30", "20:00"],
        interval_minutes: null,
      },
    ]);
  });

  it("refuses the same time twice before asking the API", async () => {
    serve(DEFAULT_SCHEDULE, []);
    renderPage();
    await screen.findByLabelText("Check time 1");

    fireEvent.change(screen.getByLabelText("Check time 2"), {
      target: { value: "08:00" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save schedule" }));

    expect(
      await screen.findByText("This time is already listed."),
    ).toBeTruthy();
    expect(sentBodies("PUT")).toEqual([]);
  });

  it("offers intervals no shorter than the server allows, and shows its refusal at the field", async () => {
    serve({ ...DEFAULT_SCHEDULE, min_interval_minutes: 30 }, [], (method) =>
      method === "PUT"
        ? json(422, {
            code: "validation_failed",
            detail: "Check at most every 60 minutes.",
            errors: [
              {
                field: "body.interval_minutes",
                message: "Check at most every 60 minutes.",
              },
            ],
          })
        : null,
    );
    renderPage();
    fireEvent.click(await screen.findByLabelText("Every so often"));

    const options = Array.from(
      screen.getByLabelText<HTMLSelectElement>("How often").options,
    ).map((option) => option.text);
    expect(options[0]).toBe("Every 30 minutes");
    fireEvent.click(screen.getByRole("button", { name: "Save schedule" }));

    expect(
      await screen.findByText("Check at most every 60 minutes."),
    ).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByLabelText("How often"));
  });

  it("says that paused checks keep their times", async () => {
    serve(
      {
        ...DEFAULT_SCHEDULE,
        enabled: false,
        next_check_at: null,
        is_default: false,
      },
      [],
    );
    renderPage();

    expect(
      await screen.findByText(
        "Automatic checks are paused. Your times are kept for when you switch them back on.",
      ),
    ).toBeTruthy();
    expect(
      screen.getByLabelText<HTMLInputElement>("Check my channels automatically")
        .checked,
    ).toBe(false);
  });
});

describe("checking a date", () => {
  it("asks for yesterday for all channels, says so at once and shows the check below", async () => {
    serve(DEFAULT_SCHEDULE, []);
    renderPage();
    await screen.findByText("No checks yet");

    fireEvent.click(screen.getByRole("button", { name: "Check for videos" }));

    await waitFor(() =>
      expect(statusTexts()).toContain(
        "Checking 1 channel. You can leave this page: the result appears just below, under Recent checks.",
      ),
    );
    const [asked] = sentBodies("POST") as [Record<string, unknown>];
    expect(asked.from_date).toBe(asked.to_date);
    expect(asked.subscription_id).toBeNull();
    await waitFor(() =>
      expect(paragraph(/Waiting to check Example Channel\./)).toBeTruthy(),
    );
  });

  it("asks for a range for one channel, and shows a refused date under its field", async () => {
    serve(DEFAULT_SCHEDULE, [], (method) =>
      method === "POST"
        ? json(422, {
            code: "validation_failed",
            detail: "Choose at most 31 days at a time.",
            errors: [
              {
                field: "body.from_date",
                message: "Choose at most 31 days at a time.",
              },
            ],
          })
        : null,
    );
    renderPage();
    fireEvent.click(await screen.findByLabelText("Several dates"));
    fireEvent.change(screen.getByLabelText("From"), {
      target: { value: "2026-01-01" },
    });
    fireEvent.change(screen.getByLabelText("To"), {
      target: { value: "2026-12-05" },
    });
    await screen.findByRole("option", { name: "Example Channel" });
    fireEvent.change(screen.getByLabelText("Which channels"), {
      target: { value: "sub-1" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check for videos" }));

    expect(
      await screen.findByText("Choose at most 31 days at a time."),
    ).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByLabelText("From"));
    expect(sentBodies("POST")).toEqual([
      {
        from_date: "2026-01-01",
        to_date: "2026-12-05",
        subscription_id: "sub-1",
      },
    ]);
  });

  it("asks for a date before sending a check of another date", async () => {
    serve(DEFAULT_SCHEDULE, []);
    renderPage();
    fireEvent.click(await screen.findByLabelText("Another date"));
    fireEvent.click(screen.getByRole("button", { name: "Check for videos" }));

    expect(await screen.findByText("Choose a date.")).toBeTruthy();
    expect(sentBodies("POST")).toEqual([]);
  });

  it("shows the API's own words when too many checks were asked for", async () => {
    const detail =
      "You have asked for 10 checks in the last hour. Try again in 12 minutes.";
    serve(DEFAULT_SCHEDULE, [], (method) =>
      method === "POST"
        ? json(
            429,
            { code: "too_many_syncs", detail },
            { "retry-after": "700" },
          )
        : null,
    );
    renderPage();
    fireEvent.click(
      await screen.findByRole("button", { name: "Check for videos" }),
    );

    expect((await screen.findByRole("alert")).textContent).toBe(detail);
  });
});

describe("checking a date, made clearer (WI-041)", () => {
  it("C1 (UX-054): with no channel switched on, says there is nothing to check and links to Channels instead of the form", async () => {
    serve(DEFAULT_SCHEDULE, [], (method, path) =>
      path === "/api/subscriptions"
        ? json(200, {
            // Paused: there is nothing to check.
            items: [
              {
                id: "sub-1",
                enabled: false,
                created_at: "2026-12-01T00:00:00Z",
                initial_sync_completed_at: "2026-12-01T00:01:00Z",
                channel: run("Example Channel").channel,
              },
            ],
            next_cursor: null,
          })
        : null,
    );
    renderPage();

    const link = await screen.findByRole("link", {
      name: "Follow or resume one on Channels",
    });
    expect(link.getAttribute("href")).toBe("/channels");
    expect(paragraph(/^You have no channels switched on/)).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: "Check for videos" }),
    ).toBeNull();
  });

  it("C1: with a channel switched on, offers the form", async () => {
    serve(DEFAULT_SCHEDULE, []);
    renderPage();

    await screen.findByRole("option", { name: "Example Channel" });
    expect(
      screen.getByRole("button", { name: "Check for videos" }),
    ).toBeTruthy();
    expect(screen.queryByText(/You have no channels switched on/)).toBeNull();
  });

  it("C3, C4 (UX-057): says the operator's range limit before anything is sent, and writes each chosen date out", async () => {
    serve({ ...DEFAULT_SCHEDULE, max_check_days: 14 }, []);
    renderPage();

    fireEvent.click(await screen.findByLabelText("Several dates"));
    expect(
      screen.getByText("Up to 14 days from the first date to the last."),
    ).toBeTruthy();
    for (const field of ["From", "To"]) {
      expect(
        screen.getByLabelText(field).getAttribute("aria-describedby"),
      ).toContain("check-range-limit");
    }
    fireEvent.change(screen.getByLabelText("From"), {
      target: { value: "2026-11-28" },
    });
    fireEvent.change(screen.getByLabelText("To"), {
      target: { value: "2026-12-05" },
    });

    expect(
      screen.getByLabelText("From").getAttribute("aria-describedby"),
    ).toContain("check-from-chosen");
    expect(document.getElementById("check-from-chosen")?.textContent).toBe(
      "28 Nov 2026",
    );
    expect(document.getElementById("check-to-chosen")?.textContent).toBe(
      "5 Dec 2026",
    );
    expect(sentBodies("POST")).toEqual([]);
  });
});

describe("leaving with unsaved changes (WI-041 C6, UX-070)", () => {
  async function changeATime() {
    await screen.findByLabelText("Check time 1");
    fireEvent.click(
      screen.getByRole("button", { name: "Remove check time 2" }),
    );
    await waitFor(() => expect(statusTexts()).toContain("Not saved yet."));
  }

  it("asks before following Change it in Settings, and Stay keeps the changes", async () => {
    serve(DEFAULT_SCHEDULE, []);
    renderPage();
    await changeATime();

    const settings = screen.getByRole("link", {
      name: "Change it in Settings",
    });
    const followed = fireEvent.click(settings);

    expect(followed).toBe(false); // the navigation was stopped
    const question = screen.getByRole("group", {
      name: "Leave without saving?",
    });
    expect(
      within(question)
        .getByRole("link", { name: "Leave without saving" })
        .getAttribute("href"),
    ).toBe("/settings");
    fireEvent.click(
      within(question).getByRole("button", { name: "Stay and keep editing" }),
    );
    expect(
      screen.queryByRole("group", { name: "Leave without saving?" }),
    ).toBeNull();
    expect(document.activeElement).toBe(settings);
    expect(statusTexts()).toContain("Not saved yet.");
  });

  it("does not ask again by itself once the changes are saved", async () => {
    serve(DEFAULT_SCHEDULE, []);
    renderPage();
    await changeATime();
    fireEvent.click(
      screen.getByRole("link", { name: "Change it in Settings" }),
    );
    screen.getByRole("group", { name: "Leave without saving?" });

    fireEvent.click(screen.getByRole("button", { name: "Save schedule" }));
    await waitFor(() => expect(statusTexts()).not.toContain("Not saved yet."));
    fireEvent.click(
      screen.getByRole("button", { name: "Remove check time 1" }),
    );

    await waitFor(() => expect(statusTexts()).toContain("Not saved yet."));
    expect(
      screen.queryByRole("group", { name: "Leave without saving?" }),
    ).toBeNull();
  });

  it("follows the link at once when nothing is unsaved", async () => {
    serve(DEFAULT_SCHEDULE, []);
    renderPage();
    await screen.findByLabelText("Check time 1");

    const followed = fireEvent.click(
      screen.getByRole("link", { name: "Change it in Settings" }),
    );

    expect(followed).toBe(true);
    expect(
      screen.queryByRole("group", { name: "Leave without saving?" }),
    ).toBeNull();
  });

  it("asks the browser to confirm closing the tab only while changes are unsaved", async () => {
    serve(DEFAULT_SCHEDULE, []);
    renderPage();
    await screen.findByLabelText("Check time 1");
    const unload = () => {
      const event = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(event);
      return event.defaultPrevented;
    };
    expect(unload()).toBe(false);

    await changeATime();

    expect(unload()).toBe(true);
  });
});

describe("recent checks", () => {
  it("shows each kind of check and how it went, in words as well as a badge", async () => {
    serve(DEFAULT_SCHEDULE, [
      request("pending", { status: "pending" }, [
        run("Example Channel", { status: "pending", discovered_count: null }),
      ]),
      request(
        "running",
        {
          trigger: "scheduled",
          status: "running",
          from_date: null,
          to_date: null,
        },
        [
          run("Example Channel"),
          run("中文频道", { status: "running", discovered_count: null }),
        ],
      ),
      request("done", { from_date: "2026-12-03", to_date: "2026-12-05" }),
      request(
        "failed",
        {
          trigger: "scheduled",
          status: "failed",
          from_date: null,
          to_date: null,
        },
        [
          run("Example Channel", { status: "failed", discovered_count: null }),
          run("Another", { window_shortened: true }),
        ],
      ),
      request(
        "cancelled",
        {
          trigger: "initial",
          status: "cancelled",
          from_date: null,
          to_date: null,
        },
        [
          run("A channel with a very long name that goes on and on and on", {
            status: "cancelled",
            discovered_count: null,
          }),
        ],
      ),
    ]);
    renderPage();

    await screen.findByText("Check of 3 Dec 2026 to 5 Dec 2026");
    expect(
      paragraph(/Waiting to check Example Channel\. You can leave this page\./),
    ).toBeTruthy();
    expect(screen.getByText(/1 of 2 channels checked so far\./)).toBeTruthy();
    expect(screen.getByText("Check of 3 Dec 2026 to 5 Dec 2026")).toBeTruthy();
    expect(
      paragraph(/· Example Channel checked, 2 videos found\.$/),
    ).toBeTruthy();
    expect(
      paragraph(
        /1 of 2 channels could not be checked; the other found 2 videos\. The next check tries again\.$/,
      ),
    ).toBeTruthy();
    expect(
      paragraph(
        /^NT2W was away for a long time: Another was checked only from .* Ask for a check of earlier dates/,
      ),
    ).toBeTruthy();
    expect(
      paragraph(
        /Cancelled: A channel with a very long name that goes on and on and on was paused or removed/,
      ),
    ).toBeTruthy();
    expect(
      screen.getByText(
        "First sync of A channel with a very long name that goes on and on and on",
      ),
    ).toBeTruthy();
    expect(screen.getByText("中文频道")).toBeTruthy();
    for (const label of [
      "Waiting",
      "Checking",
      "Done",
      "Failed",
      "Cancelled",
    ]) {
      expect(screen.getAllByText(label).length).toBeGreaterThan(0);
    }
  });

  describe("the videos a check of past dates found (WI-038 C5, UX-099)", () => {
    const linksNamed = (name: string) =>
      screen
        .queryAllByRole("link", { name })
        .map((link) => link.getAttribute("href"));

    it("links each channel's videos of the checked dates, and nothing that found none", async () => {
      serve(DEFAULT_SCHEDULE, [
        request("one", { from_date: "2026-11-20", to_date: "2026-11-26" }),
        request("several", { from_date: "2026-11-01", to_date: "2026-11-02" }, [
          run("<b>Example</b> Channel", {
            discovered_count: 3,
            channel: {
              youtube_channel_id: "UCexample000000000000000",
              name: "<b>Example</b> Channel",
              youtube_url: "",
            },
          }),
          run("Quiet Channel", { discovered_count: 0 }),
        ]),
      ]);
      renderPage();
      await screen.findByText("Check of 20 Nov 2026 to 26 Nov 2026");

      expect(linksNamed("2 videos found")).toEqual([
        "/videos?channel=UCabcdefghijklmnopqrstuv&from=2026-11-20&to=2026-11-26",
      ]);
      expect(screen.getByText("<b>Example</b> Channel")).toBeTruthy();
      expect(screen.getByText("0 videos found")).toBeTruthy();
      expect(linksNamed("0 videos found")).toEqual([]);
      // The sentence for all the channels links to all of them on those dates.
      expect(paragraph(/· 2 channels checked, 3 videos found\.$/)).toBeTruthy();
      expect(linksNamed("3 videos found")).toEqual([
        "/videos?from=2026-11-01&to=2026-11-02",
        "/videos?channel=UCexample000000000000000&from=2026-11-01&to=2026-11-02",
      ]);
    });

    it("links nothing for a scheduled check or a first sync, whose videos are in the Feed", async () => {
      serve(DEFAULT_SCHEDULE, [
        request("scheduled", {
          trigger: "scheduled",
          from_date: null,
          to_date: null,
        }),
        request(
          "initial",
          { trigger: "initial", from_date: null, to_date: null },
          [run("Second Channel")],
        ),
      ]);
      renderPage();
      await screen.findByText("Scheduled check");

      expect(
        paragraph(/· Example Channel checked, 2 videos found\.$/),
      ).toBeTruthy();
      expect(
        paragraph(/· Second Channel checked, 2 videos found\.$/),
      ).toBeTruthy();
      const toVideos = screen
        .queryAllByRole("link")
        .filter((link) => link.getAttribute("href")?.startsWith("/videos"));
      expect(toVideos).toEqual([]);
    });
  });

  it("says what will appear when there are no checks yet", async () => {
    serve(DEFAULT_SCHEDULE, []);
    renderPage();

    expect(await screen.findByText("No checks yet")).toBeTruthy();
  });

  it("says plainly when the checks cannot be loaded", async () => {
    serve(DEFAULT_SCHEDULE, [], (_, path) =>
      path === "/api/sync-requests"
        ? json(500, { code: "internal_error" })
        : null,
    );
    renderPage();

    expect(
      await screen.findByText("Your recent checks could not be loaded"),
    ).toBeTruthy();
  });
});
