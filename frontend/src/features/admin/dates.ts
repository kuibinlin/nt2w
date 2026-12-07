// Formatted in UTC, so that the server and the browser write the same date;
// per-user time zones arrive with the Settings page (roadmap M4, slice 2).
const dateFormat = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

/** "8 Dec 2026", from an ISO timestamp. */
export function formatDate(timestamp: string): string {
  return dateFormat.format(new Date(timestamp));
}
