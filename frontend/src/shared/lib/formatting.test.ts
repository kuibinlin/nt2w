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
    [30, "Under a minute"],
    [600, "10 min"],
    [3_900, "1 h 5 min"],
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
    expect(publishedLabel(published(null, "2026-12-05"), now, SINGAPORE)).toBe(
      "5 Dec 2026",
    );
  });
});
