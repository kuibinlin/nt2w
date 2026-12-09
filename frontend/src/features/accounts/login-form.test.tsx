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
    // The username stays; the password is cleared, ready to type again.
    expect(screen.getByLabelText<HTMLInputElement>("Username").value).toBe(
      "owner",
    );
    const password = screen.getByLabelText<HTMLInputElement>("Password");
    await waitFor(() => {
      expect(document.activeElement).toBe(password);
    });
    expect(password.value).toBe("");
  });

  it("says an account is not active in the API's words", async () => {
    fetchMock.mockResolvedValue(
      problem(403, {
        code: "account_not_active",
        detail: "This account is not active. Ask an administrator.",
      }),
    );
    render(<LoginForm next="/" />);

    fillIn("owner", "correct horse battery staple");

    expect((await screen.findByRole("alert")).textContent).toBe(
      "This account is not active. Ask an administrator.",
    );
  });

  it("shows that it is signing in, and cannot be sent twice meanwhile", async () => {
    let answer: (response: Response) => void = () => undefined;
    fetchMock.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve;
      }),
    );
    render(<LoginForm next="/" />);

    fillIn("owner", "correct horse battery staple");

    const button = await screen.findByRole("button", { name: "Signing in…" });
    expect(button.hasAttribute("disabled")).toBe(true);
    answer(new Response(null, { status: 204 }));
    await waitFor(() => {
      expect(router.replace).toHaveBeenCalledWith("/");
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("can show the password while it is typed", () => {
    render(<LoginForm next="/" />);
    const toggle = screen.getByRole("button", { name: "Show password" });

    fireEvent.click(toggle);

    expect(screen.getByLabelText("Password").getAttribute("type")).toBe("text");
    expect(toggle.getAttribute("aria-pressed")).toBe("true");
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

  it("WI-029 C12: shows the API's calm message after too many sign-ins from one network", async () => {
    const detail =
      "Too many sign-in attempts from your network just now. Try again in 4 minutes.";
    fetchMock.mockResolvedValue(
      problem(
        429,
        { code: "too_many_requests", detail },
        { "retry-after": "212" },
      ),
    );
    render(<LoginForm next="/" />);

    fillIn("owner", "correct horse battery staple");

    expect((await screen.findByRole("alert")).textContent).toBe(detail);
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

  it("says when NT2W cannot be reached", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    render(<LoginForm next="/" />);

    fillIn("owner", "whatever");

    expect((await screen.findByRole("alert")).textContent).toContain(
      "could not be reached",
    );
  });
});
