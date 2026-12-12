import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { JobsOverview } from "@/features/admin/jobs-api";
import { JobsPage } from "@/features/admin/jobs-page";
import { TimeZoneProvider } from "@/shared/lib/time-zone";

// WI-026 C3: the Admin jobs page in each of its states, from the
// administrator's side, with the API replaced by a stub.

const fetchMock = vi.fn<typeof fetch>();

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

const STAGES = [
  "discovery",
  "process_video",
  "summarise_video",
  "delivery",
] as const;

const QUIET: JobsOverview = {
  queues: STAGES.map((stage) => ({
    stage,
    waiting: 0,
    waiting_to_retry: 0,
    running: 0,
    oldest_due_seconds: null,
  })),
  outcomes: STAGES.map((stage) => ({
    stage,
    succeeded: 0,
    failed: 0,
    retried: 0,
  })),
  window_hours: 24,
  scheduler: {
    last_beat_at: "2026-12-08T03:59:00Z",
    age_seconds: 60,
    is_stale: false,
    stale_after_minutes: 10,
  },
  failed_jobs: [],
  alerts: [],
  alert_destinations: 1,
};

const BUSY: JobsOverview = {
  ...QUIET,
  queues: QUIET.queues.map((queue) =>
    queue.stage === "process_video"
      ? {
          ...queue,
          waiting: 3,
          waiting_to_retry: 1,
          running: 1,
          oldest_due_seconds: 5 * 3600 + 120,
        }
      : queue,
  ),
  outcomes: QUIET.outcomes.map((outcome) =>
    outcome.stage === "summarise_video"
      ? { ...outcome, succeeded: 12, failed: 2, retried: 3 }
      : outcome,
  ),
  scheduler: {
    last_beat_at: "2026-12-08T03:30:00Z",
    age_seconds: 1800,
    is_stale: true,
    stale_after_minutes: 10,
  },
  failed_jobs: [
    {
      id: "6f1c8a5e-1d0b-4b8e-9d55-0a2f3c4d5e6f",
      stage: "summarise_video",
      error_class:
        "SummaryModelUnavailableBecauseTheServerHasNoSuchModelLoaded",
      attempts: 5,
      finished_at: "2026-12-08T02:00:00Z",
      video: null,
    },
  ],
  alerts: [
    {
      condition: "disk_free",
      subject: "/",
      message: "Disk space is low at /: 3.0% free (3.0 GiB of 100.0 GiB).",
      raised_at: "2026-12-08T03:00:00Z",
      notified_at: "2026-12-08T03:00:00Z",
    },
    {
      condition: "queue_wait",
      subject: "process_video",
      message: "Download and transcription: 3 due jobs not started.",
      raised_at: "2026-12-08T03:50:00Z",
      notified_at: null,
    },
  ],
};

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <TimeZoneProvider timeZone="Asia/Singapore">
        <JobsPage />
      </TimeZoneProvider>
    </QueryClientProvider>,
  );
}

function section(name: string) {
  return screen.getByRole("region", { name });
}

function failedJobItems() {
  return within(
    screen.getByRole("list", { name: "Latest failed jobs" }),
  ).getAllByRole("listitem");
}

beforeEach(() => {
  // A fixed day in 2026, the year of the sample times, so that none gains a year.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-10T00:00:00Z"));
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

describe("the Admin jobs page", () => {
  it("says it is loading until the API answers", async () => {
    fetchMock.mockReturnValue(new Promise(() => undefined));
    renderPage();

    expect((await screen.findByRole("status")).textContent).toBe(
      "Loading jobs…",
    );
  });

  it("says plainly when the jobs cannot be loaded, and tries again", async () => {
    fetchMock.mockResolvedValueOnce(json(500, { code: "internal_error" }));
    renderPage();

    expect(
      await screen.findByText("The jobs could not be loaded"),
    ).toBeTruthy();
    fetchMock.mockResolvedValue(json(200, QUIET));
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Queue" })).toBeTruthy();
  });

  it("tells someone who is not an administrator that the page is not theirs", async () => {
    fetchMock.mockResolvedValue(json(403, { code: "not_permitted" }));
    renderPage();

    expect(
      await screen.findByRole("heading", {
        name: "Only administrators can open this page",
      }),
    ).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Queue" })).toBeNull();
  });

  it("says when all is quiet: no alerts, nothing waiting, nothing failed", async () => {
    fetchMock.mockResolvedValue(json(200, QUIET));
    renderPage();

    await screen.findByRole("heading", { name: "Queue" });
    expect(within(section("Open alerts")).getByText(/^None\./)).toBeTruthy();
    expect(within(section("Scheduler")).getByText("Ticking")).toBeTruthy();
    expect(
      within(section("Scheduler")).getByText(
        "Last tick 1 min ago, Tue 8 Dec, 11:59.",
      ),
    ).toBeTruthy();
    // UX-087: the column says what it holds, a wait.
    expect(
      within(section("Queue")).getByRole("columnheader", {
        name: "Longest wait",
      }),
    ).toBeTruthy();
    expect(within(section("Queue")).getAllByText("None ready")).toHaveLength(4);
    expect(
      within(section("Latest failed jobs")).getByText(
        /^No job has failed for good\./,
      ),
    ).toBeTruthy();
  });

  it("says when the scheduler has never finished a tick", async () => {
    fetchMock.mockResolvedValue(
      json(200, {
        ...QUIET,
        scheduler: {
          last_beat_at: null,
          age_seconds: null,
          is_stale: true,
          stale_after_minutes: 10,
        },
      }),
    );
    renderPage();

    await screen.findByRole("heading", { name: "Queue" });
    const scheduler = section("Scheduler");
    expect(within(scheduler).getByText("Not ticking")).toBeTruthy();
    expect(
      within(scheduler).getByText("It has not finished a tick yet."),
    ).toBeTruthy();
  });

  it("UX-083: names each failed job's video, linked to its page, or to YouTube for a channel the administrator does not follow", async () => {
    const failedJob = BUSY.failed_jobs[0]!;
    fetchMock.mockResolvedValue(
      json(200, {
        ...QUIET,
        failed_jobs: [
          {
            ...failedJob,
            id: "followed",
            video: {
              youtube_video_id: "followed001",
              title: "港口自动化 Ports and cranes",
              youtube_url: "https://www.youtube.com/watch?v=followed001",
              can_open: true,
            },
          },
          {
            ...failedJob,
            id: "unfollowed",
            video: {
              youtube_video_id: "unfollowed1",
              title: null,
              youtube_url: "https://www.youtube.com/watch?v=unfollowed1",
              can_open: false,
            },
          },
          { ...failedJob, id: "discovery", stage: "discovery", video: null },
        ],
      }),
    );
    renderPage();

    await screen.findByRole("heading", { name: "Queue" });
    const [followed, unfollowed, discovery] = failedJobItems();

    const page = within(followed!).getByRole("link", {
      name: "港口自动化 Ports and cranes",
    });
    expect(page.getAttribute("href")).toBe("/videos/followed001");
    expect(page.getAttribute("lang")).toBe("");

    const youtube = within(unfollowed!).getByRole("link", {
      name: "Untitled video (opens YouTube in a new tab)",
    });
    expect(youtube.getAttribute("href")).toBe(
      "https://www.youtube.com/watch?v=unfollowed1",
    );
    expect(youtube.getAttribute("target")).toBe("_blank");
    expect(unfollowed!.textContent).toContain(
      "you do not follow its channel, so its page in NT2W does not open for you.",
    );

    expect(within(discovery!).queryByRole("link")).toBeNull();
  });

  it("UX-086: tells an administrator with no destination turned on that alerts reach them only here, and where to add one", async () => {
    fetchMock.mockResolvedValue(json(200, { ...QUIET, alert_destinations: 0 }));
    renderPage();

    await screen.findByRole("heading", { name: "Queue" });
    const alerts = section("Open alerts");
    expect(alerts.textContent).toContain(
      "You have no notification destination turned on, so alerts reach you only on this page.",
    );
    expect(
      within(alerts)
        .getByRole("link", { name: "Add one in Notifications" })
        .getAttribute("href"),
    ).toBe("/notifications");
  });

  it("UX-086: says nothing of destinations to an administrator who has one", async () => {
    fetchMock.mockResolvedValue(json(200, QUIET));
    renderPage();

    await screen.findByRole("heading", { name: "Queue" });
    expect(section("Open alerts").textContent).not.toContain(
      "no notification destination",
    );
  });

  it("UX-082: does not call an empty alert list all clear while the scheduler, which runs the checks, is not ticking", async () => {
    fetchMock.mockResolvedValue(
      json(200, { ...QUIET, scheduler: { ...BUSY.scheduler } }),
    );
    renderPage();

    await screen.findByRole("heading", { name: "Queue" });
    const alerts = section("Open alerts");
    expect(within(alerts).queryByText(/^None\./)).toBeNull();
    expect(alerts.textContent).toContain(
      "NT2W’s checks run inside the scheduler, which is not ticking: until it ticks again, this list cannot be trusted, and new alerts may be neither raised nor sent.",
    );
    expect(screen.queryByText(/an alert is raised after/)).toBeNull();
  });

  it("shows open alerts first, a stale scheduler, the queue, the day's outcomes and failures by error class", async () => {
    fetchMock.mockResolvedValue(json(200, BUSY));
    renderPage();

    const alerts = await screen.findByRole("region", {
      name: /^Open alerts/,
    });
    expect(within(alerts).getByRole("heading").textContent).toBe(
      "Open alerts (2)",
    );
    const [diskAlert, queueAlert] = within(alerts).getAllByRole("listitem");
    expect(diskAlert?.textContent).toContain(
      "Disk space is low at /: 3.0% free",
    );
    expect(diskAlert?.textContent).toContain(
      "Last tried on administrators’ destinations Tue 8 Dec, 11:00.",
    );
    expect(queueAlert?.textContent).toContain(
      "Not tried on administrators’ destinations yet.",
    );

    expect(alerts.textContent).toContain("this list cannot be trusted");

    const scheduler = section("Scheduler");
    expect(within(scheduler).getByText("Not ticking")).toBeTruthy();
    expect(
      within(scheduler).getByText(
        /the checks that raise alerts may have stopped with them/,
      ),
    ).toBeTruthy();

    const transcription = within(section("Queue")).getByRole("row", {
      name: /^Download and transcription/,
    });
    expect(
      within(transcription)
        .getAllByRole("cell")
        .map((cell) => cell.textContent),
    ).toEqual(["31 to retry", "1", "5 hr 2 min"]);

    const summary = within(section("Last 24 hours")).getByRole("row", {
      name: /^Summary/,
    });
    expect(
      within(summary)
        .getAllByRole("cell")
        .map((cell) => cell.textContent),
    ).toEqual(["12", "2", "3"]);

    const [failed] = failedJobItems();
    expect(failed?.textContent).toContain(
      "Summary: SummaryModelUnavailableBecauseTheServerHasNoSuchModelLoaded",
    );
    expect(failed?.textContent).toContain("after 5 attempts");
    // UX-084: which log, and the command that shows it.
    expect(scheduler.textContent).toContain(
      "Its log says why: docker compose logs scheduler.",
    );
    const failedJobs = section("Latest failed jobs");
    expect(failedJobs.textContent).toContain(
      "Its full message is in the log of the worker that ran it, next to its job ID:",
    );
    const [logs] = within(failedJobs).getAllByRole("list");
    expect(
      within(logs!)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual([
      "download and transcription: docker compose logs transcription-worker, or make transcription-log when that worker runs outside Docker;",
      "the other stages: docker compose logs worker.",
    ]);
    expect(failed?.textContent).toContain(
      "Job 6f1c8a5e-1d0b-4b8e-9d55-0a2f3c4d5e6f",
    );
  });
});
