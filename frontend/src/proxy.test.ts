import { describe, expect, it } from "vitest";

import { apiAddressFor } from "./proxy";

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
