import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import ErrorPage from "@/app/(signed-in)/error";

// WI-004: the route error page, a failure case built from the shared error state.

describe("ErrorPage", () => {
  it("says what happened, gives the server's reference, and tries again", () => {
    const retry = vi.fn();
    const error = Object.assign(new Error("hidden in production"), {
      digest: "3141592653",
    });
    render(<ErrorPage error={error} retry={retry} />);

    const alert = screen.getByRole("alert");
    expect(alert.textContent).toContain("N2Watch could not show this page");
    expect(alert.textContent).toContain("quote the reference 3141592653");
    expect(alert.textContent).not.toContain("hidden in production");

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalledOnce();
  });

  it("asks what the user was doing when the error has no reference", () => {
    render(
      <ErrorPage error={new Error("raised in the browser")} retry={vi.fn()} />,
    );

    expect(screen.getByRole("alert").textContent).toContain(
      "say what you were doing and when",
    );
  });
});
