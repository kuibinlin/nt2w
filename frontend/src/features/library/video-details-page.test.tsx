import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Transcript, VideoDetails } from "@/features/library/library-api";
import { followHistory } from "@/shared/testing/search-params-stub";
import { VideoDetailsPage } from "@/features/library/video-details-page";
import { TimeZoneProvider } from "@/shared/lib/time-zone";

vi.mock("next/navigation", () => import("@/shared/testing/search-params-stub"));

// WI-018 C6: the Video details page in each of its states, from the person's
// side, with the API replaced by a stub.

const fetchMock = vi.fn<typeof fetch>();
const VIDEO_ID = "sharedReady";

function details(changes: Partial<VideoDetails> = {}): VideoDetails {
  return {
    youtube_video_id: VIDEO_ID,
    title: "AI in Southeast Asia",
    youtube_url: `https://www.youtube.com/watch?v=${VIDEO_ID}`,
    channel: {
      youtube_channel_id: "UCexamplechannel00000000",
      name: "AI Technology Weekly",
      youtube_url: "https://www.youtube.com/channel/UCexamplechannel00000000",
    },
    published_at: "2026-11-20T02:30:00Z",
    publication_date: "2026-11-20",
    publication_precision: "exact",
    duration_seconds: 3_900,
    language: "en",
    processing_state: "ready",
    summary: {
      text: "Overview\nSingapore invests heavily in AI, the speaker says.\n\nKey takeaways:\n- Companies adopt it.\n- Training grows.",
      language: "en",
    },
    transcript_truncated: false,
    ...changes,
  };
}

function transcript(changes: Partial<Transcript> = {}): Transcript {
  return {
    youtube_video_id: VIDEO_ID,
    language: "en",
    truncated: false,
    paragraphs: [
      "Singapore has invested heavily in AI.",
      "Many Singaporean companies are adopting AI.",
    ],
    segments: [
      {
        index: 0,
        start_ms: 154_400,
        end_ms: 159_800,
        text: "Singapore has invested heavily in AI.",
        playback_url: `https://www.youtube.com/watch?v=${VIDEO_ID}&t=151s`,
      },
      {
        index: 1,
        start_ms: 3_723_000,
        end_ms: 3_725_000,
        text: "Many Singaporean companies are adopting AI.",
        playback_url: `https://www.youtube.com/watch?v=${VIDEO_ID}&t=3723s`,
      },
    ],
    ...changes,
  };
}

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

/** An API with this video and its transcript. */
function serve(video: Response, text: Response = json(200, transcript())) {
  fetchMock.mockImplementation((input) =>
    Promise.resolve(
      (input as string).endsWith("/transcript") ? text.clone() : video.clone(),
    ),
  );
}

function renderPage(tab?: string) {
  window.history.replaceState(
    null,
    "",
    `/videos/${VIDEO_ID}${tab ? `?tab=${tab}` : ""}`,
  );
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <TimeZoneProvider timeZone="Asia/Singapore">
        <VideoDetailsPage videoId={VIDEO_ID} />
      </TimeZoneProvider>
    </QueryClientProvider>,
  );
}

function transcriptRequests() {
  return fetchMock.mock.calls.filter(([input]) =>
    (input as string).endsWith("/transcript"),
  );
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  followHistory();
});

afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

describe("a video that is ready", () => {
  it("opens on its summary, marked as machine-written, under its title, channel, date and length", async () => {
    serve(json(200, details()));
    renderPage();

    const title = await screen.findByRole("heading", {
      level: 1,
      name: "AI in Southeast Asia",
    });
    expect(title.getAttribute("lang")).toBe("");
    const main = screen.getByRole("article");
    // The channel's name opens its other videos in NT2W (WI-038 C6).
    expect(
      within(main)
        .getByRole("link", { name: "AI Technology Weekly" })
        .getAttribute("href"),
    ).toBe("/videos?channel=UCexamplechannel00000000");
    expect(main.textContent).toContain("20 Nov 2026 · 1 hr 5 min");
    expect(
      screen
        .getByRole("tab", { name: "Summary" })
        .getAttribute("aria-selected"),
    ).toBe("true");
    // One panel on screen; the others stay mounted but hidden.
    expect(screen.getAllByRole("tabpanel")).toHaveLength(1);
    const summary = screen.getByRole("region", { name: "Summary" });
    expect(summary.textContent).toContain("Written by a machine");
    // The model's headings and bullets become headings and a list.
    const headings = within(summary).getAllByRole("heading", { level: 2 });
    expect(headings.map((heading) => heading.textContent)).toEqual([
      "Overview",
      "Key takeaways",
    ]);
    expect(
      within(summary)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["Companies adopt it.", "Training grows."]);
    expect(headings[0]?.closest("[lang]")?.getAttribute("lang")).toBe("en");
    const watch = screen.getByRole("link", { name: /Watch on YouTube/ });
    expect(watch.getAttribute("href")).toBe(
      `https://www.youtube.com/watch?v=${VIDEO_ID}`,
    );
    expect(watch.getAttribute("target")).toBe("_blank");
  });

  it("keeps the chosen tab in the address, and opens on the tab the address names", async () => {
    serve(json(200, details()));
    renderPage("timestamps");

    expect(
      (
        await screen.findByRole("tab", { name: "Timestamped transcript" })
      ).getAttribute("aria-selected"),
    ).toBe("true");
    expect(
      await screen.findByRole("link", {
        name: "Play from 02:34 (opens in a new tab)",
      }),
    ).toBeTruthy();

    fireEvent.mouseDown(screen.getByRole("tab", { name: "Full transcript" }));

    expect(window.location.search).toBe("?tab=transcript");
    expect(
      await screen.findByRole("button", { name: "Copy transcript" }),
    ).toBeTruthy();
  });

  it("falls back to the summary for a tab it does not know", async () => {
    serve(json(200, details()));
    renderPage("nonsense");

    expect(
      (await screen.findByRole("tab", { name: "Summary" })).getAttribute(
        "aria-selected",
      ),
    ).toBe("true");
  });

  it("links every timestamp to YouTube at that second, in a new tab (FR-14)", async () => {
    serve(json(200, details()));
    renderPage("timestamps");

    const early = await screen.findByRole("link", {
      name: "Play from 02:34 (opens in a new tab)",
    });
    const late = screen.getByRole("link", {
      name: "Play from 01:02:03 (opens in a new tab)",
    });
    expect(early.getAttribute("href")).toBe(
      `https://www.youtube.com/watch?v=${VIDEO_ID}&t=151s`,
    );
    expect(late.getAttribute("href")).toBe(
      `https://www.youtube.com/watch?v=${VIDEO_ID}&t=3723s`,
    );
    expect(early.getAttribute("target")).toBe("_blank");
    expect(early.getAttribute("rel")).toContain("noopener");
  });

  it("copies the readable transcript in one action, and says so (T5)", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>(() =>
      Promise.resolve(),
    );
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    serve(json(200, details()));
    renderPage("transcript");

    fireEvent.click(
      await screen.findByRole("button", { name: "Copy transcript" }),
    );

    expect(
      (await screen.findByText("Transcript copied.")).getAttribute("role"),
    ).toBe("status");
    expect(writeText).toHaveBeenCalledWith(
      "Singapore has invested heavily in AI.\n\nMany Singaporean companies are adopting AI.",
    );
  });

  it("says when copying failed, and how to copy instead", async () => {
    vi.stubGlobal("navigator", {
      clipboard: { writeText: () => Promise.reject(new Error("denied")) },
    });
    serve(json(200, details()));
    renderPage("transcript");

    fireEvent.click(
      await screen.findByRole("button", { name: "Copy transcript" }),
    );

    expect(
      await screen.findByText(
        "The transcript could not be copied. Select the text and copy it instead.",
      ),
    ).toBeTruthy();
  });

  it("marks a Chinese transcript as Chinese, and a truncated one as possibly incomplete", async () => {
    serve(
      json(200, details({ language: "zh", transcript_truncated: true })),
      json(
        200,
        transcript({
          language: "zh",
          truncated: true,
          paragraphs: ["新加坡在人工智能上投入很多。"],
        }),
      ),
    );
    renderPage("transcript");

    const paragraph = await screen.findByText("新加坡在人工智能上投入很多。");
    expect(paragraph.closest("[lang]")?.getAttribute("lang")).toBe("zh");
    expect(
      screen.getByRole("region", { name: "Transcript" }).textContent,
    ).toContain("Parts of it may be missing");
  });

  it("says when a transcript holds no speech", async () => {
    serve(
      json(200, details()),
      json(200, transcript({ paragraphs: [], segments: [] })),
    );
    renderPage("timestamps");

    // Only the visible panel is checked: the hidden Full transcript panel says the same.
    await screen.findByRole("tab", { name: "Timestamped transcript" });
    await waitFor(() =>
      expect(screen.getByRole("tabpanel").textContent).toContain(
        "No speech was found in this video, so its transcript is empty.",
      ),
    );
  });

  it("shows untrusted text as text, never as markup", async () => {
    const markup = '<img src=x onerror="alert(1)"> & <b>bold</b>';
    serve(
      json(
        200,
        details({ title: markup, summary: { text: markup, language: "en" } }),
      ),
      json(200, transcript({ paragraphs: [markup] })),
    );
    renderPage("transcript");

    expect(
      await screen.findByRole("heading", { level: 1, name: markup }),
    ).toBeTruthy();
    expect(await screen.findByText(markup, { selector: "p" })).toBeTruthy();
    expect(document.querySelector("article img, article b")).toBeNull();
  });
});

describe("a video still being processed, or failed (T4)", () => {
  it.each([
    ["queued", "Waiting to be transcribed"],
    ["transcribing", "Transcribing"],
    ["failed", "Could not be processed"],
  ] as const)(
    "%s: says so where the summary and the transcripts would be, and asks for no transcript",
    async (state, label) => {
      serve(json(200, details({ processing_state: state, summary: null })));
      renderPage();

      expect((await screen.findByRole("tabpanel")).textContent).toContain(
        label,
      );
      fireEvent.mouseDown(
        screen.getByRole("tab", { name: "Timestamped transcript" }),
      );
      expect(screen.getByRole("tabpanel").textContent).toContain(label);
      expect(transcriptRequests()).toHaveLength(0);
    },
  );

  it("failed: promises only what an administrator can do, which is to see what went wrong (UX-083)", async () => {
    serve(json(200, details({ processing_state: "failed", summary: null })));
    renderPage();

    const panel = await screen.findByRole("tabpanel");
    expect(panel.textContent).toContain(
      "You can still watch it on YouTube. An administrator can see what went wrong.",
    );
    expect(panel.textContent).not.toMatch(/try it again/);
  });

  it("no speech: says calmly in every tab that there is nothing to read, and asks for no transcript", async () => {
    serve(json(200, details({ processing_state: "no_speech", summary: null })));
    renderPage();

    const explanation =
      "No speech was found in this video, so it has no transcript or summary.";
    const summaryPanel = await screen.findByRole("tabpanel");
    expect(summaryPanel.textContent).toContain(explanation);
    expect(summaryPanel.textContent).not.toMatch(/wrong|failed|queue/i);
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Full transcript" }));
    expect(screen.getByRole("tabpanel").textContent).toContain(explanation);
    fireEvent.mouseDown(
      screen.getByRole("tab", { name: "Timestamped transcript" }),
    );
    expect(screen.getByRole("tabpanel").textContent).toContain(explanation);
    expect(transcriptRequests()).toHaveLength(0);
  });

  it("summarising: says the summary is being written, and shows the transcript already", async () => {
    serve(
      json(200, details({ processing_state: "summarising", summary: null })),
    );
    renderPage();

    expect((await screen.findByRole("tabpanel")).textContent).toContain(
      "Writing the summary",
    );
    fireEvent.mouseDown(
      screen.getByRole("tab", { name: "Timestamped transcript" }),
    );
    expect(
      await screen.findByRole("link", {
        name: "Play from 02:34 (opens in a new tab)",
      }),
    ).toBeTruthy();
  });
  it("WI-032 C5: a summary that failed for good says so, not that it is being written, and the transcript still reads", async () => {
    serve(
      json(200, details({ processing_state: "summary_failed", summary: null })),
    );
    renderPage();

    const summaryPanel = await screen.findByRole("tabpanel");
    expect(summaryPanel.textContent).toContain("Summary could not be written");
    expect(summaryPanel.textContent).not.toContain("Writing the summary");
    fireEvent.mouseDown(
      screen.getByRole("tab", { name: "Timestamped transcript" }),
    );
    expect(
      await screen.findByRole("link", {
        name: "Play from 02:34 (opens in a new tab)",
      }),
    ).toBeTruthy();
  });
});

describe("a video that cannot be shown", () => {
  it("says it is loading, and nothing else, until the API answers", () => {
    fetchMock.mockReturnValue(new Promise(() => undefined));
    renderPage();

    expect(screen.getByRole("status").textContent).toContain(
      "Loading the video…",
    );
    expect(screen.queryByText("This video is not in your library")).toBeNull();
  });

  it("wrong user: a video of a channel the person does not follow is shown as not found, like a missing one", async () => {
    // The API answers both with the same 404 (AC-18); the page can tell nothing more.
    serve(
      json(404, {
        code: "not_found",
        detail: "None of the channels you follow has a video with this ID.",
      }),
    );
    renderPage();

    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "This video is not in your library",
      }),
    ).toBeTruthy();
    expect(
      screen
        .getByRole("link", { name: "Go to your feed" })
        .getAttribute("href"),
    ).toBe("/");
    expect(transcriptRequests()).toHaveLength(0);
  });

  it("says plainly when the video could not be loaded, and tries again", async () => {
    let failing = true;
    fetchMock.mockImplementation(() =>
      Promise.resolve(
        failing ? json(503, { code: "internal_error" }) : json(200, details()),
      ),
    );
    renderPage();

    expect((await screen.findByRole("alert")).textContent).toContain(
      "This video could not be loaded",
    );
    failing = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect(
      await screen.findByRole("heading", { name: "AI in Southeast Asia" }),
    ).toBeTruthy();
  });
});
