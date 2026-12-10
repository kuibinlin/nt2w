import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CreateAccountForm } from "@/features/admin/create-account-form";

// WI-032 C2: the administrator's new-account form, after the API refuses it.

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const fetchMock = vi.fn<typeof fetch>();

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

describe("CreateAccountForm", () => {
  it("puts the cursor on the first field the API refused, so that its error is read out", async () => {
    fetchMock.mockResolvedValue(
      new Response(
        JSON.stringify({
          code: "validation_failed",
          errors: [
            { field: "body.username", message: "This username is taken." },
            { field: "body.email", message: "This email is taken." },
          ],
        }),
        {
          status: 422,
          headers: { "content-type": "application/problem+json" },
        },
      ),
    );
    render(<CreateAccountForm />);

    fireEvent.change(screen.getByLabelText("Username"), {
      target: { value: "dave" },
    });
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "dave@example.org" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByText("This username is taken.")).toBeTruthy();
    expect(screen.getByText("This email is taken.")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByLabelText("Username"));
  });
});
