import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";

import {
  PAGE_PATH_HEADER,
  SESSION_COOKIE,
} from "@/features/accounts/sign-in-path";

import { apiAddressFor, proxy } from "./proxy";

const api = new URL("http://api:8000");

function forward(path: string): URL {
  return apiAddressFor(new URL(path, "http://127.0.0.1:3000"), api);
}

describe("apiAddressFor", () => {
  it("strips /api and keeps the query", () => {
    expect(forward("/api/health?verbose=1").href).toBe(
      "http://api:8000/health?verbose=1",
    );
  });

  it("maps /api itself to the API's root", () => {
    expect(forward("/api").href).toBe("http://api:8000/");
  });

  // A path that the URL parser could read as another host must stay a path on the API.
  it.each([
    "/api//169.254.169.254/latest/meta-data",
    "/api/\\evil.example/x",
    "/api/\t/evil.example/x",
    "/api/%2F%2Fevil.example/x",
  ])("never leaves the API's host for %j", (path) => {
    const target = forward(path);

    expect(target.protocol).toBe("http:");
    expect(target.host).toBe("api:8000");
  });
});

describe("proxy", () => {
  it("sends a page asked for without a session cookie to the Login page", () => {
    const request = new NextRequest("http://127.0.0.1:3000/videos/abc?t=42");

    const location = new URL(proxy(request).headers.get("location") ?? "");

    // Next.js writes 127.0.0.1 as localhost here, and makes the address
    // relative to the request before it reaches the browser.
    expect(`${location.pathname}${location.search}`).toBe(
      "/login?next=%2Fvideos%2Fabc%3Ft%3D42",
    );
  });

  it.each(["/login?next=%2F", "/register"])(
    "lets %s through without a session cookie",
    (path) => {
      const request = new NextRequest(`http://127.0.0.1:3000${path}`);

      expect(proxy(request).headers.get("location")).toBeNull();
    },
  );

  // Only those exact pages: a page below them is not public.
  it.each(["/register/x", "/registered", "/change-password", "/admin"])(
    "sends %s without a session cookie to the Login page",
    (path) => {
      const request = new NextRequest(`http://127.0.0.1:3000${path}`);

      const location = new URL(proxy(request).headers.get("location") ?? "");

      expect(location.pathname).toBe("/login");
    },
  );

  it("tells a page which address was asked for, replacing any value the browser sent", () => {
    const request = new NextRequest("http://127.0.0.1:3000/videos/abc?t=42", {
      headers: {
        [PAGE_PATH_HEADER]: "//evil.example",
        cookie: `${SESSION_COOKIE}=any`,
      },
    });

    const response = proxy(request);

    // How Next.js passes changed request headers on to the page.
    expect(
      response.headers.get(`x-middleware-request-${PAGE_PATH_HEADER}`),
    ).toBe("/videos/abc?t=42");
  });
});
