// WI-001 C7: the web server refuses to start without a usable API address.
import { describe, expect, it } from "vitest";

import { ConfigError, readServerConfig } from "./config";

describe("readServerConfig", () => {
  it("names the variable when the API address is missing", () => {
    expect(() => readServerConfig({})).toThrow(ConfigError);
    expect(() => readServerConfig({})).toThrow(/N2WATCH_API_INTERNAL_URL/);
  });

  it.each(["not an address", "ftp://api:8000", "api:8000"])(
    "rejects %s",
    (value) => {
      expect(() =>
        readServerConfig({ N2WATCH_API_INTERNAL_URL: value }),
      ).toThrow(/N2WATCH_API_INTERNAL_URL/);
    },
  );

  it("accepts an http address", () => {
    const config = readServerConfig({
      N2WATCH_API_INTERNAL_URL: "http://api:8000",
    });

    expect(config.apiInternalUrl.href).toBe("http://api:8000/");
  });
});
