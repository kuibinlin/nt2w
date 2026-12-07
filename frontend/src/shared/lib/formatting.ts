// How times, dates and languages of videos are written on the pages (the
// library's and search's).
// Dates are in the browser's time zone until users choose theirs (M4 slice 2).

/**
 * The `lang` of a summary or transcript in this language (`en` or `zh`), or
 * "" when it is not known, so that Chinese gets Chinese glyphs.
 */
export function contentLang(language: string | null): string {
  return language ?? "";
}

/** A moment in a video: "02:34", or "01:02:03" past the first hour (FR-10). */
export function formatTimestamp(milliseconds: number): string {
  const totalSeconds = Math.floor(milliseconds / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  const parts = hours > 0 ? [hours, minutes, seconds] : [minutes, seconds];
  return parts.map((part) => String(part).padStart(2, "0")).join(":");
}

/** "42 min" or "1 h 5 min"; "Under a minute" for shorter. */
export function formatDuration(totalSeconds: number): string {
  const minutes = Math.floor(totalSeconds / 60);
  if (minutes === 0) return "Under a minute";
  const hours = Math.floor(minutes / 60);
  return hours > 0 ? `${hours} h ${minutes % 60} min` : `${minutes} min`;
}

const dateFormat = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
});
// A date without a time is a calendar date: written as it is, in no time zone.
const calendarDateFormat = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
const relativeFormat = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

const HOUR_MS = 60 * 60 * 1000;
const DAY_MS = 24 * HOUR_MS;

/**
 * When a video was published, as a person scans for it: "3 hours ago",
 * "yesterday", "4 days ago", then the date. A video YouTube gave only a date
 * for shows that date, since its time is not known (ADR-0011).
 */
export function publishedLabel(
  video: { published_at: string | null; publication_date: string },
  now: Date,
): string {
  if (video.published_at === null) {
    return calendarDateFormat.format(new Date(video.publication_date));
  }
  const published = new Date(video.published_at);
  const ageMs = now.getTime() - published.getTime();
  if (ageMs < HOUR_MS) return "Less than an hour ago";
  if (ageMs < DAY_MS) {
    return relativeFormat.format(-Math.floor(ageMs / HOUR_MS), "hour");
  }
  if (ageMs < 7 * DAY_MS) {
    return relativeFormat.format(-Math.floor(ageMs / DAY_MS), "day");
  }
  return dateFormat.format(published);
}
