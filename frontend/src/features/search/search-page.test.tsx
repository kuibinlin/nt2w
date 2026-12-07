import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { SearchVideo } from "@/features/search/search-api";
import { SearchPage } from "@/features/search/search-page";
import { followHistory } from "@/shared/testing/search-params-stub";
import { TimeZoneProvider } from "@/shared/lib/time-zone";

vi.mock("next/navigation", () => import("@/shared/testing/search-params-stub"));

// WI-020 C4, C9: the Search page in each of its states, from the person's
// side, with the API replaced by a stub.

const fetchMock = vi.fn<typeof fetch>();

function run(text: string, highlighted = false) {
  return { text, highlighted };
}

function video(id: string, changes: Partial<SearchVideo> = {}): SearchVideo {
  return {
    youtube_video_id: id,
    youtube_url: `https://www.youtube.com/watch?v=${id}`,
    title: [run("Talking about "), run("Sing", true), run("apore")],
    title_matches: true,
    channel: {
      youtube_channel_id: "UCexamplechannel00000000",
      name: "AI Technology",
    },
    published_at: new Date(Date.now() - 3 * 60 * 60 * 1000).toISOString(),
    publication_date: "2026-12-08",
    publication_precision: "exact",
    language: "en",
    transcript_ready: true,
    occurrence_count: 1,
    places: [
      {
        segment_index: 15,
        start_ms: 154_400,
        end_ms: 159_800,
        playback_url: `https://www.youtube.com/watch?v=${id}&t=151s`,
        text: [run("We met in "), run("Sing", true), run("apore.")],
      },
    ],
    more_places: false,
    summary_excerpt: null,
    summary_language: null,
    ...changes,
  };
}

function json(status: number, body: unknown, type = "application/json") {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": type },
  });
}

const followedChannel = {
  id: "s1",
  enabled: true,
  created_at: "",
  initial_sync_completed_at: null,
  channel: {
    youtube_channel_id: "UCexamplechannel00000000",
    name: "AI Technology",
    youtube_url: "",
  },
};

/** Answer searches from `answer`, and the channel list with the channels given (one by default). */
function serve(answer: (url: URL) => Response, followed = [followedChannel]) {
  fetchMock.mockImplementation((input) => {
    const url = new URL(input as string, "http://n2watch.test");
    if (url.pathname === "/api/subscriptions") {
      return Promise.resolve(
        json(200, {
          items: followed,
          next_cursor: null,
        }),
      );
    }
    return Promise.resolve(answer(url));
  });
}

function results(videos: SearchVideo[], nextCursor: string | null = null) {
  return json(200, { query: "sing", videos, next_cursor: nextCursor });
}

function searchesMade() {
  return fetchMock.mock.calls
    .map(([input]) => new URL(input as string, "http://n2watch.test"))
    .filter((url) => url.pathname === "/api/search");
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <TimeZoneProvider timeZone="Asia/Singapore">
        <SearchPage />
      </TimeZoneProvider>
    </QueryClientProvider>,
  );
}

function searchFor(text: string) {
  fireEvent.change(screen.getByRole("searchbox", { name: "Word or phrase" }), {
    target: { value: text },
  });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
}

/** A screen with a mouse (desktop) or a touch screen (phone), as the page asks with matchMedia. */
function useScreenWithMouse(hasMouse: boolean) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query === "(pointer: fine)" && hasMouse,
  }));
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  useScreenWithMouse(true);
  followHistory();
  window.history.replaceState(null, "", "/search");
});

afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

describe("Search page", () => {
  it("searches nothing until something is typed, and says so when nothing was", () => {
    serve(() => results([]));
    renderPage();

    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    expect(
      screen.getByText("Type a word or phrase to search for."),
    ).toBeTruthy();
    expect(window.location.search).toBe("");
    expect(searchesMade()).toHaveLength(0);
  });

  it("puts the search in the address and says it is searching, never that nothing was found", () => {
    fetchMock.mockReturnValue(new Promise(() => undefined));
    renderPage();

    searchFor("  AI Singapore ");

    expect(window.location.pathname + window.location.search).toBe(
      "/search?q=AI+Singapore",
    );
    expect(screen.getByRole("status").textContent).toContain("Searching…");
    expect(screen.queryByText(/Nothing found/)).toBeNull();
  });

  it("shows each place with its time, which opens YouTube there in a new tab (T2)", async () => {
    serve(() => results([video("videoNumber")]));
    window.history.replaceState(null, "", "/search?q=sing");
    renderPage();

    const result = await screen.findByRole("article");
    const play = within(result).getByRole("link", { name: /Play from 02:34/ });
    expect(play.getAttribute("href")).toBe(
      "https://www.youtube.com/watch?v=videoNumber&t=151s",
    );
    expect(play.getAttribute("target")).toBe("_blank");
    expect(play.getAttribute("rel")).toContain("noopener");
    expect(result.textContent).toContain("Said once · In the title");
    const title = within(result).getByRole("heading", { level: 3 });
    expect(title.textContent).toBe("Talking about Singapore");
    expect(within(title).getByRole("link").getAttribute("href")).toBe(
      "/videos/videoNumber",
    );
    expect(screen.getByRole("status").textContent).toBe("1 video matches.");
  });

  it("marks only the matching text, and shows text that looks like markup as text (C4)", async () => {
    serve(() =>
      results([
        video("hostileText", {
          title: [run("<img src=x onerror=alert(1)>"), run("sing", true)],
          places: [
            {
              segment_index: 0,
              start_ms: 0,
              end_ms: 1000,
              playback_url: "https://www.youtube.com/watch?v=hostileText&t=0s",
              text: [run("<script>alert(1)</script> "), run("sing", true)],
            },
          ],
        }),
      ]),
    );
    window.history.replaceState(null, "", "/search?q=sing");
    renderPage();

    const result = await screen.findByRole("article");
    expect(result.querySelector("script, img")).toBeNull();
    expect(result.textContent).toContain("<script>alert(1)</script> sing");
    expect(result.textContent).toContain("<img src=x onerror=alert(1)>sing");
    const marks = Array.from(
      result.querySelectorAll("mark"),
      (mark) => mark.textContent,
    );
    expect(marks).toEqual(["sing", "sing"]);
  });

  it("gives Chinese text its language, so it gets Chinese glyphs", async () => {
    serve(() =>
      results([
        video("chineseVid1", {
          language: "zh",
          places: [
            {
              segment_index: 0,
              start_ms: 2000,
              end_ms: 5000,
              playback_url: "https://www.youtube.com/watch?v=chineseVid1&t=0s",
              text: [run("新加坡", true), run("在人工智能上投入很多。")],
            },
          ],
          summary_excerpt: [run("概述："), run("新加坡", true)],
          summary_language: "zh",
        }),
      ]),
    );
    window.history.replaceState(null, "", "/search?q=新加坡");
    renderPage();

    const result = await screen.findByRole("article");
    const transcript = within(result).getByText(
      (_, element) =>
        element?.tagName === "P" &&
        element.textContent === "新加坡在人工智能上投入很多。",
    );
    expect(transcript.getAttribute("lang")).toBe("zh");
    // Said once, by the summary's heading, not again in the line above.
    expect(result.textContent?.match(/In the summary/g)).toHaveLength(1);
    expect(result.textContent).toContain("(written by a machine)");
  });

  it("shows three places first and the rest on request, then points to the transcript for more", async () => {
    const places = Array.from({ length: 20 }, (_, index) => ({
      segment_index: index,
      start_ms: index * 10_000,
      end_ms: index * 10_000 + 9000,
      playback_url: `https://www.youtube.com/watch?v=manyPlaces1&t=${index * 10}s`,
      text: [run("sing", true)],
    }));
    serve(() =>
      results([
        video("manyPlaces1", {
          occurrence_count: 143,
          places,
          more_places: true,
        }),
      ]),
    );
    window.history.replaceState(null, "", "/search?q=sing");
    renderPage();

    const result = await screen.findByRole("article");
    expect(result.textContent).toContain("Said 143 times");
    expect(
      within(result).getAllByRole("link", { name: /Play from/ }),
    ).toHaveLength(3);

    fireEvent.click(
      within(result).getByRole("button", {
        name: "Show the first 20 places in this video",
      }),
    );

    expect(
      within(result).getAllByRole("link", { name: /Play from/ }),
    ).toHaveLength(20);
    expect(
      within(result)
        .getByRole("link", { name: "Read the timestamped transcript" })
        .getAttribute("href"),
    ).toBe("/videos/manyPlaces1?tab=timestamps");
  });

  it("reads older videos a page at a time, then says that is all", async () => {
    serve((url) =>
      url.searchParams.get("cursor") === "next"
        ? results([video("olderVideo1")])
        : results([video("newerVideo1")], "next"),
    );
    window.history.replaceState(null, "", "/search?q=sing");
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: "Show older videos" }),
    );

    expect(
      await screen.findByText("That is every video that matches."),
    ).toBeTruthy();
    expect(screen.getAllByRole("article")).toHaveLength(2);
    expect(searchesMade().map((url) => url.searchParams.get("cursor"))).toEqual(
      [null, "next"],
    );
  });

  it("says plainly when nothing matches, and offers to remove the filters", async () => {
    serve(() => results([]));
    window.history.replaceState(
      null,
      "",
      "/search?q=sing&channel=UCexamplechannel00000000&from=2026-12-01",
    );
    renderPage();

    expect(
      await screen.findByRole("heading", { name: "Nothing found for “sing”" }),
    ).toBeTruthy();
    expect(searchesMade()[0]?.searchParams.get("channel")).toBe(
      "UCexamplechannel00000000",
    );
    expect(searchesMade()[0]?.searchParams.get("from")).toBe("2026-12-01");

    fireEvent.click(screen.getByRole("button", { name: "Remove the filters" }));

    expect(window.location.search).toBe("?q=sing");
  });

  it("says a search was too slow, offers to change it rather than run it again, and keeps what was typed", async () => {
    serve(() =>
      json(
        503,
        {
          title: "Service Unavailable",
          status: 503,
          code: "search_timed_out",
          detail: "Try a longer phrase.",
        },
        "application/problem+json",
      ),
    );
    window.history.replaceState(null, "", "/search?q=a");
    renderPage();

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("This search took too long");
    expect(alert.textContent).toContain("Try a longer phrase.");
    expect(
      within(alert).queryByRole("button", { name: "Try again" }),
    ).toBeNull();
    const field = screen.getByRole<HTMLInputElement>("searchbox", {
      name: "Word or phrase",
    });
    expect(field.value).toBe("a");

    fireEvent.click(
      within(alert).getByRole("button", { name: "Change the search" }),
    );
    expect(document.activeElement).toBe(field);
  });

  it("offers to try again when the search failed for a reason of N2Watch's own", async () => {
    serve(() => json(500, { status: 500, code: "internal_error" }));
    window.history.replaceState(null, "", "/search?q=sing");
    renderPage();

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("The search did not run");
    expect(
      within(alert).getByRole("button", { name: "Try again" }),
    ).toBeTruthy();
  });

  it("fills the fields from the address and says how many filters are on, without opening them", async () => {
    serve(() => results([]));
    window.history.replaceState(null, "", "/search?q=sing&to=2026-12-07");
    renderPage();

    expect(
      screen.getByRole<HTMLInputElement>("searchbox", {
        name: "Word or phrase",
      }).value,
    ).toBe("sing");
    expect(
      screen.getByLabelText<HTMLInputElement>("Published until").value,
    ).toBe("2026-12-07");
    expect(screen.getByText("Filters (1 on)")).toBeTruthy();
    expect(screen.getByText("Filters (1 on)").closest("details")?.open).toBe(
      false,
    );
    await screen.findByRole("heading", { name: "Nothing found for “sing”" });
  });

  it("keeps the cursor in the field after a search on a screen with a mouse", async () => {
    serve(() => results([video("videoNumber")]));
    renderPage();

    searchFor("sing");

    await screen.findByRole("article");
    expect(document.activeElement).toBe(
      screen.getByRole("searchbox", { name: "Word or phrase" }),
    );
  });

  it("leaves the keyboard closed after a search on a touch screen, so the results can be seen", async () => {
    useScreenWithMouse(false);
    serve(() => results([video("videoNumber")]));
    renderPage();

    searchFor("sing");

    await screen.findByRole("article");
    expect(document.activeElement).toBe(document.body);
  });

  it("says a video waiting for its transcript was searched by its title only", async () => {
    serve(() =>
      results([
        video("notYetReady", {
          transcript_ready: false,
          occurrence_count: 0,
          places: [],
        }),
      ]),
    );
    window.history.replaceState(null, "", "/search?q=sing");
    renderPage();

    const result = await screen.findByRole("article");
    expect(result.textContent).toContain(
      "Not transcribed yet: only its title was searched.",
    );
  });

  it("asks a person who follows no channel to follow one, rather than saying nothing was found", async () => {
    serve(() => results([]), []);
    window.history.replaceState(null, "", "/search?q=sing");
    renderPage();

    expect(
      await screen.findByRole("heading", {
        name: "Follow a channel to search its videos",
      }),
    ).toBeTruthy();
    expect(
      screen
        .getByRole("link", { name: "Follow a channel" })
        .getAttribute("href"),
    ).toBe("/channels");
    expect(screen.queryByText(/Nothing found/)).toBeNull();
  });
});
