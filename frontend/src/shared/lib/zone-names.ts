// How a time zone is named to a person: by its place and its offset from UTC
// ("Singapore (GMT+8)"), not by the tz database's name ("Asia/Singapore"),
// which only the Settings hint shows, to tell two zones apart.

/** "Asia/Singapore" → "Singapore"; "America/Argentina/Buenos_Aires" → "Buenos Aires, Argentina". */
export function placeLabel(name: string): string {
  const [, ...regions] = name.replaceAll("_", " ").split("/");
  const city = regions.pop();
  if (city === undefined) return name;
  return [city, ...regions].join(", ");
}

/** "GMT+8", "GMT-7" or "GMT+0" (some browsers say "GMT"): the zone's offset from UTC at `now`. */
export function utcOffset(name: string, now: Date): string {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: name,
    timeZoneName: "shortOffset",
  }).formatToParts(now);
  return parts.find((part) => part.type === "timeZoneName")?.value ?? "";
}

/** "Singapore (GMT+8)", or "UTC", which is its own offset. */
export function zoneLabel(name: string, now: Date): string {
  if (name === "UTC") return name;
  return `${placeLabel(name)} (${utcOffset(name, now)})`;
}
