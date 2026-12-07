import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SiteNavigation } from "@/features/shell/site-navigation";

// WI-004 C1. The Account menu's items are checked in a real browser
// (e2e/shell.spec.ts): Radix menus need layout that jsdom does not have.

let pathname = "/";
vi.mock("next/navigation", () => ({
  usePathname: () => pathname,
  useRouter: () => ({ replace: vi.fn(), refresh: vi.fn() }),
}));

const user = { username: "owner", role: "admin" } as const;

function mainNavigation() {
  return within(screen.getByRole("navigation", { name: "Main" }));
}

describe("SiteNavigation", () => {
  beforeEach(() => {
    pathname = "/";
  });

  it("offers Feed, Search, Channels and Account, in that order", () => {
    render(<SiteNavigation user={user} />);

    const items = mainNavigation()
      .getAllByRole("listitem")
      .map((item) => item.textContent);
    expect(items).toEqual(["Feed", "Search", "Channels", "Account"]);
    expect(
      mainNavigation()
        .getByRole("link", { name: "Search" })
        .getAttribute("href"),
    ).toBe("/search");
    expect(
      mainNavigation()
        .getByRole("button", { name: "Account" })
        .getAttribute("aria-haspopup"),
    ).toBe("menu");
  });

  it("marks the feed as the current page at /", () => {
    render(<SiteNavigation user={user} />);

    const current = mainNavigation()
      .getAllByRole("link")
      .filter((link) => link.getAttribute("aria-current") === "page");
    expect(current.map((link) => link.textContent)).toEqual(["Feed"]);
  });

  it("marks a section as current on the pages below it", () => {
    pathname = "/channels/UC123";
    render(<SiteNavigation user={user} />);

    expect(
      mainNavigation()
        .getByRole("link", { name: "Channels" })
        .getAttribute("aria-current"),
    ).toBe("page");
    expect(
      mainNavigation()
        .getByRole("link", { name: "Feed" })
        .getAttribute("aria-current"),
    ).toBeNull();
  });

  it("marks the Account menu as the current section on an account page", () => {
    pathname = "/schedule";
    render(<SiteNavigation user={user} />);

    expect(
      mainNavigation()
        .getByRole("button", { name: "Account" })
        .getAttribute("aria-current"),
    ).toBe("true");
    const currentLinks = mainNavigation()
      .getAllByRole("link")
      .filter((link) => link.hasAttribute("aria-current"));
    expect(currentLinks).toEqual([]);
  });
});
