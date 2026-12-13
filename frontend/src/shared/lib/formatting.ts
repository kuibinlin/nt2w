// How times, dates and languages are written on the pages. A moment is
// written in the user's time zone (the one they chose on the Settings page,
// from useTimeZone), so that every page, the server and the browser agree on
// its date; a calendar date alone is written as it is.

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

/**
 * A video's length as people scan for it, to the nearest minute, in the words
 * podcast apps use: "16 min" for 15:40, "1 hr 2 min", "2 hr" (never "2 hr 0
 * min"), and "Under 1 min" for a short. Not "15:40", which beside a date or an
 * age reads as a time of day; and not rounded down, which makes it look shorter.
 */
export function formatDuration(totalSeconds: number): string {
  const minutes = Math.round(totalSeconds / 60);
  if (minutes === 0) return "Under 1 min";
  const hours = Math.floor(minutes / 60);
  const minutesPastTheHour = minutes % 60;
  if (hours === 0) return `${minutes} min`;
  if (minutesPastTheHour === 0) return `${hours} hr`;
  return `${hours} hr ${minutesPastTheHour} min`;
}

/** "8 Dec 2026": the date of a moment, in the user's time zone. */
export function formatDate(moment: string | Date, timeZone: string): string {
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone,
  }).format(new Date(moment));
}

/** "5 Dec 2026", for a YYYY-MM-DD calendar date, written as it is, in no time zone. */
export function formatCalendarDate(isoDate: string): string {
  return formatDate(`${isoDate}T00:00:00Z`, "UTC");
}

/**
 * "Mon 7 Dec, 20:00": a moment, in the user's time zone; with its year,
 * "Mon 8 Dec 2025, 12:00", when that is not the year it is now there.
 */
export function formatMoment(
  moment: string,
  timeZone: string,
  now = new Date(),
): string {
  const partsOf = (date: Date) =>
    Object.fromEntries(
      new Intl.DateTimeFormat("en-GB", {
        weekday: "short",
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        hourCycle: "h23",
        timeZone,
      })
        .formatToParts(date)
        .map((part) => [part.type, part.value]),
    );
  // Built from its parts: with a year, en-GB would put a comma after the weekday.
  const { weekday, day, month, year, hour, minute } = partsOf(new Date(moment));
  const shownYear = year === partsOf(now).year ? "" : ` ${year}`;
  return `${weekday} ${day} ${month}${shownYear}, ${hour}:${minute}`;
}

/** Today's date in the user's time zone, `daysAgo` days back, as YYYY-MM-DD. */
export function localDate(timeZone: string, daysAgo = 0, now = new Date()) {
  // en-CA writes dates as YYYY-MM-DD.
  const today = new Intl.DateTimeFormat("en-CA", { timeZone }).format(now);
  const date = new Date(`${today}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() - daysAgo);
  return date.toISOString().slice(0, 10);
}

const relativeFormat = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

const HOUR_MS = 60 * 60 * 1000;
const DAY_MS = 24 * HOUR_MS;

/**
 * When a video was published, as a person scans for it: "3 hours ago",
 * "Yesterday", "4 days ago", then the date. A video YouTube gave only a date
 * for shows that date, since its time is not known (ADR-0011).
 */
export function publishedLabel(
  video: { published_at: string | null; publication_date: string },
  now: Date,
  timeZone: string,
): string {
  if (video.published_at === null) {
    return formatCalendarDate(video.publication_date);
  }
  const published = new Date(video.published_at);
  const ageMs = now.getTime() - published.getTime();
  if (ageMs < HOUR_MS) return "Less than an hour ago";
  if (ageMs < DAY_MS) {
    return relativeFormat.format(-Math.floor(ageMs / HOUR_MS), "hour");
  }
  if (ageMs < 7 * DAY_MS) {
    // "yesterday" stands alone beside the other facts, so it starts with a
    // capital, as "Less than an hour ago" does (UX-109).
    const daysAgo = relativeFormat.format(-Math.floor(ageMs / DAY_MS), "day");
    return daysAgo.charAt(0).toUpperCase() + daysAgo.slice(1);
  }
  return formatDate(published, timeZone);
}
