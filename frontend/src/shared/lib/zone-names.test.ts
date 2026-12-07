import { describe, expect, it } from "vitest";

import { placeLabel, utcOffset, zoneLabel } from "@/shared/lib/zone-names";

const WINTER = new Date("2026-01-15T12:00:00Z");
const SUMMER = new Date("2026-07-15T12:00:00Z");

describe("zone names", () => {
  it("names a zone by its place", () => {
    expect(placeLabel("Asia/Singapore")).toBe("Singapore");
    expect(placeLabel("America/Los_Angeles")).toBe("Los Angeles");
    expect(placeLabel("America/Argentina/Buenos_Aires")).toBe(
      "Buenos Aires, Argentina",
    );
    expect(placeLabel("UTC")).toBe("UTC");
  });

  it("gives the offset in force at the moment asked about", () => {
    expect(utcOffset("Europe/London", WINTER)).toMatch(/^GMT(\+0)?$/);
    expect(utcOffset("Europe/London", SUMMER)).toBe("GMT+1");
    expect(utcOffset("America/Los_Angeles", SUMMER)).toBe("GMT-7");
  });

  it("labels a zone by place and offset, and UTC alone", () => {
    expect(zoneLabel("Asia/Shanghai", WINTER)).toBe("Shanghai (GMT+8)");
    expect(zoneLabel("UTC", WINTER)).toBe("UTC");
  });
});
