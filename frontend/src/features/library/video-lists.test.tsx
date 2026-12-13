import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FeedPage } from "@/features/library/feed-page";
import type { Video } from "@/features/library/library-api";
import { followHistory } from "@/shared/testing/search-params-stub";
import { SummariesSwitch } from "@/features/library/show-summaries";
import { VideosPage } from "@/features/library/videos-page";
import { TimeZoneProvider } from "@/shared/lib/time-zone";

vi.mock("next/navigation", () => import("@/shared/testing/search-params-stub"));

// WI-018 C6: the Feed and Videos pages in each of their states, from the
// person's side, with the API replaced by a stub.

const fetchMock = vi.fn<typeof fetch>();
const HOUR_MS = 60 * 60 * 1000;

function video(id: string, changes: Partial<Video> = {}): Video {
  const youtubeChannelId = "UCexamplechannel00000000";
  return {
    youtube_video_id: id,
    title: `Video ${id}`,
    youtube_url: `https://www.youtube.com/watch?v=${id}`,
    channel: {
      youtube_channel_id: youtubeChannelId,
      name: "AI Technology Weekly",
      youtube_url: `https://www.youtube.com/channel/${youtubeChannelId}`,
    },
    published_at: new Date(Date.now() - 3 * HOUR_MS).toISOString(),
    publication_date: "2026-12-08",
    publication_precision: "exact",
    duration_seconds: 600,
    language: "en",
    processing_state: "ready",
    summary: { text: `The summary of ${id}.`, language: "en" },
    ...changes,
  };
}

/** One of the person's subscriptions, as GET /subscriptions lists it. */
function subscription(enabled: boolean, name = "Followed Channel") {
  const youtubeChannelId = `UC${name.replaceAll(" ", "").padEnd(22, "0")}`;
  return {
    id: youtubeChannelId,
    enabled,
    created_at: "",
    initial_sync_completed_at: null,
    channel: { youtube_channel_id: youtubeChannelId, name, youtube_url: "" },
  };
}

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

type Answer = (url: URL) => Response;

/** Answer each request from `answer`, given its address. */
function serve(answer: Answer) {
  fetchMock.mockImplementation((input) =>
    Promise.resolve(answer(new URL(input as string, "http://nt2w.test"))),
  );
}

/** A list in pages of `pageSize`, the cursor being the next item's position. */
function pagesOf(videos: Video[], url: URL, pageSize = 20) {
  const start = Number(url.searchParams.get("cursor") ?? "0");
  const end = start + pageSize;
  return json(200, {
    items: videos.slice(start, end),
    next_cursor: end < videos.length ? String(end) : null,
  });
}

function renderPage(page: ReactNode) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <TimeZoneProvider timeZone="Asia/Singapore">{page}</TimeZoneProvider>
    </QueryClientProvider>,
  );
}

function requestedPaths() {
  return fetchMock.mock.calls.map(([input]) => input as string);
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  followHistory();
  window.history.replaceState(null, "", "/");
});

afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
  localStorage.clear();
});

describe("Feed", () => {
  it("says it is loading, never that there is nothing", () => {
    fetchMock.mockReturnValue(new Promise(() => undefined));
    renderPage(<FeedPage />);

    expect(screen.getByRole("status").textContent).toContain("Loading videos…");
    expect(screen.queryByText("Nothing new this week")).toBeNull();
  });

  it("shows channel, title, age and the start of the summary of each video, newest first (T1)", async () => {
    serve((url) =>
      pagesOf(
        [
          video("newestVideo"),
          video("chineseVid1", {
            title: "人工智能周报",
            duration_seconds: null,
            summary: {
              text: "## 概述\n新加坡在人工智能上投入很多。\n\n## 要点\n- 投资在增加。",
              language: "zh",
            },
          }),
        ],
        url,
      ),
    );
    renderPage(<FeedPage />);

    const items = await screen.findAllByRole("article");
    expect(items).toHaveLength(2);
    const [first, second] = items as [HTMLElement, HTMLElement];
    expect(first.textContent).toContain("AI Technology Weekly");
    expect(first.textContent).toContain("3 hours ago");
    expect(first.textContent).toContain("10 min");
    expect(
      within(first)
        .getByRole("link", { name: "Video newestVideo" })
        .getAttribute("href"),
    ).toBe("/videos/newestVideo");
    expect(
      within(first)
        .getByText("The summary of newestVideo.")
        .getAttribute("lang"),
    ).toBe("en");
    // Only the overview, without its heading or the parts after it.
    const preview = within(second).getByText("新加坡在人工智能上投入很多。");
    expect(preview.getAttribute("lang")).toBe("zh");
    expect(second.textContent).not.toContain("概述");
    expect(second.textContent).not.toContain("投资在增加");
    // A length not yet known is left out, with its separator.
    expect(second.textContent).not.toContain("min");
    expect(second.textContent?.split("·")).toHaveLength(2);
    const watch = within(first).getByRole("link", { name: /Watch on YouTube/ });
    expect(watch.getAttribute("href")).toBe(
      "https://www.youtube.com/watch?v=newestVideo",
    );
    expect(watch.getAttribute("target")).toBe("_blank");
  });

  it("UX-110: shows each overview in its own language, with no label of its own", async () => {
    serve((url) =>
      pagesOf(
        [
          video("chineseVid1", {
            summary: {
              text: "## 概述\n新加坡在人工智能上投入很多。",
              language: "zh",
            },
          }),
        ],
        url,
      ),
    );
    renderPage(<FeedPage />);

    // The page's heading says once that a machine wrote the summaries.
    const [item] = await screen.findAllByRole("article");
    const overview = within(item!).getByText("新加坡在人工智能上投入很多。");
    expect(overview.getAttribute("lang")).toBe("zh");
    expect(overview.tagName).toBe("P");
  });

  it("shows how far a video without a summary has come (T4)", async () => {
    serve((url) =>
      pagesOf(
        [
          video("queuedVideo", { processing_state: "queued", summary: null }),
          video("transcribes", {
            processing_state: "transcribing",
            summary: null,
          }),
          video("summarising", {
            processing_state: "summarising",
            summary: null,
          }),
          video("summaryLost", {
            processing_state: "summary_failed",
            summary: null,
          }),
          video("failedVideo", { processing_state: "failed", summary: null }),
          video("musicOnly00", {
            processing_state: "no_speech",
            summary: null,
          }),
        ],
        url,
      ),
    );
    renderPage(<FeedPage />);

    const [queued, transcribing, summarising, summaryFailed, failed, noSpeech] =
      (await screen.findAllByRole("article")) as [
        HTMLElement,
        HTMLElement,
        HTMLElement,
        HTMLElement,
        HTMLElement,
        HTMLElement,
      ];
    expect(queued.textContent).toContain("Waiting to be transcribed");
    expect(transcribing.textContent).toContain("Transcribing");
    expect(summarising.textContent).toContain("Writing the summary");
    expect(summaryFailed.textContent).toContain("Summary could not be written");
    expect(failed.textContent).toContain("Could not be processed");
    expect(noSpeech.textContent).toContain("No speech found");
  });

  it("reads older videos a page at a time, then says the person is caught up", async () => {
    const videos = Array.from({ length: 25 }, (_, index) =>
      video(`video${String(index).padStart(6, "0")}`),
    );
    serve((url) => pagesOf(videos, url));
    renderPage(<FeedPage />);

    expect(await screen.findAllByRole("article")).toHaveLength(20);
    expect(screen.queryByText("You are caught up")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show older videos" }));

    expect(await screen.findByText("You are caught up")).toBeTruthy();
    expect(screen.getAllByRole("article")).toHaveLength(25);
    expect(
      screen.queryByRole("button", { name: "Show older videos" }),
    ).toBeNull();
  });

  it("when nothing is new, says what will appear and offers all videos", async () => {
    serve((url) =>
      url.pathname === "/api/subscriptions"
        ? json(200, { items: [subscription(true)], next_cursor: null })
        : pagesOf([], url),
    );
    renderPage(<FeedPage />);

    expect(
      await screen.findByRole("heading", { name: "Nothing new this week" }),
    ).toBeTruthy();
    expect(
      screen.getByRole("link", { name: "See all videos" }).getAttribute("href"),
    ).toBe("/videos");
  });

  it("when the person follows no channel, or has paused every one, offers to follow one", async () => {
    serve((url) =>
      url.pathname === "/api/subscriptions"
        ? json(200, { items: [subscription(false)], next_cursor: null })
        : pagesOf([], url),
    );
    renderPage(<FeedPage />);

    expect(
      await screen.findByRole("heading", {
        name: "Follow a channel to fill this page",
      }),
    ).toBeTruthy();
    expect(screen.queryByText("Nothing new this week")).toBeNull();
    expect(
      screen
        .getByRole("link", { name: "Follow a channel" })
        .getAttribute("href"),
    ).toBe("/channels");
  });

  it("says plainly when the feed could not be loaded, and tries again on request", async () => {
    let failing = true;
    serve((url) =>
      failing
        ? json(500, { code: "internal_error" })
        : pagesOf([video("backAgain00")], url),
    );
    renderPage(<FeedPage />);

    expect((await screen.findByRole("alert")).textContent).toContain(
      "Videos could not be loaded",
    );
    failing = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect(
      await screen.findByRole("link", { name: "Video backAgain00" }),
    ).toBeTruthy();
  });

  it("shows untrusted text from YouTube and the model as text, never as markup", async () => {
    const markup = '<img src=x onerror="alert(1)"> & <b>bold</b>';
    serve((url) =>
      pagesOf(
        [
          video("markupVideo", {
            title: markup,
            summary: { text: markup, language: "en" },
          }),
        ],
        url,
      ),
    );
    renderPage(<FeedPage />);

    expect(await screen.findByRole("link", { name: markup })).toBeTruthy();
    expect(document.querySelector("img, b")).toBeNull();
  });
});

describe("Videos", () => {
  const followed = {
    items: [
      {
        id: "1",
        enabled: true,
        created_at: "",
        initial_sync_completed_at: null,
        channel: {
          youtube_channel_id: "UCfollowed00000000000000",
          name: "Followed Channel",
          youtube_url: "",
        },
      },
      {
        id: "2",
        enabled: false,
        created_at: "",
        initial_sync_completed_at: null,
        channel: {
          youtube_channel_id: "UCpaused0000000000000000",
          name: "Paused Channel",
          youtube_url: "",
        },
      },
    ],
    next_cursor: null,
  };

  function serveVideos(byChannel: Record<string, Video[]>) {
    serve((url) => {
      if (url.pathname === "/api/subscriptions") return json(200, followed);
      return pagesOf(
        byChannel[url.searchParams.get("channel") ?? "all"] ?? [],
        url,
      );
    });
  }

  it("lists videos with their summaries, and offers the channels the person follows and has not paused", async () => {
    serveVideos({ all: [video("anyVideo000")] });
    renderPage(<VideosPage />);

    expect(
      await screen.findByRole("link", { name: "Video anyVideo000" }),
    ).toBeTruthy();
    expect(screen.getByText("The summary of anyVideo000.")).toBeTruthy();
    const filter = screen.getByLabelText("Channel");
    expect(
      await within(filter).findByRole("option", { name: "Followed Channel" }),
    ).toBeTruthy();
    expect(
      within(filter).queryByRole("option", { name: "Paused Channel" }),
    ).toBeNull();
  });

  it("keeps the chosen channel in the address and lists only its videos", async () => {
    serveVideos({
      all: [video("anyVideo000")],
      UCfollowed00000000000000: [video("followedOne")],
    });
    renderPage(<VideosPage />);
    const filter = screen.getByLabelText("Channel");
    await within(filter).findByRole("option", { name: "Followed Channel" });

    fireEvent.change(filter, { target: { value: "UCfollowed00000000000000" } });

    expect(
      await screen.findByRole("link", { name: "Video followedOne" }),
    ).toBeTruthy();
    expect(window.location.search).toBe("?channel=UCfollowed00000000000000");
    expect(requestedPaths()).toContain(
      "/api/videos?limit=20&channel=UCfollowed00000000000000",
    );
    expect(
      screen.queryByRole("link", { name: "Video anyVideo000" }),
    ).toBeNull();
  });

  it("with a channel that has nothing, says so and offers every channel again", async () => {
    window.history.replaceState(
      null,
      "",
      "/videos?channel=UCpaused0000000000000000",
    );
    serveVideos({ all: [video("anyVideo000")] });
    renderPage(<VideosPage />);

    expect(
      await screen.findByRole("heading", {
        name: "No videos from this channel",
      }),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show all channels" }));

    expect(
      await screen.findByRole("link", { name: "Video anyVideo000" }),
    ).toBeTruthy();
    expect(window.location.search).toBe("");
  });

  it("with no channel followed, offers to follow one", async () => {
    serve((url) => pagesOf([], url));
    renderPage(<VideosPage />);

    expect(
      await screen.findByRole("heading", {
        name: "Follow a channel to fill this page",
      }),
    ).toBeTruthy();
    expect(
      screen
        .getByRole("link", { name: "Follow a channel" })
        .getAttribute("href"),
    ).toBe("/channels");
  });

  it("with channels but no videos yet, says they appear once the channels are checked", async () => {
    serveVideos({});
    renderPage(<VideosPage />);

    expect(
      await screen.findByRole("heading", { name: "No videos yet" }),
    ).toBeTruthy();
  });

  describe("by publication date (WI-038 C4)", () => {
    const NOVEMBER = "from=2026-11-20&to=2026-11-26";
    /** Videos of 20 to 26 November for those dates, and others otherwise. */
    function serveDates() {
      serve((url) => {
        if (url.pathname === "/api/subscriptions") return json(200, followed);
        const dated =
          url.searchParams.get("from") === "2026-11-20" &&
          url.searchParams.get("to") === "2026-11-26";
        return pagesOf([video(dated ? "november000" : "anyVideo000")], url);
      });
    }

    it("puts the chosen dates in the address, says which, and lists only their videos, keeping the channel", async () => {
      window.history.replaceState(
        null,
        "",
        "/videos?channel=UCfollowed00000000000000",
      );
      serveDates();
      renderPage(<VideosPage />);
      await screen.findByRole("link", { name: "Video anyVideo000" });

      fireEvent.click(screen.getByText("Dates"));
      fireEvent.change(screen.getByLabelText("Published from"), {
        target: { value: "2026-11-20" },
      });
      fireEvent.change(screen.getByLabelText("Published until"), {
        target: { value: "2026-11-26" },
      });

      expect(
        await screen.findByRole("link", { name: "Video november000" }),
      ).toBeTruthy();
      expect(window.location.search).toBe(
        `?channel=UCfollowed00000000000000&${NOVEMBER}`,
      );
      expect(requestedPaths()).toContain(
        `/api/videos?limit=20&channel=UCfollowed00000000000000&${NOVEMBER}`,
      );
      expect(
        screen.getByText("Published 20 Nov 2026 to 26 Nov 2026"),
      ).toBeTruthy();
      expect(screen.getByText("Change dates")).toBeTruthy();
    });

    it("shows every date again on request", async () => {
      window.history.replaceState(null, "", `/videos?${NOVEMBER}`);
      serveDates();
      renderPage(<VideosPage />);
      await screen.findByRole("link", { name: "Video november000" });

      fireEvent.click(screen.getByRole("button", { name: "Show all dates" }));

      expect(
        await screen.findByRole("link", { name: "Video anyVideo000" }),
      ).toBeTruthy();
      expect(window.location.search).toBe("");
      expect(screen.queryByText(/^Published (on|\d)/)).toBeNull();
    });

    it("says one date alone in words", async () => {
      window.history.replaceState(null, "", "/videos?from=2026-11-20");
      serveDates();
      renderPage(<VideosPage />);

      expect(
        await screen.findByText("Published on or after 20 Nov 2026"),
      ).toBeTruthy();
    });

    it("also ignores a day the calendar does not have, and a year outside the API's bounds", async () => {
      window.history.replaceState(
        null,
        "",
        "/videos?from=1900-01-01&to=2026-02-30",
      );
      serveDates();
      renderPage(<VideosPage />);

      await screen.findByRole("link", { name: "Video anyVideo000" });
      expect(requestedPaths()).toContain("/api/videos?limit=20");
    });

    it("applies a date typed on a keyboard only once its year is whole", async () => {
      serveDates();
      renderPage(<VideosPage />);
      await screen.findByRole("link", { name: "Video anyVideo000" });
      fireEvent.click(screen.getByText("Dates"));
      const from = screen.getByLabelText<HTMLInputElement>("Published from");

      for (const halfTyped of ["0002-11-20", "0020-11-20", "0202-11-20"]) {
        fireEvent.change(from, { target: { value: halfTyped } });
      }
      expect(window.location.search).toBe("");
      expect(from.value).toBe("0202-11-20");

      fireEvent.change(from, { target: { value: "2026-11-20" } });
      expect(window.location.search).toBe("?from=2026-11-20");
    });

    it("goes back to the dates chosen before", async () => {
      serveDates();
      renderPage(<VideosPage />);
      await screen.findByRole("link", { name: "Video anyVideo000" });
      fireEvent.click(screen.getByText("Dates"));
      fireEvent.change(screen.getByLabelText("Published from"), {
        target: { value: "2026-11-20" },
      });
      fireEvent.change(screen.getByLabelText("Published until"), {
        target: { value: "2026-11-26" },
      });
      await screen.findByRole("link", { name: "Video november000" });

      window.history.back();
      await waitFor(() =>
        expect(window.location.search).toBe("?from=2026-11-20"),
      );
      expect(
        screen.getByLabelText<HTMLInputElement>("Published until").value,
      ).toBe("");
      window.history.back();

      await waitFor(() => expect(window.location.search).toBe(""));
      expect(screen.queryByText(/^Published (on|\d)/)).toBeNull();
    });

    it("with no video on those dates, says so and offers every date", async () => {
      window.history.replaceState(null, "", `/videos?${NOVEMBER}`);
      serve((url) =>
        url.pathname === "/api/subscriptions"
          ? json(200, followed)
          : pagesOf([], url),
      );
      renderPage(<VideosPage />);

      expect(
        await screen.findByRole("heading", {
          name: "No videos published on these dates",
        }),
      ).toBeTruthy();
      expect(
        screen.getAllByRole("button", { name: "Show all dates" }),
      ).toHaveLength(2);
    });

    it("answers dates in the wrong order in place, without asking for videos", async () => {
      window.history.replaceState(
        null,
        "",
        "/videos?from=2026-11-26&to=2026-11-20",
      );
      serveDates();
      renderPage(<VideosPage />);

      expect((await screen.findByRole("alert")).textContent).toContain(
        "The start date is after the end date.",
      );
      expect(
        requestedPaths().filter((path) => path.startsWith("/api/videos")),
      ).toEqual([]);
    });

    it("ignores a date in the address that is not one, or that the API would refuse", async () => {
      window.history.replaceState(
        null,
        "",
        "/videos?from=20-Nov&to=2026-13-45",
      );
      serveDates();
      renderPage(<VideosPage />);

      await screen.findByRole("link", { name: "Video anyVideo000" });
      expect(requestedPaths()).toContain("/api/videos?limit=20");
      expect(screen.queryByText(/^Published (on|\d)/)).toBeNull();
    });
  });

  it("reads every page of the person's subscriptions for the filter", async () => {
    serve((url) => {
      if (url.pathname !== "/api/subscriptions") return pagesOf([], url);
      const later = url.searchParams.get("cursor") === "next";
      return json(200, {
        items: [subscription(true, later ? "Later Channel" : "First Channel")],
        next_cursor: later ? null : "next",
      });
    });
    renderPage(<VideosPage />);

    expect(
      await screen.findByRole("option", { name: "Later Channel" }),
    ).toBeTruthy();
    expect(screen.getByRole("option", { name: "First Channel" })).toBeTruthy();
  });
});

describe("showing or hiding summaries (UX-110)", () => {
  it("hides the summaries of the Feed when switched off, and All videos remembers it", async () => {
    serve((url) => {
      if (url.pathname === "/api/subscriptions") return json(200, []);
      return pagesOf(
        [
          video("readyVideo0"),
          video("transcribes", {
            processing_state: "transcribing",
            summary: null,
          }),
        ],
        url,
      );
    });
    renderPage(
      <>
        <SummariesSwitch />
        <FeedPage />
      </>,
    );

    const summaries = screen.getByRole("switch", { name: "Summaries" });
    expect(summaries.getAttribute("aria-checked")).toBe("true");
    expect(await screen.findByText("The summary of readyVideo0.")).toBeTruthy();

    fireEvent.click(summaries);

    expect(summaries.getAttribute("aria-checked")).toBe("false");
    expect(screen.queryByText("The summary of readyVideo0.")).toBeNull();
    // A video still on its way says so either way.
    expect(screen.getByText("Transcribing")).toBeTruthy();

    cleanup();
    renderPage(
      <>
        <SummariesSwitch />
        <VideosPage />
      </>,
    );
    expect(
      await screen.findByRole("link", { name: "Video readyVideo0" }),
    ).toBeTruthy();
    expect(
      screen
        .getByRole("switch", { name: "Summaries" })
        .getAttribute("aria-checked"),
    ).toBe("false");
    expect(screen.queryByText("The summary of readyVideo0.")).toBeNull();
  });

  it("shows them again when switched back on", async () => {
    localStorage.setItem("nt2w-show-summaries", "off");
    serve((url) => pagesOf([video("readyVideo0")], url));
    renderPage(
      <>
        <SummariesSwitch />
        <FeedPage />
      </>,
    );
    expect(
      await screen.findByRole("link", { name: "Video readyVideo0" }),
    ).toBeTruthy();
    expect(screen.queryByText("The summary of readyVideo0.")).toBeNull();

    fireEvent.click(screen.getByRole("switch", { name: "Summaries" }));

    expect(screen.getByText("The summary of readyVideo0.")).toBeTruthy();
  });
});
