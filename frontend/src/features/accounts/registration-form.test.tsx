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

    const sent = (await screen.findByRole("status")).textContent;
    expect(sent).toContain("an administrator will look at it");
    // UX-111: the same answer comes when an account already has the username
    // or email, so it says that nothing waits for approval then.
    expect(sent).toContain(
      "If no account here already uses this username or email address",
    );
    expect(sent).toContain(
      "If you already have an account, sign in with that one.",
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

  it("says plainly that no email will follow", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
    render(<RegistrationForm />);

    fillIn("dave");

    expect((await screen.findByRole("status")).textContent).toContain(
      "No email will tell you",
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

  it("WI-032 C2: puts the cursor on the field the API refused, so that its error is read out", async () => {
    fetchMock.mockResolvedValue(
      problem(422, {
        code: "validation_failed",
        errors: [
          { field: "body.username", message: "This username is taken." },
        ],
      }),
    );
    render(<RegistrationForm />);

    fillIn("dave");

    expect(await screen.findByText("This username is taken.")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByLabelText("Username"));
  });

  it("WI-029 C12: shows the API's calm message after too many requests from one network", async () => {
    const detail =
      "Too many requests for an account from your network just now. Try again in 45 minutes.";
    fetchMock.mockResolvedValue(
      problem(429, { code: "too_many_requests", detail }),
    );
    render(<RegistrationForm />);

    fillIn("dave");

    expect((await screen.findByRole("alert")).textContent).toBe(detail);
  });
});
