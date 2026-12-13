import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Account } from "@/features/admin/accounts";
import { WaitingAccounts } from "@/features/admin/waiting-accounts";
import { TimeZoneProvider } from "@/shared/lib/time-zone";

// WI-039 C7 (UX-101): a decided account keeps its place in the waiting list.

const refresh = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

const fetchMock = vi.fn<typeof fetch>();

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
  refresh.mockReset();
});

function waiting(username: string, createdAt: string): Account {
  return {
    id: `id-${username}`,
    username,
    email: `${username}@example.org`,
    role: "user",
    status: "pending",
    must_change_password: false,
    created_at: createdAt,
    last_login_at: null,
  };
}

const ANNE = waiting("anne", "2026-12-01T09:00:00Z");
const BEN = waiting("ben", "2026-12-02T09:00:00Z");
const CARA = waiting("cara", "2026-12-03T09:00:00Z");

function renderList(accounts: Account[]) {
  return render(
    <TimeZoneProvider timeZone="Asia/Singapore">
      <WaitingAccounts accounts={accounts} />
    </TimeZoneProvider>,
  );
}

function answerOk() {
  fetchMock.mockResolvedValueOnce(
    new Response(JSON.stringify({}), {
      status: 200,
      headers: { "content-type": "application/json" },
    }),
  );
}

function row(username: string): HTMLElement {
  const item = screen.getByText(username, { exact: true }).closest("li");
  if (item === null) throw new Error(`${username} is not in a list item`);
  return item;
}

describe("deciding a waiting account (WI-039 C7, UX-101)", () => {
  it("leaves an approved account in its place, saying so where its buttons were, with the focus", async () => {
    answerOk();
    const { rerender } = renderList([ANNE, BEN, CARA]);

    fireEvent.click(screen.getByRole("button", { name: "Approve ben" }));

    const outcome = await screen.findByText(
      "Approved ben: they can sign in now.",
    );
    // The focus moves in an Effect, just after the sentence appears.
    await waitFor(() => expect(document.activeElement).toBe(outcome));
    expect(within(row("ben")).queryByRole("button")).toBeNull();
    expect(refresh).toHaveBeenCalledOnce();
    // The refreshed page no longer lists ben; the row stays where it was.
    rerender(
      <TimeZoneProvider timeZone="Asia/Singapore">
        <WaitingAccounts accounts={[ANNE, CARA]} />
      </TimeZoneProvider>,
    );
    expect(
      screen
        .getAllByRole("listitem")
        .map((item) => within(item).getByText(/^(anne|ben|cara)$/).textContent),
    ).toEqual(["anne", "ben", "cara"]);
    expect(row("ben").textContent).toContain(
      "Approved ben: they can sign in now.",
    );
    expect(
      within(row("cara")).getByRole("button", { name: "Approve cara" }),
    ).toBeTruthy();
  });

  it("says a rejection in the row too", async () => {
    answerOk();
    renderList([ANNE]);

    fireEvent.click(screen.getByRole("button", { name: "Reject anne" }));

    expect(
      await screen.findByText(
        "Rejected anne. Approve after all from their Actions below.",
      ),
    ).toBeTruthy();
    expect(screen.queryByText(/No one is waiting/)).toBeNull();
  });

  it("keeps the buttons, and says why, when the API refuses", async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          code: "invalid_state",
          detail: "This account is no longer waiting.",
        }),
        {
          status: 409,
          headers: { "content-type": "application/problem+json" },
        },
      ),
    );
    renderList([ANNE]);

    fireEvent.click(screen.getByRole("button", { name: "Approve anne" }));

    expect((await screen.findByRole("alert")).textContent).toBe(
      "This account is no longer waiting.",
    );
    expect(screen.getByRole("button", { name: "Approve anne" })).toBeTruthy();
    expect(refresh).not.toHaveBeenCalled();
  });

  it("says no one is waiting when the list is empty", () => {
    renderList([]);

    expect(
      screen.getByText(
        "No one is waiting. Requests for an account appear here.",
      ),
    ).toBeTruthy();
  });
});
