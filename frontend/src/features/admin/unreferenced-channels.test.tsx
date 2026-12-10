import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { UnreferencedChannels } from "@/features/admin/unreferenced-channels";
import type { UnreferencedChannel } from "@/features/admin/unreferenced-channels-api";
import { TimeZoneProvider } from "@/shared/lib/time-zone";

// WI-029 C12: the Admin page's channels no one follows, in each of their
// states, with the API replaced by a stub.

const fetchMock = vi.fn<typeof fetch>();

function channel(
  id: string,
  name: string | null,
  changes: Partial<UnreferencedChannel> = {},
): UnreferencedChannel {
  const youtubeChannelId = `UC${id.padEnd(22, "x")}`;
  return {
    id,
    youtube_channel_id: youtubeChannelId,
    youtube_url: `https://www.youtube.com/channel/${youtubeChannelId}`,
    name,
    video_count: 12,
    last_followed_at: "2026-12-08T09:00:00Z",
    ...changes,
  };
}

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

/**
 * An API listing these channels. A purge answers `purgeAnswer`, or removes
 * the channel and answers 204 when it is not given.
 */
function serve(channels: UnreferencedChannel[], purgeAnswer?: Response) {
  fetchMock.mockImplementation((input, init) => {
    if ((init?.method ?? "GET") === "GET") {
      return Promise.resolve(json(200, { channels: [...channels] }));
    }
    if (purgeAnswer) return Promise.resolve(purgeAnswer);
    const id = (input as string).split("/").at(-1);
    channels.splice(
      channels.findIndex((item) => item.id === id),
      1,
    );
    return Promise.resolve(new Response(null, { status: 204 }));
  });
}

function renderSection() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <TimeZoneProvider timeZone="Asia/Singapore">
        <UnreferencedChannels />
      </TimeZoneProvider>
    </QueryClientProvider>,
  );
}

function purges() {
  return fetchMock.mock.calls.filter(([, init]) => init?.method === "DELETE");
}

async function openPurge(label: string) {
  fireEvent.click(
    await screen.findByRole("button", { name: `Purge ${label}` }),
  );
  return screen.findByRole("alertdialog");
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

describe("WI-029 C12: channels no one follows", () => {
  it("says what is loading while the list is asked for", () => {
    fetchMock.mockReturnValue(new Promise(() => undefined));
    renderSection();

    expect(
      screen
        .getByText("Loading channels no one follows…")
        .closest("[role=status]"),
    ).not.toBeNull();
    expect(screen.queryByText(/Someone follows every channel/)).toBeNull();
  });

  it("offers to try again when the list cannot be loaded", async () => {
    fetchMock.mockResolvedValueOnce(json(500, { code: "internal_error" }));
    renderSection();

    const alert = await screen.findByRole("alert");
    expect(
      within(alert).getByText(
        "The channels no one follows could not be loaded",
      ),
    ).toBeDefined();

    serve([channel("a", "Kept Channel")]);
    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Kept Channel")).toBeDefined();
  });

  it("says when someone follows every channel, with no count in the heading", async () => {
    serve([]);
    renderSection();

    expect(
      await screen.findByText(/Someone follows every channel/),
    ).toBeDefined();
    expect(
      screen.getByRole("heading", { name: "Channels no one follows" }),
    ).toBeDefined();
  });

  it("counts the channels in its heading (UX-085)", async () => {
    serve([channel("a", "Old Channel"), channel("b", null)]);
    renderSection();

    await screen.findByText("Old Channel");
    expect(screen.getByRole("heading").textContent).toBe(
      "Channels no one follows (2)",
    );
  });

  it("lists each channel with its videos and when it was last followed", async () => {
    serve([
      channel("a", "频道 Channel", { video_count: 1 }),
      channel("b", null, { last_followed_at: null }),
    ]);
    renderSection();

    const named = (await screen.findByText("频道 Channel")).closest("li")!;
    expect(screen.getByText("频道 Channel").getAttribute("lang")).toBe("");
    expect(
      within(named).getByText("1 video · last followed on 8 Dec 2026"),
    ).toBeDefined();

    const unnamed = screen.getByText("Name not known yet").closest("li")!;
    expect(
      within(unnamed).getByText(
        "12 videos · not known when it was last followed",
      ),
    ).toBeDefined();
  });

  it("links each channel's YouTube ID to its page on YouTube, in a new tab (UX-089)", async () => {
    serve([channel("a", "Old Channel"), channel("b", null)]);
    renderSection();

    for (const id of ["a", "b"]) {
      const youtubeChannelId = `UC${id.padEnd(22, "x")}`;
      const link = await screen.findByRole("link", {
        name: `${youtubeChannelId} (opens YouTube in a new tab)`,
      });
      expect(link.getAttribute("href")).toBe(
        `https://www.youtube.com/channel/${youtubeChannelId}`,
      );
      expect(link.getAttribute("target")).toBe("_blank");
    }
  });

  it("asks once, naming what is lost, and keeps the channel when told to", async () => {
    serve([channel("a", "Old Channel")]);
    renderSection();

    const dialog = await openPurge("Old Channel");
    expect(within(dialog).getByText("Purge Old Channel?")).toBeDefined();
    expect(
      within(dialog).getByText(
        /Its 12 videos, every transcript and summary, and its sync history are deleted for everyone/,
      ),
    ).toBeDefined();

    fireEvent.click(
      within(dialog).getByRole("button", { name: "Keep channel" }),
    );
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(purges()).toHaveLength(0);
    expect(screen.getByText("Old Channel")).toBeDefined();
  });

  it("purges, announces it, removes the row and moves the focus to the heading", async () => {
    serve([channel("a", "Old Channel"), channel("b", "Other Channel")]);
    renderSection();

    const dialog = await openPurge("Old Channel");
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Purge channel" }),
    );

    expect(
      await screen.findByText("Purged Old Channel and its 12 videos."),
    ).toBeDefined();
    expect(purges()[0]?.[0]).toBe("/api/admin/unreferenced-channels/a");
    await waitFor(() => expect(screen.queryByText("Old Channel")).toBeNull());
    expect(screen.getByText("Other Channel")).toBeDefined();
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: /^Channels no one follows/ }),
    );
  });

  it("says why a purge was refused when someone follows the channel again, and reloads the list", async () => {
    const channels = [channel("a", "Old Channel")];
    serve(
      channels,
      json(409, {
        code: "channel_followed",
        detail: "Someone follows this channel now, so it was kept.",
      }),
    );
    renderSection();

    const dialog = await openPurge("Old Channel");
    // Someone follows it while the administrator decides.
    channels.splice(0, 1);
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Purge channel" }),
    );

    expect(
      await screen.findByText(
        "Someone follows Old Channel again, so it was kept.",
      ),
    ).toBeDefined();
    await waitFor(() => expect(screen.queryByText("Old Channel")).toBeNull());
    expect(screen.getByText(/Someone follows every channel/)).toBeDefined();
  });

  it("keeps the row and says nothing was deleted when the purge fails", async () => {
    serve(
      [channel("a", "Old Channel")],
      json(500, { code: "internal_error", request_id: "req-1" }),
    );
    renderSection();

    const dialog = await openPurge("Old Channel");
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Purge channel" }),
    );

    expect((await screen.findByRole("alert")).textContent).toBe(
      // UX-088: the reader is the administrator, so say where the reference leads.
      "Purging this channel did not work. Nothing was deleted. Try again. If it keeps failing, look for the reference req-1 in the API's log (docker compose logs api).",
    );
    expect(screen.getByText("Old Channel")).toBeDefined();
  });
});
