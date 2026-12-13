import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { LibraryViews } from "@/features/library/library-views";

// UX-108: the Feed and All videos are two views of the same videos, and each
// page links to both, marking the one shown.
describe("LibraryViews", () => {
  it("links to both views and marks the Feed's last seven days on the Feed", () => {
    render(<LibraryViews current="/" />);

    const views = screen.getByRole("navigation", { name: "Which videos" });
    expect(views).toBeTruthy();
    const lastWeek = screen.getByRole("link", { name: "Last 7 days" });
    const all = screen.getByRole("link", { name: "All videos" });
    expect(lastWeek.getAttribute("href")).toBe("/");
    expect(lastWeek.getAttribute("aria-current")).toBe("page");
    expect(all.getAttribute("href")).toBe("/videos");
    expect(all.getAttribute("aria-current")).toBeNull();
  });

  it("marks All videos on its page", () => {
    render(<LibraryViews current="/videos" />);

    expect(
      screen
        .getByRole("link", { name: "All videos" })
        .getAttribute("aria-current"),
    ).toBe("page");
    expect(
      screen
        .getByRole("link", { name: "Last 7 days" })
        .getAttribute("aria-current"),
    ).toBeNull();
  });
});
