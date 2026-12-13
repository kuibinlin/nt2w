import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ChannelsPage } from "@/features/channels/channels-page";
import type { Subscription } from "@/features/channels/subscriptions-api";
import { TimeZoneProvider } from "@/shared/lib/time-zone";

// WI-009 C9: the Channels page in each of its states, from the person's side,
// with the API replaced by a stub that keeps the subscriptions in memory.

const fetchMock = vi.fn<typeof fetch>();

function subscription(
  id: string,
  name: string | null,
  changes: Partial<Subscription> = {},
): Subscription {
  const youtubeChannelId = `UC${id.padEnd(22, "x")}`;
  return {
    id,
    enabled: true,
    created_at: "2026-12-08T09:00:00Z",
    initial_sync_completed_at: null,
    first_sync_failed: false,
    channel: {
      youtube_channel_id: youtubeChannelId,
      name,
      youtube_url: `https://www.youtube.com/channel/${youtubeChannelId}`,
    },
    ...changes,
  };
}

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

/** An API with these subscriptions, answering the five subscription routes. */
function serve(subscriptions: Subscription[], pageSize = 50) {
  fetchMock.mockImplementation((input, init) => {
    // apiRequest passes a path as a string, and a body as JSON text.
    const url = new URL(input as string, "http://nt2w.test");
    const method = init?.method ?? "GET";
    const id = url.pathname.split("/")[3];
    if (method === "GET") {
      const start = Number(url.searchParams.get("cursor") ?? "0");
      const end = start + pageSize;
      return Promise.resolve(
        json(200, {
          items: subscriptions.slice(start, end),
          next_cursor: end < subscriptions.length ? String(end) : null,
        }),
      );
    }
    const isFirstSyncRestart = url.pathname.endsWith("/first-sync");
    if (method === "POST" && !isFirstSyncRestart) {
      const added = subscription("new", "Added Channel");
      subscriptions.unshift(added);
      return Promise.resolve(json(201, added));
    }
    const index = subscriptions.findIndex((item) => item.id === id);
    const existing = subscriptions[index];
    if (existing === undefined) {
      return Promise.resolve(json(404, { code: "not_found" }));
    }
    if (isFirstSyncRestart) {
      const restarted = { ...existing, first_sync_failed: false };
      subscriptions[index] = restarted;
      return Promise.resolve(json(200, restarted));
    }
    if (method === "PATCH") {
      const { enabled } = JSON.parse(init?.body as string) as {
        enabled: boolean;
      };
      // A new object, as a real answer would be, so that the page sees a change.
      const updated = { ...existing, enabled };
      subscriptions[index] = updated;
      return Promise.resolve(json(200, updated));
    }
    subscriptions.splice(index, 1);
    return Promise.resolve(new Response(null, { status: 204 }));
  });
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <TimeZoneProvider timeZone="Asia/Singapore">
        <ChannelsPage />
      </TimeZoneProvider>
    </QueryClientProvider>,
  );
}

function requests(method: string) {
  return fetchMock.mock.calls.filter(
    ([, init]) => (init?.method ?? "GET") === method,
  );
}

/** The list item that holds this text. */
function itemWith(text: string): HTMLElement {
  const item = screen.getByText(text).closest("li");
  if (item === null) throw new Error(`"${text}" is not in a list item`);
  return item;
}

function follow(text: string) {
  fireEvent.change(screen.getByLabelText("Channel link, handle or ID"), {
    target: { value: text },
  });
  fireEvent.click(screen.getByRole("button", { name: "Follow channel" }));
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

describe("the list of followed channels", () => {
  it("says it is loading, never that there is nothing, until the API answers", async () => {
    let answer: (response: Response) => void = () => undefined;
    fetchMock.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve;
      }),
    );
    renderPage();

    const statuses = await screen.findAllByRole("status");
    expect(statuses.map((status) => status.textContent)).toContain(
      "Loading your channels…",
    );
    expect(screen.queryByText("No channels yet")).toBeNull();

    answer(json(200, { items: [], next_cursor: null }));
    expect(
      await screen.findByRole("heading", { name: "No channels yet" }),
    ).toBeTruthy();
  });

  it("when empty, says what will appear and leaves the form above as the one action", async () => {
    serve([]);
    renderPage();

    await screen.findByRole("heading", { name: "No channels yet" });

    expect(
      screen.getAllByRole("button").map((button) => button.textContent),
    ).toEqual(["Follow channel"]);
  });

  it("says plainly when the list could not be loaded, and tries again", async () => {
    fetchMock.mockResolvedValueOnce(json(500, { code: "internal_error" }));
    renderPage();

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Your channels could not be loaded");

    serve([subscription("a", "Example Channel")]);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Example Channel")).toBeTruthy();
  });

  it("shows each channel's name, or its ID until the name is known, and its sync status", async () => {
    const longName = `${"A".repeat(40)}${" and a very long channel name".repeat(6)}`;
    serve([
      subscription("a", longName),
      subscription("b", "新闻频道"),
      subscription("c", null),
      subscription("d", "Paused Channel", { enabled: false }),
      subscription("e", "Synced Channel", {
        initial_sync_completed_at: "2026-12-07T12:46:00Z",
      }),
    ]);
    renderPage();

    expect(await screen.findAllByRole("listitem")).toHaveLength(5);
    // The name is a link inside its line, which is clamped and carries the language.
    const lineOf = (text: string) => screen.getByText(text).closest("p");
    expect(lineOf(longName)?.className).toContain("line-clamp-2");
    expect(lineOf("新闻频道")?.getAttribute("lang")).toBe("");
    expect(itemWith("新闻频道").textContent).toContain(
      "Waiting for first sync",
    );
    expect(itemWith("UCcxxxxxxxxxxxxxxxxxxxxx").textContent).toContain(
      "Name not known yet",
    );
    const paused = itemWith("Paused Channel");
    expect(paused.textContent).toContain(
      "Paused: hidden from your feed and search, and not checked",
    );
    expect(within(paused).getByRole("button", { name: "Resume" })).toBeTruthy();
    const synced = itemWith("Synced Channel");
    expect(synced.textContent).toContain("First sync finished 7 Dec 2026");
    expect(
      within(synced)
        .getByRole("link", { name: "Open Synced Channel on YouTube" })
        .getAttribute("rel"),
    ).toBe("noopener noreferrer");
  });

  it("opens an active channel's videos from its name, and a paused one's name opens nothing (WI-038 C6)", async () => {
    serve([
      subscription("a", "Example Channel"),
      subscription("c", null),
      subscription("d", "Paused Channel", { enabled: false }),
    ]);
    renderPage();
    await screen.findAllByRole("listitem");

    expect(
      within(itemWith("Example Channel"))
        .getByRole("link", { name: "Example Channel" })
        .getAttribute("href"),
    ).toBe("/videos?channel=UCaxxxxxxxxxxxxxxxxxxxxx");
    expect(
      screen
        .getByRole("link", { name: "UCcxxxxxxxxxxxxxxxxxxxxx" })
        .getAttribute("href"),
    ).toBe("/videos?channel=UCcxxxxxxxxxxxxxxxxxxxxx");
    expect(
      within(itemWith("Paused Channel")).queryByRole("link", {
        name: "Paused Channel",
      }),
    ).toBeNull();
  });

  it("loads the next page when asked", async () => {
    serve([subscription("a", "First"), subscription("b", "Second")], 1);
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: "Show more channels" }),
    );

    expect(await screen.findByText("Second")).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: "Show more channels" }),
    ).toBeNull();
  });
});

describe("following a channel", () => {
  it("asks for something before sending anything", async () => {
    serve([]);
    renderPage();
    await screen.findByText("No channels yet");

    follow("   ");

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Paste a channel link, a handle such as @name, or a channel ID.",
    );
    expect(requests("POST")).toHaveLength(0);
  });

  it("adds the channel at once, says so, and clears the field", async () => {
    serve([]);
    renderPage();

    follow("  @addedchannel ");

    expect(
      await screen.findByText(
        "Now following Added Channel. Its videos will appear in your feed after its first sync.",
      ),
    ).toBeTruthy();
    expect(await screen.findByText("Added Channel")).toBeTruthy();
    expect(requests("POST")[0]?.[1]?.body).toBe(
      JSON.stringify({ channel: "@addedchannel" }),
    );
    expect(
      screen.getByLabelText<HTMLInputElement>("Channel link, handle or ID")
        .value,
    ).toBe("");
  });

  it("shows the API's reason under the field and keeps what was typed", async () => {
    serve([]);
    renderPage();
    await screen.findByText("No channels yet");
    fetchMock.mockResolvedValueOnce(
      json(422, {
        code: "invalid_channel_link",
        detail: "Only channel links on youtube.com can be followed.",
      }),
    );

    follow("https://example.org/@someone");

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(
      "Only channel links on youtube.com can be followed.",
    );
    const field = screen.getByLabelText("Channel link, handle or ID");
    expect((field as HTMLInputElement).value).toBe(
      "https://example.org/@someone",
    );
    expect(field.getAttribute("aria-invalid")).toBe("true");
    expect(field.getAttribute("aria-describedby")).toContain("channel-error");
    expect(document.activeElement).toBe(field);
  });

  it("WI-029 C12: says so when following one more channel would pass the limit", async () => {
    serve([]);
    renderPage();
    await screen.findByText("No channels yet");
    const detail =
      "You follow 200 channels, the most one person may follow here. Remove one you no longer need to follow another.";
    fetchMock.mockResolvedValueOnce(
      json(409, { code: "channel_limit_reached", detail }),
    );

    follow("@onemore");

    expect((await screen.findByRole("alert")).textContent).toBe(detail);
    expect(
      screen.getByLabelText<HTMLInputElement>("Channel link, handle or ID")
        .value,
    ).toBe("@onemore");
  });

  it("says when to try again after following too many channels in an hour", async () => {
    serve([]);
    renderPage();
    await screen.findByText("No channels yet");
    const detail =
      "You have reached the limit of 20 channels followed, resumed or retried in an hour. Try again in 12 minutes.";
    fetchMock.mockResolvedValueOnce(
      json(429, { code: "too_many_follows", detail }),
    );

    follow("@onemore");

    expect((await screen.findByRole("alert")).textContent).toBe(detail);
    expect(
      screen.getByLabelText<HTMLInputElement>("Channel link, handle or ID")
        .value,
    ).toBe("@onemore");
  });

  it("says when NT2W cannot be reached", async () => {
    serve([]);
    renderPage();
    await screen.findByText("No channels yet");
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));

    follow("@someone");

    expect((await screen.findByRole("alert")).textContent).toBe(
      "NT2W could not be reached. Check your connection and try again.",
    );
  });
});

describe("pausing and removing", () => {
  it("pauses and resumes, saying what happened", async () => {
    serve([subscription("a", "Example Channel")]);
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Pause" }));

    expect(
      await screen.findByText(
        "Paused Example Channel. Its videos are hidden from your feed and search until you resume it.",
      ),
    ).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "Resume" }));
    expect(await screen.findByText("Resumed Example Channel.")).toBeTruthy();
    expect(requests("PATCH").map(([, init]) => init?.body)).toEqual([
      JSON.stringify({ enabled: false }),
      JSON.stringify({ enabled: true }),
    ]);
  });

  it("asks once before removing, with the safe choice focused, and offers pausing instead", async () => {
    serve([subscription("a", "Example Channel")]);
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Remove" }));

    const question = screen.getByRole("group", {
      name: "Remove Example Channel?",
    });
    expect(question.textContent).toContain(
      "Its videos leave your feed and search, and new ones are no longer summarised for you. Pausing hides them too, but keeps the channel in your list so that resuming brings them back.",
    );
    expect(document.activeElement).toBe(
      within(question).getByRole("button", { name: "Keep channel" }),
    );
    fireEvent.click(
      within(question).getByRole("button", { name: "Pause instead" }),
    );

    expect(
      await screen.findByText(
        "Paused Example Channel. Its videos are hidden from your feed and search until you resume it.",
      ),
    ).toBeTruthy();
    expect(screen.queryByRole("group")).toBeNull();
    expect(requests("DELETE")).toHaveLength(0);
  });

  it("removes the channel when the person confirms, and keeps the keyboard in the list", async () => {
    serve([
      subscription("a", "Example Channel"),
      subscription("b", "Other Channel"),
    ]);
    renderPage();

    fireEvent.click(
      within(await waitFor(() => itemWith("Example Channel"))).getByRole(
        "button",
        { name: "Remove" },
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "Remove channel" }));

    expect(
      await screen.findByText("Stopped following Example Channel."),
    ).toBeTruthy();
    await waitFor(() =>
      expect(screen.getAllByRole("listitem")).toHaveLength(1),
    );
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: "Following" }),
    );
    expect(requests("DELETE")[0]?.[0]).toBe("/api/subscriptions/a");
  });

  it("after removing the last channel, takes the keyboard to the field", async () => {
    serve([subscription("a", "Example Channel")]);
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Remove" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove channel" }));

    expect(
      await screen.findByRole("heading", { name: "No channels yet" }),
    ).toBeTruthy();
    expect(document.activeElement).toBe(
      screen.getByLabelText("Channel link, handle or ID"),
    );
  });

  it("keeps the channel when the person changes their mind", async () => {
    serve([subscription("a", "Example Channel")]);
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Remove" }));
    fireEvent.click(screen.getByRole("button", { name: "Keep channel" }));

    expect(screen.queryByRole("group")).toBeNull();
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "Remove" }),
    );
    expect(requests("DELETE")).toHaveLength(0);
  });

  it("says when a change did not work", async () => {
    serve([subscription("a", "Example Channel")]);
    renderPage();
    await screen.findByText("Example Channel");
    fetchMock.mockResolvedValueOnce(
      json(500, { code: "internal_error", request_id: "abc123" }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Pause" }));

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Changing this channel did not work. Try again. If it keeps failing, give an administrator the reference abc123.",
    );
  });

  it("shows only the failure of the latest action", async () => {
    serve([subscription("a", "Example Channel")]);
    renderPage();
    await screen.findByText("Example Channel");
    fetchMock.mockResolvedValueOnce(
      json(500, { code: "internal_error", request_id: "pause1" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    await screen.findByRole("alert");
    fetchMock.mockResolvedValueOnce(
      json(500, { code: "internal_error", request_id: "remove1" }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove channel" }));

    await waitFor(() =>
      expect(screen.getByRole("alert").textContent).toBe(
        "Removing this channel did not work. Try again. If it keeps failing, give an administrator the reference remove1.",
      ),
    );
  });
});

describe("a first sync that failed (WI-039 C6, UX-098)", () => {
  it("says so, and starts it again when asked", async () => {
    serve([subscription("a", "Example Channel", { first_sync_failed: true })]);
    renderPage();

    await screen.findByText("Example Channel");
    const item = itemWith("Example Channel");
    expect(item.textContent).toContain("First sync failed");
    expect(item.textContent).not.toContain("Waiting for first sync");
    fireEvent.click(within(item).getByRole("button", { name: "Try again" }));

    expect(
      await screen.findByText(
        "Started the first sync of Example Channel again.",
      ),
    ).toBeTruthy();
    await waitFor(() =>
      expect(itemWith("Example Channel").textContent).toContain(
        "Waiting for first sync",
      ),
    );
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "Pause" }),
    );
    expect(requests("POST").map(([input]) => input)).toEqual([
      "/api/subscriptions/a/first-sync",
    ]);
  });

  it("says why when it could not be started again, and keeps the button", async () => {
    serve([subscription("a", "Example Channel", { first_sync_failed: true })]);
    renderPage();
    await screen.findByText("Example Channel");
    const detail =
      "You have reached the limit of 20 channels followed, resumed or retried in an hour. Try again in 12 minutes.";
    fetchMock.mockResolvedValueOnce(
      json(429, { code: "too_many_follows", detail }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect((await screen.findByRole("alert")).textContent).toBe(detail);
    expect(itemWith("Example Channel").textContent).toContain(
      "First sync failed",
    );
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("is not offered while the first sync is waiting, after it finished, or when paused", async () => {
    serve([
      subscription("a", "Waiting Channel"),
      subscription("b", "Synced Channel", {
        initial_sync_completed_at: "2026-12-07T12:46:00Z",
      }),
      subscription("c", "Paused Channel", { enabled: false }),
    ]);
    renderPage();

    expect(await screen.findAllByRole("listitem")).toHaveLength(3);
    expect(screen.queryByText(/First sync failed/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });
});
