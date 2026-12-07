import { describe, expect, it } from "vitest";

import {
  changePasswordPathFor,
  safeNextPath,
  signInPathFor,
} from "@/features/accounts/sign-in-path";

// WI-006 C12: after signing in, a person returns only to a page of this site.

describe("safeNextPath", () => {
  it.each(["/", "/videos/abc?t=42", "/search?q=%E4%BD%A0%E5%A5%BD"])(
    "keeps the path %s",
    (path) => {
      expect(safeNextPath(path)).toBe(path);
    },
  );

  it.each([
    null,
    undefined,
    "",
    "videos",
    "https://evil.example/",
    "//evil.example/",
    "/\\evil.example/",
    "/videos\n/x",
    "/\tfoo",
    "/..//evil.example",
    "/.//evil.example",
    "/%2e%2e//evil.example",
  ])("sends %j to the feed instead", (next) => {
    expect(safeNextPath(next)).toBe("/");
  });

  it("keeps an encoded backslash as part of a path on this site", () => {
    expect(safeNextPath("/%5Cevil.example")).toBe("/%5Cevil.example");
  });
});

describe("signInPathFor", () => {
  it("carries the page in the address, and leaves the feed out", () => {
    expect(signInPathFor("/videos/abc?t=42")).toBe(
      "/login?next=%2Fvideos%2Fabc%3Ft%3D42",
    );
    expect(signInPathFor("/")).toBe("/login");
  });
});

describe("changePasswordPathFor", () => {
  it("carries the page in the address, and never another site", () => {
    expect(changePasswordPathFor("/admin")).toBe(
      "/change-password?next=%2Fadmin",
    );
    expect(changePasswordPathFor("//evil.example/")).toBe("/change-password");
  });
});
