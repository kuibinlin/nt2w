import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { RegistrationForm } from "@/features/accounts/registration-form";

// WI-010 C6, C10: asking for an account, from the person's side.

const fetchMock = vi.fn<typeof fetch>();

function problem(status: number, body: object) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/problem+json" },
  });
}

function fillIn(username: string) {
  fireEvent.change(screen.getByLabelText("Username"), {
    target: { value: username },
  });
  fireEvent.change(screen.getByLabelText("Email"), {
    target: { value: `${username}@example.org` },
  });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: "a passphrase of my own" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Request an account" }));
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

describe("RegistrationForm", () => {
  it("says the request waits for an administrator once it is sent", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
    render(<RegistrationForm />);

    fillIn("dave");

    expect((await screen.findByRole("status")).textContent).toContain(
      "An administrator will look at it",
    );
  });

  it("checks the username before sending anything", async () => {
    render(<RegistrationForm />);

    fillIn("x");

    expect(
      await screen.findByText(/^Use 3 to 32 letters, digits/),
    ).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("passes on the API's words when the name is taken", async () => {
    fetchMock.mockResolvedValue(
      problem(409, {
        code: "account_taken",
        detail: "Another account already has that username.",
      }),
    );
    render(<RegistrationForm />);

    fillIn("alice");

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Another account already has that username.",
    );
  });

  it("says when requests have just been closed", async () => {
    fetchMock.mockResolvedValue(problem(404, { code: "not_found" }));
    render(<RegistrationForm />);

    fillIn("dave");

    expect((await screen.findByRole("alert")).textContent).toContain(
      "have just been closed",
    );
  });
});
