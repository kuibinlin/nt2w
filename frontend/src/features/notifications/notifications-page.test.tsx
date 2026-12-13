import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Destination } from "@/features/notifications/destinations-api";
import { NotificationsPage } from "@/features/notifications/notifications-page";
import { TimeZoneProvider } from "@/shared/lib/time-zone";

// WI-016 C9: the Notifications page in each of its states, from the person's
// side, with the API replaced by a stub that keeps the destinations in memory.

const fetchMock = vi.fn<typeof fetch>();
const SLACK_URL =
  "https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx";

function destination(
  id: string,
  name: string,
  changes: Partial<Destination> = {},
): Destination {
  return {
    id,
    platform: "slack",
    name,
    enabled: true,
    credential_hint: "Webhook ending …uvwx",
    created_at: "2026-12-08T09:00:00Z",
    last_delivery: null,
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

/** An API with these destinations; `answer` may answer a request first. */
function serve(destinations: Destination[], answer: Answer = () => null) {
  fetchMock.mockImplementation((input, init) => {
    const url = new URL(input as string, "http://nt2w.test");
    const method = init?.method ?? "GET";
    const body: unknown = init?.body ? JSON.parse(init.body as string) : null;
    const special = answer(method, url.pathname, body);
    if (special) return Promise.resolve(special);
    const [, , , id, action] = url.pathname.split("/");
    if (method === "GET") {
      return Promise.resolve(
        json(200, { items: destinations, next_cursor: null, can_add: true }),
      );
    }
    if (method === "POST" && id === undefined) {
      const { platform, name } = body as Destination;
      const added = destination("new", name, { platform });
      destinations.unshift(added);
      return Promise.resolve(json(201, added));
    }
    const index = destinations.findIndex((item) => item.id === id);
    const existing = destinations[index];
    if (existing === undefined) {
      return Promise.resolve(json(404, { code: "not_found" }));
    }
    if (action === "test") {
      return Promise.resolve(
        json(200, {
          sent: true,
          detail: "Test message sent. Check that it arrived where you expect.",
        }),
      );
    }
    if (method === "PATCH") {
      const updated = { ...existing, ...(body as Partial<Destination>) };
      destinations[index] = updated;
      return Promise.resolve(json(200, updated));
    }
    destinations.splice(index, 1);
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
        <NotificationsPage />
      </TimeZoneProvider>
    </QueryClientProvider>,
  );
  return queryClient;
}

function requests(method: string) {
  return fetchMock.mock.calls.filter(
    ([, init]) => (init?.method ?? "GET") === method,
  );
}

function itemWith(text: string): HTMLElement {
  const item = screen.getByText(text).closest("li");
  if (item === null) throw new Error(`"${text}" is not in a list item`);
  return item;
}

/** The text, once it is on the page. */
async function textOf(text: string) {
  await screen.findByText(text);
  return text;
}

function type(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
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

describe("the list of destinations", () => {
  it("says it is loading, never that there is nothing, until the API answers", async () => {
    fetchMock.mockReturnValue(new Promise(() => undefined));
    renderPage();

    const statuses = await screen.findAllByRole("status");
    expect(statuses.map((status) => status.textContent)).toContain(
      "Loading your destinations…",
    );
    expect(screen.queryByText("No destinations yet")).toBeNull();
  });

  it("says what will appear when there is nothing yet", async () => {
    serve([]);
    renderPage();

    expect(await screen.findByText("No destinations yet")).toBeTruthy();
  });

  it("says plainly when the list could not be loaded, and loads it again", async () => {
    serve([destination("1", "Work Slack")]);
    fetchMock.mockResolvedValueOnce(json(500, { code: "internal_error" }));
    renderPage();

    expect(
      await screen.findByText("Your destinations could not be loaded"),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Work Slack")).toBeTruthy();
  });

  it("shows each destination's platform, hint and whether it is on, with long and Chinese names", async () => {
    serve([
      destination("1", "家庭群组", {
        platform: "telegram",
        credential_hint: "Chat -1001234567890, bot token ending …-123",
      }),
      destination(
        "2",
        "The extraordinarily long name of a destination that somebody gave to their work Slack channel",
        { enabled: false },
      ),
    ]);
    renderPage();

    const chinese = itemWith(await textOf("家庭群组"));
    expect(chinese.textContent).toContain(
      "Telegram · Chat -1001234567890, bot token ending …-123",
    );
    expect(chinese.textContent).toContain("On: new summaries are sent here");
    const off = itemWith(
      "The extraordinarily long name of a destination that somebody gave to their work Slack channel",
    );
    expect(off.textContent).toContain("Off: nothing is sent here");
    expect(within(off).getByRole("button", { name: "Turn on" })).toBeTruthy();
  });
});

describe("adding a destination", () => {
  it("puts each hint before its field, and the last field's key submits (WI-037 C6, UX-022)", async () => {
    serve([]);
    renderPage();
    await screen.findByText("No destinations yet");

    for (const label of ["Name (optional)", "Bot token", "Chat ID"]) {
      const input = screen.getByLabelText(label);
      const hint = document.getElementById(`${input.id}-hint`);
      expect(hint).not.toBeNull();
      expect(
        hint!.compareDocumentPosition(input) & Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
    }
    expect(
      screen.getByLabelText("Name (optional)").getAttribute("enterkeyhint"),
    ).toBe("next");
    expect(
      screen.getByLabelText("Bot token").getAttribute("enterkeyhint"),
    ).toBe("next");
    expect(screen.getByLabelText("Chat ID").getAttribute("enterkeyhint")).toBe(
      "go",
    );

    fireEvent.click(screen.getByLabelText("Slack"));
    expect(
      screen.getByLabelText("Webhook URL").getAttribute("enterkeyhint"),
    ).toBe("go");
    expect(
      screen.getByText(
        /It starts with https:\/\/hooks\.slack\.com\/services\//,
      ),
    ).toBeTruthy();
  });

  it("asks for the chosen platform's fields only, and sends only those", async () => {
    serve([]);
    renderPage();
    await screen.findByText("No destinations yet");

    expect(screen.getByLabelText("Bot token")).toBeTruthy();
    expect(screen.getByLabelText("Chat ID")).toBeTruthy();
    type("Bot token", "123456789:AAExampleExampleExampleExample_-123");
    fireEvent.click(screen.getByLabelText("Slack"));
    expect(screen.queryByLabelText("Bot token")).toBeNull();
    type("Webhook URL", SLACK_URL);
    fireEvent.click(screen.getByRole("button", { name: "Add destination" }));

    await waitFor(() => expect(requests("POST")).toHaveLength(1));
    const sent = JSON.parse(
      requests("POST")[0]?.[1]?.body as string,
    ) as unknown;
    expect(sent).toEqual({
      platform: "slack",
      name: "Slack",
      fields: { webhook_url: SLACK_URL },
    });
    expect(
      await screen.findByText(
        "Added Slack. Send it a test message, just below, to check that it arrives.",
      ),
    ).toBeTruthy();
    // The secret leaves the form once it is saved.
    expect(screen.getByLabelText<HTMLInputElement>("Webhook URL").value).toBe(
      "",
    );
  });

  it("asks for a missing field before sending anything", async () => {
    serve([]);
    renderPage();
    await screen.findByText("No destinations yet");

    type("Bot token", "123456789:AAExampleExampleExampleExample_-123");
    fireEvent.click(screen.getByRole("button", { name: "Add destination" }));

    expect(await screen.findByText("Enter the chat id.")).toBeTruthy();
    expect(requests("POST")).toHaveLength(0);
  });

  it("shows the API's reason under its field and keeps what was typed", async () => {
    serve([], (method) =>
      method === "POST"
        ? json(422, {
            code: "validation_failed",
            errors: [
              {
                field: "body.fields.webhook_url",
                message:
                  "Only Slack webhook URLs starting https://hooks.slack.com/services/ are accepted.",
              },
            ],
          })
        : null,
    );
    renderPage();
    await screen.findByText("No destinations yet");

    fireEvent.click(screen.getByLabelText("Slack"));
    type("Webhook URL", "https://evil.example/hook");
    fireEvent.click(screen.getByRole("button", { name: "Add destination" }));

    expect(
      await screen.findByText(
        "Only Slack webhook URLs starting https://hooks.slack.com/services/ are accepted.",
      ),
    ).toBeTruthy();
    expect(screen.getByLabelText<HTMLInputElement>("Webhook URL").value).toBe(
      "https://evil.example/hook",
    );
    expect(
      screen.getByLabelText("Webhook URL").getAttribute("aria-invalid"),
    ).toBe("true");
    expect(document.activeElement).toBe(screen.getByLabelText("Webhook URL"));
  });

  it("says so when the server has no notification key", async () => {
    serve([], (method) =>
      method === "POST"
        ? json(503, {
            code: "notifications_not_configured",
            detail:
              "Notifications are not set up on this server yet. Ask an administrator to set its notification key.",
          })
        : null,
    );
    renderPage();
    await screen.findByText("No destinations yet");

    fireEvent.click(screen.getByLabelText("Slack"));
    type("Webhook URL", SLACK_URL);
    fireEvent.click(screen.getByRole("button", { name: "Add destination" }));

    expect((await screen.findByRole("alert")).textContent).toContain(
      "Notifications are not set up on this server yet.",
    );
  });
});

describe("a destination's actions", () => {
  it("shows a test message's success in the row", async () => {
    serve([destination("1", "Work Slack")]);
    renderPage();

    const row = itemWith(await textOf("Work Slack"));
    fireEvent.click(
      within(row).getByRole("button", { name: "Send test message" }),
    );

    expect((await within(row).findByRole("status")).textContent).toContain(
      "Test message sent. Check that it arrived where you expect.",
    );
  });

  it("shows the platform's refusal in the row, as an alert", async () => {
    serve([destination("1", "Work Slack")], (_, path) =>
      path.endsWith("/test")
        ? json(200, {
            sent: false,
            detail: "Slack refused the message (HTTP 404): “no_service”",
          })
        : null,
    );
    renderPage();

    const row = itemWith(await textOf("Work Slack"));
    fireEvent.click(
      within(row).getByRole("button", { name: "Send test message" }),
    );

    await waitFor(() =>
      expect(within(row).getByRole("alert").textContent).toContain(
        "The test message was not sent. Slack refused the message (HTTP 404): “no_service”",
      ),
    );
  });

  it("says when too many test messages were sent", async () => {
    serve([destination("1", "Work Slack")], (_, path) =>
      path.endsWith("/test")
        ? json(
            429,
            {
              code: "too_many_tests",
              detail:
                "You have sent many test messages in the last hour. Try again in 12 minutes.",
            },
            { "retry-after": "700" },
          )
        : null,
    );
    renderPage();

    const row = itemWith(await textOf("Work Slack"));
    fireEvent.click(
      within(row).getByRole("button", { name: "Send test message" }),
    );

    await waitFor(() =>
      expect(within(row).getByRole("alert").textContent).toContain(
        "Try again in 12 minutes.",
      ),
    );
  });

  it("turns a destination off and on again", async () => {
    serve([destination("1", "Work Slack")]);
    renderPage();

    const row = itemWith(await textOf("Work Slack"));
    fireEvent.click(within(row).getByRole("button", { name: "Turn off" }));
    expect(
      await screen.findByText(
        "Turned off Work Slack. Nothing is sent there until you turn it on.",
      ),
    ).toBeTruthy();
    await waitFor(() =>
      expect(itemWith("Work Slack").textContent).toContain(
        "Off: nothing is sent here",
      ),
    );
    fireEvent.click(
      within(itemWith("Work Slack")).getByRole("button", { name: "Turn on" }),
    );
    await waitFor(() =>
      expect(itemWith("Work Slack").textContent).toContain(
        "On: new summaries are sent here",
      ),
    );
  });

  it("asks once before removing, offers turning off, and keeps it when asked", async () => {
    serve([destination("1", "Work Slack"), destination("2", "Family chat")]);
    renderPage();

    const row = itemWith(await textOf("Work Slack"));
    fireEvent.click(within(row).getByRole("button", { name: "Remove" }));
    const question = within(row).getByRole("group", {
      name: "Remove Work Slack?",
    });
    expect(document.activeElement).toBe(
      within(question).getByRole("button", { name: "Keep destination" }),
    );
    expect(
      within(question).getByRole("button", { name: "Turn off instead" }),
    ).toBeTruthy();
    fireEvent.click(
      within(question).getByRole("button", { name: "Keep destination" }),
    );
    expect(within(row).queryByRole("group")).toBeNull();
    expect(requests("DELETE")).toHaveLength(0);

    fireEvent.click(within(row).getByRole("button", { name: "Remove" }));
    fireEvent.click(
      within(row).getByRole("button", { name: "Remove destination" }),
    );

    expect(await screen.findByText("Removed Work Slack.")).toBeTruthy();
    await waitFor(() => expect(screen.queryByText("Work Slack")).toBeNull());
    expect(screen.getByText("Family chat")).toBeTruthy();
  });
});

describe("the credential hint (WI-037 C7, UX-102)", () => {
  it("keeps the ellipsis and the last characters on one line", async () => {
    serve([destination("1", "Team")]);
    renderPage();

    const item = itemWith(await textOf("Team"));
    const ending = within(item).getByText("…uvwx");
    expect(ending.className).toContain("whitespace-nowrap");
    expect(ending.parentElement?.textContent).toBe(
      "Slack · Webhook ending …uvwx",
    );
  });
});

describe("each destination's latest summary (WI-022 C8, UX-017)", () => {
  it("says when the last summary was sent, in the user's time zone", async () => {
    serve([
      destination("1", "Team", {
        last_delivery: {
          sent: true,
          at: "2026-12-07T12:00:00Z",
          reason: null,
          video: null,
        },
      }),
    ]);
    renderPage();

    const item = itemWith(await textOf("Team"));
    expect(
      within(item).getByText(
        "On: new summaries are sent here. Last one sent Mon 7 Dec, 20:00.",
      ),
    ).toBeTruthy();
  });

  it("says that the last summary was not sent, and the platform's reason", async () => {
    serve([
      destination("1", "Team", {
        last_delivery: {
          sent: false,
          at: "2026-12-07T12:00:00Z",
          reason: "Slack refused the message (HTTP 404): “no_service”.",
          video: null,
        },
      }),
    ]);
    renderPage();

    const item = itemWith(await textOf("Team"));
    expect(
      within(item).getByText(
        "The latest summary was not sent: NT2W gave up Mon 7 Dec, 20:00. Slack refused the message (HTTP 404): “no_service”.",
      ),
    ).toBeTruthy();
  });

  it("names the video whose summary was not sent, with a link to its page (WI-037 C1, UX-073)", async () => {
    serve([
      destination("1", "Team", {
        last_delivery: {
          sent: false,
          at: "2026-12-07T12:00:00Z",
          reason: "Slack refused the message (HTTP 404): “no_service”.",
          video: { youtube_video_id: "abcDEF12345", title: "新加坡的人工智能" },
        },
      }),
    ]);
    renderPage();

    const item = itemWith(await textOf("Team"));
    // The title is a link inside the line, so the line's whole text is compared.
    const failure = within(item).getByText(
      (_, element) =>
        element?.tagName === "P" &&
        element.textContent ===
          "The summary of 新加坡的人工智能 was not sent: NT2W gave up Mon 7 Dec, 20:00. Slack refused the message (HTTP 404): “no_service”.",
    );
    expect(failure).toBeTruthy();
    const link = within(item).getByRole("link", { name: "新加坡的人工智能" });
    expect(link.getAttribute("href")).toBe("/videos/abcDEF12345");
    expect(link.getAttribute("lang")).toBe("");
  });

  it("shows a hostile or missing title as plain text (WI-037 C1)", async () => {
    serve([
      destination("1", "Team", {
        last_delivery: {
          sent: false,
          at: "2026-12-07T12:00:00Z",
          reason: "x",
          video: {
            youtube_video_id: "abcDEF12345",
            title: "<img src=x onerror=alert(1)>",
          },
        },
      }),
      destination("2", "Other", {
        last_delivery: {
          sent: false,
          at: "2026-12-07T12:00:00Z",
          reason: "x",
          video: { youtube_video_id: "zzzDEF12345", title: null },
        },
      }),
    ]);
    renderPage();

    const item = itemWith(await textOf("Team"));
    expect(
      within(item).getByRole("link", { name: "<img src=x onerror=alert(1)>" }),
    ).toBeTruthy();
    expect(item.querySelector("img")).toBeNull();
    const other = itemWith(await textOf("Other"));
    expect(
      within(other).getByRole("link", { name: "Untitled video" }),
    ).toBeTruthy();
  });

  it("says when nothing has been sent yet", async () => {
    serve([destination("1", "Team")]);
    renderPage();

    const item = itemWith(await textOf("Team"));
    expect(
      within(item).getByText("On: new summaries are sent here. None sent yet."),
    ).toBeTruthy();
  });
});

describe("a test message after a failed summary (WI-037 C3, UX-071)", () => {
  const failed = () =>
    destination("1", "Team", {
      last_delivery: {
        sent: false,
        at: "2026-12-07T12:00:00Z",
        reason: "Slack refused the message (HTTP 404): “no_service”.",
        video: null,
      },
    });
  const failureLine = (row: HTMLElement) =>
    within(row).getByText((_, element) =>
      Boolean(
        element?.tagName === "P" &&
        element.textContent?.includes("latest summary was not sent"),
      ),
    );
  const WENT_THROUGH =
    "A test message went through, so new summaries should arrive. Before that, the latest summary was not sent";

  it("turns the failure line grey and says so when the test works, until the page is loaded again", async () => {
    serve([failed()]);
    renderPage();

    const row = itemWith(await textOf("Team"));
    expect(failureLine(row).className).toContain("text-destructive");
    fireEvent.click(
      within(row).getByRole("button", { name: "Send test message" }),
    );

    await waitFor(() =>
      expect(failureLine(row).textContent).toMatch(
        new RegExp(`^${WENT_THROUGH}`),
      ),
    );
    expect(failureLine(row).className).not.toContain("text-destructive");
    expect(failureLine(row).className).toContain("text-muted-foreground");

    // Nothing is stored: loaded again, the row shows the real delivery.
    cleanup();
    renderPage();
    const reloaded = itemWith(await textOf("Team"));
    expect(failureLine(reloaded).textContent).not.toContain(WENT_THROUGH);
    expect(failureLine(reloaded).className).toContain("text-destructive");
  });

  it("turns the line red again when a summary fails after the test", async () => {
    serve([failed()]);
    const queryClient = renderPage();

    const row = itemWith(await textOf("Team"));
    fireEvent.click(
      within(row).getByRole("button", { name: "Send test message" }),
    );
    await waitFor(() =>
      expect(failureLine(row).textContent).toMatch(
        new RegExp(`^${WENT_THROUGH}`),
      ),
    );

    // The test was sent on 10 December (the faked clock); this failure is later.
    serve([
      {
        ...failed(),
        last_delivery: {
          sent: false,
          at: "2026-12-11T12:00:00Z",
          reason: "Slack refused the message (HTTP 404): “no_service”.",
          video: null,
        },
      },
    ]);
    await queryClient.invalidateQueries();

    await waitFor(() =>
      expect(failureLine(row).textContent).toContain("Fri 11 Dec"),
    );
    expect(failureLine(row).textContent).not.toContain(WENT_THROUGH);
    expect(failureLine(row).className).toContain("text-destructive");
  });

  it("says a turned-off destination must be turned on before summaries arrive", async () => {
    serve([{ ...failed(), enabled: false }]);
    renderPage();

    const row = itemWith(await textOf("Team"));
    fireEvent.click(
      within(row).getByRole("button", { name: "Send test message" }),
    );

    await waitFor(() =>
      expect(failureLine(row).textContent).toContain(
        "A test message went through; turn it on to have new summaries sent here. Before that,",
      ),
    );
    expect(failureLine(row).textContent).not.toContain(WENT_THROUGH);
  });

  it("leaves the failure line red when the test fails too", async () => {
    serve([failed()], (_, path) =>
      path.endsWith("/test")
        ? json(200, { sent: false, detail: "Slack refused it again." })
        : null,
    );
    renderPage();

    const row = itemWith(await textOf("Team"));
    fireEvent.click(
      within(row).getByRole("button", { name: "Send test message" }),
    );

    await waitFor(() =>
      expect(within(row).getByRole("alert").textContent).toContain(
        "Slack refused it again.",
      ),
    );
    expect(failureLine(row).textContent).not.toContain(WENT_THROUGH);
    expect(failureLine(row).className).toContain("text-destructive");
  });
});

describe("a server with no notification key (WI-037 C4, UX-018)", () => {
  const keyless = (items: Destination[]) => (method: string) =>
    method === "GET"
      ? json(200, { items, next_cursor: null, can_add: false })
      : null;
  const NOT_SET_UP =
    "Notifications are not set up on this server yet, so destinations cannot be added or tested. Ask an administrator to set its notification key.";

  it("says so in place of the form, and still lists the destinations", async () => {
    serve([], keyless([destination("1", "Team")]));
    renderPage();

    expect(await screen.findByText(NOT_SET_UP)).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: "Add destination" }),
    ).toBeNull();
    expect(screen.getByText("Team")).toBeTruthy();
  });

  it("does not point to a form that is not there when the list is empty", async () => {
    serve([], keyless([]));
    renderPage();

    expect(await screen.findByText(NOT_SET_UP)).toBeTruthy();
    expect(await screen.findByText("No destinations yet")).toBeTruthy();
    expect(screen.queryByText(/Add one above/)).toBeNull();
  });

  it("WI-039 C8 (UX-103): says on each row that nothing can be sent there, and offers no test", async () => {
    serve(
      [],
      keyless([
        destination("1", "Team"),
        destination("2", "Old", { enabled: false }),
      ]),
    );
    renderPage();

    await screen.findByText("Team");
    const team = itemWith("Team");
    expect(team.textContent).toContain(
      "On, but nothing can be sent until notifications are set up on this server.",
    );
    expect(team.textContent).not.toContain("new summaries are sent here");
    const old = itemWith("Old");
    expect(old.textContent).toContain("Off: nothing is sent here.");
    expect(
      screen.queryByRole("button", { name: "Send test message" }),
    ).toBeNull();
    expect(within(team).getByRole("button", { name: "Turn off" })).toBeTruthy();
    expect(within(team).getByRole("button", { name: "Remove" })).toBeTruthy();
  });

  it("WI-039 C8: turning a destination on does not promise what cannot be sent", async () => {
    serve([], (method) =>
      method === "GET"
        ? json(200, {
            items: [destination("2", "Old", { enabled: false })],
            next_cursor: null,
            can_add: false,
          })
        : json(200, destination("2", "Old", { enabled: true })),
    );
    renderPage();
    await screen.findByText("Old");

    fireEvent.click(screen.getByRole("button", { name: "Turn on" }));

    expect(
      await screen.findByText(
        "Turned on Old. Nothing can be sent there until notifications are set up on this server.",
      ),
    ).toBeTruthy();
  });

  it("shows the form when destinations can be added", async () => {
    serve([]);
    renderPage();

    expect(await screen.findByText("No destinations yet")).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Add destination" }),
    ).toBeTruthy();
    expect(screen.queryByText(NOT_SET_UP)).toBeNull();
  });
});
