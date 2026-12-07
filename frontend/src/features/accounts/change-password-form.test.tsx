import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ChangePasswordForm } from "@/features/accounts/change-password-form";

// WI-010 C5, C10: changing one's password, from the person's side.

const router = { replace: vi.fn(), refresh: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const fetchMock = vi.fn<typeof fetch>();
const NEW_PASSWORD = "a passphrase of my own";

function problem(status: number, body: object) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/problem+json" },
  });
}

function fillIn(current: string, next: string, repeated = next) {
  fireEvent.change(screen.getByLabelText(/^(Current|Temporary) password$/), {
    target: { value: current },
  });
  fireEvent.change(screen.getByLabelText("New password"), {
    target: { value: next },
  });
  fireEvent.change(screen.getByLabelText("New password again"), {
    target: { value: repeated },
  });
  fireEvent.click(screen.getByRole("button", { name: "Change password" }));
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
  router.replace.mockReset();
  router.refresh.mockReset();
});

describe("ChangePasswordForm", () => {
  it("checks the new password before sending anything", async () => {
    render(<ChangePasswordForm forced={false} next="/" />);

    fillIn("the current one", "short", "different");

    expect(await screen.findByText("Use at least 12 characters.")).toBeTruthy();
    expect(screen.getByText("The two new passwords differ.")).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("goes on to the page asked for once a forced change is done", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
    render(<ChangePasswordForm forced next="/videos/abc" />);

    fillIn("temporary-password", NEW_PASSWORD);

    await waitFor(() => {
      expect(router.replace).toHaveBeenCalledWith("/videos/abc");
    });
    const [address, request] = fetchMock.mock.calls[0] ?? [];
    expect(address).toBe("/api/auth/password");
    expect(JSON.parse(request?.body as string)).toEqual({
      current_password: "temporary-password",
      new_password: NEW_PASSWORD,
    });
  });

  it("says a chosen change worked, and that other devices are signed out", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
    render(<ChangePasswordForm forced={false} next="/" />);

    fillIn("the current one", NEW_PASSWORD);

    expect((await screen.findByRole("status")).textContent).toContain(
      "signed out on your other devices",
    );
    expect(router.replace).not.toHaveBeenCalled();
  });

  it("marks a wrong current password on its field", async () => {
    fetchMock.mockResolvedValue(
      problem(403, { code: "wrong_password", detail: "…" }),
    );
    render(<ChangePasswordForm forced={false} next="/" />);

    fillIn("not it at all", NEW_PASSWORD);

    expect(
      await screen.findByText("This is not your current password."),
    ).toBeTruthy();
    expect(
      screen.getByLabelText("Current password").getAttribute("aria-invalid"),
    ).toBe("true");
  });

  it("says how long to wait after too many wrong passwords", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ code: "too_many_attempts" }), {
        status: 429,
        headers: { "retry-after": "600" },
      }),
    );
    render(<ChangePasswordForm forced={false} next="/" />);

    fillIn("not it at all", NEW_PASSWORD);

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Too many wrong passwords. Try again in 10 minutes.",
    );
  });
});
