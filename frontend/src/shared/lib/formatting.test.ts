import { describe, expect, it } from "vitest";

import {
  contentLang,
  formatCalendarDate,
  formatDate,
  formatDuration,
  formatMoment,
  formatTimestamp,
  localDate,
  publishedLabel,
} from "@/shared/lib/formatting";

const SINGAPORE = "Asia/Singapore";

// WI-018 C6: times, dates and languages as the pages write them.

describe("formatTimestamp", () => {
  it.each([
    [0, "00:00"],
    [999, "00:00"],
    [154_400, "02:34"],
    [3_599_999, "59:59"],
    [3_723_000, "01:02:03"],
  ])("writes %d ms as %s", (milliseconds, written) => {
    expect(formatTimestamp(milliseconds)).toBe(written);
  });
});

describe("formatDuration", () => {
  it.each([
    [20, "Under 1 min"], // a short
    [30, "1 min"],
    [600, "10 min"],
    [940, "16 min"], // 15:40, to the nearest minute, not down
    [3_570, "1 hr"], // 59:30
    [3_623, "1 hr"],
    [3_720, "1 hr 2 min"],
    [13_620, "3 hr 47 min"], // a recorded livestream
  ])("writes %d s as %s", (seconds, written) => {
    expect(formatDuration(seconds)).toBe(written);
  });
});

describe("contentLang", () => {
  it("marks known languages and leaves an unknown one empty", () => {
    expect(contentLang("zh")).toBe("zh");
    expect(contentLang("en")).toBe("en");
    expect(contentLang(null)).toBe("");
  });
});

describe("publishedLabel", () => {
  const now = new Date("2026-12-08T12:00:00Z");
  const published = (
    published_at: string | null,
    publication_date: string,
  ) => ({ published_at, publication_date });

  it("says how long ago, then the date", () => {
    expect(
      publishedLabel(published("2026-12-08T11:30:00Z", ""), now, SINGAPORE),
    ).toBe("Less than an hour ago");
    expect(
      publishedLabel(published("2026-12-08T09:00:00Z", ""), now, SINGAPORE),
    ).toBe("3 hours ago");
    expect(
      publishedLabel(published("2026-12-07T10:00:00Z", ""), now, SINGAPORE),
    ).toBe("yesterday");
    expect(
      publishedLabel(published("2026-12-04T12:00:00Z", ""), now, SINGAPORE),
    ).toBe("4 days ago");
    expect(
      publishedLabel(published("2026-11-20T12:00:00Z", ""), now, SINGAPORE),
    ).toMatch(/20 Nov 2026/);
  });

  it("gives a video known only by its date that date, whatever the time zone", () => {
    for (const timeZone of [SINGAPORE, "Pacific/Pago_Pago"]) {
      expect(publishedLabel(published(null, "2026-12-05"), now, timeZone)).toBe(
        "5 Dec 2026",
      );
    }
  });

  // WI-021 C7: an older video's date is its date in the user's time zone.
  it("dates an older video in the user's time zone", () => {
    const lateEvening = published("2026-11-20T20:00:00Z", "2026-11-20");
    expect(publishedLabel(lateEvening, now, "America/Los_Angeles")).toBe(
      "20 Nov 2026",
    );
    expect(publishedLabel(lateEvening, now, SINGAPORE)).toBe("21 Nov 2026");
  });
});

// WI-021 C7: the dates and moments every page writes, in the user's time zone.

describe("formatDate and formatMoment", () => {
  const moment = "2026-12-07T20:30:00Z";
  const now = new Date("2026-12-10T00:00:00Z");

  it("write a moment in the time zone given", () => {
    expect(formatDate(moment, SINGAPORE)).toBe("8 Dec 2026");
    expect(formatDate(moment, "Europe/London")).toBe("7 Dec 2026");
    expect(formatMoment(moment, SINGAPORE, now)).toBe("Tue 8 Dec, 04:30");
    expect(formatMoment(moment, "Europe/London", now)).toBe("Mon 7 Dec, 20:30");
  });

  it("adds the year to a moment from another year (WI-037 C5, UX-074)", () => {
    expect(formatMoment("2025-12-08T04:00:00Z", SINGAPORE, now)).toBe(
      "Mon 8 Dec 2025, 12:00",
    );
    expect(formatMoment("2027-01-05T04:00:00Z", SINGAPORE, now)).toBe(
      "Tue 5 Jan 2027, 12:00",
    );
  });

  it("decides the year in the user's time zone (WI-037 C5)", () => {
    // An hour after 20:00 on New Year's Eve in London: in Singapore both are
    // already in 2027, though in UTC both are still in 2026.
    const newYearsEve = "2026-12-31T20:00:00Z";
    const anHourLater = new Date("2026-12-31T21:00:00Z");
    expect(formatMoment(newYearsEve, SINGAPORE, anHourLater)).toBe(
      "Fri 1 Jan, 04:00",
    );
    expect(formatMoment(newYearsEve, "Europe/London", anHourLater)).toBe(
      "Thu 31 Dec, 20:00",
    );
    expect(
      formatMoment(
        newYearsEve,
        "Europe/London",
        new Date("2027-01-01T01:00:00Z"),
      ),
    ).toBe("Thu 31 Dec 2026, 20:00");
  });

  it("writes a calendar date as it is", () => {
    expect(formatCalendarDate("2026-12-05")).toBe("5 Dec 2026");
  });
});

describe("localDate", () => {
  const now = new Date("2026-12-07T20:30:00Z");

  it("is today's date in the time zone given, or days before it", () => {
    expect(localDate(SINGAPORE, 0, now)).toBe("2026-12-08");
    expect(localDate("Europe/London", 0, now)).toBe("2026-12-07");
    expect(localDate(SINGAPORE, 1, now)).toBe("2026-12-07");
    expect(localDate(SINGAPORE, 8, now)).toBe("2026-11-30");
  });
});
