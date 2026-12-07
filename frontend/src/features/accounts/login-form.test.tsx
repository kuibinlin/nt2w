import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LoginForm } from "@/features/accounts/login-form";

// WI-006 C12: the Login page's form, from the person's side.

const router = { replace: vi.fn(), refresh: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const fetchMock = vi.fn<typeof fetch>();

function problem(status: number, body: object, headers: HeadersInit = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/problem+json", ...headers },
  });
}

function fillIn(username: string, password: string) {
  fireEvent.change(screen.getByLabelText("Username"), {
    target: { value: username },
  });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: password },
  });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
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

describe("LoginForm", () => {
  it("asks for both fields before sending anything", async () => {
    render(<LoginForm next="/" />);

    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("Enter your username.")).toBeTruthy();
    expect(screen.getByText("Enter your password.")).toBeTruthy();
    expect(screen.getByLabelText("Username").getAttribute("aria-invalid")).toBe(
      "true",
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("signs in and returns to the page the person came from", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
    render(<LoginForm next="/videos/abc" />);

    fillIn("owner", "correct horse battery staple");

    await waitFor(() => {
      expect(router.replace).toHaveBeenCalledWith("/videos/abc");
    });
    const [address, request] = fetchMock.mock.calls[0] ?? [];
    expect(address).toBe("/api/auth/login");
    expect(JSON.parse(request?.body as string)).toEqual({
      username: "owner",
      password: "correct horse battery staple",
    });
  });

  it("says the username or password is wrong without saying which", async () => {
    fetchMock.mockResolvedValue(
      problem(401, {
        code: "invalid_credentials",
        detail: "The username or password is incorrect.",
      }),
    );
    render(<LoginForm next="/" />);

    fillIn("owner", "wrong");

    expect((await screen.findByRole("alert")).textContent).toBe(
      "The username or password is incorrect.",
    );
    expect(router.replace).not.toHaveBeenCalled();
  });

  it("says how long to wait after too many attempts", async () => {
    fetchMock.mockResolvedValue(
      problem(
        429,
        { code: "too_many_attempts", detail: "Too many failed attempts." },
        { "retry-after": "600" },
      ),
    );
    render(<LoginForm next="/" />);

    fillIn("owner", "wrong");

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Too many failed attempts. Try again in 10 minutes.",
    );
  });

  it("gives a reference to quote when the server fails", async () => {
    fetchMock.mockResolvedValue(
      problem(500, {
        code: "internal_error",
        detail: "Something went wrong.",
        request_id: "abc123",
      }),
    );
    render(<LoginForm next="/" />);

    fillIn("owner", "whatever");

    expect((await screen.findByRole("alert")).textContent).toContain(
      "give an administrator the reference abc123",
    );
  });

  it("says when N2Watch cannot be reached", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    render(<LoginForm next="/" />);

    fillIn("owner", "whatever");

    expect((await screen.findByRole("alert")).textContent).toContain(
      "could not be reached",
    );
  });
});
