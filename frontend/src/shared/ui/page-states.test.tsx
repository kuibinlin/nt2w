import Link from "next/link";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { EmptyState } from "@/shared/ui/empty-state";
import { ErrorState } from "@/shared/ui/error-state";
import { LoadingState } from "@/shared/ui/loading-state";

// WI-004 C5: each shared state says what it must, and is announced when it should be.

describe("LoadingState", () => {
  it("says what is loading, once, as a status", () => {
    render(<LoadingState label="Loading summaries…" />);

    expect(screen.getByRole("status").textContent).toBe("Loading summaries…");
  });
});

describe("EmptyState", () => {
  it("says what will appear and offers the action that fills it", () => {
    render(
      <EmptyState
        icon={<svg />}
        title="Nothing to read yet"
        description="Summaries of new videos will appear here."
        action={<Link href="/channels">Follow a channel</Link>}
      />,
    );

    expect(
      screen.getByRole("heading", { level: 2, name: "Nothing to read yet" }),
    ).toBeTruthy();
    expect(
      screen.getByText("Summaries of new videos will appear here."),
    ).toBeTruthy();
    expect(
      screen
        .getByRole("link", { name: "Follow a channel" })
        .getAttribute("href"),
    ).toBe("/channels");
  });

  it("is not announced as a status or an alert", () => {
    render(
      <EmptyState
        icon={<svg />}
        title="Nothing here"
        description="Things will appear here."
        action={<button type="button">Add one</button>}
      />,
    );

    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("ErrorState", () => {
  it("is an alert that says what went wrong and what to do", () => {
    render(
      <ErrorState
        title="This page could not be shown"
        description="Try again. If it keeps happening, tell an administrator."
        action={<button type="button">Try again</button>}
      />,
    );

    const alert = screen.getByRole("alert");
    expect(alert.textContent).toContain("This page could not be shown");
    expect(alert.textContent).toContain("tell an administrator");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});
