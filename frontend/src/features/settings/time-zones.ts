// How the time zone list is shown: the tz database's names, grouped by their
// area ("Asia"), each labelled by its place ("Singapore", "Buenos Aires
// (Argentina)"), so that typing a city's first letters finds it.

export interface TimeZoneGroup {
  area: string;
  zones: { name: string; label: string }[];
}

/** "Asia/Singapore" → "Singapore"; "America/Argentina/Buenos_Aires" → "Buenos Aires (Argentina)". */
export function placeLabel(name: string): string {
  const [, ...regions] = name.replaceAll("_", " ").split("/");
  const city = regions.pop();
  if (city === undefined) return name;
  return regions.length > 0 ? `${city} (${regions.join(", ")})` : city;
}

/** The zones by area, areas and places in alphabetical order; a name with no area (UTC) is its own group. */
export function groupTimeZones(names: string[]): TimeZoneGroup[] {
  const groups = new Map<string, TimeZoneGroup["zones"]>();
  for (const name of names) {
    const area = name.includes("/")
      ? name.slice(0, name.indexOf("/"))
      : "Other";
    const zones = groups.get(area) ?? [];
    zones.push({ name, label: placeLabel(name) });
    groups.set(area, zones);
  }
  return [...groups.entries()]
    .sort(([first], [second]) => first.localeCompare(second))
    .map(([area, zones]) => ({
      area,
      zones: zones.sort((first, second) =>
        first.label.localeCompare(second.label),
      ),
    }));
}

/** "GMT+8", "GMT-7" or "GMT": the zone's offset from UTC at `now`. */
export function utcOffset(name: string, now: Date): string {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: name,
    timeZoneName: "shortOffset",
  }).formatToParts(now);
  return parts.find((part) => part.type === "timeZoneName")?.value ?? "";
}
