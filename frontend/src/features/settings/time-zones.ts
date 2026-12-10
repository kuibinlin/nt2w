// How the time zone list is shown: the tz database's names, grouped by their
// area ("Asia"), each labelled by its place and offset ("Shanghai (GMT+8)"),
// so that typing a city's first letters finds it and a person who knows only
// their offset can scan for it.

import { zoneLabel } from "@/shared/lib/zone-names";

export interface TimeZoneGroup {
  area: string;
  zones: { name: string; label: string }[];
}

/** The zones by area, areas and places in alphabetical order; a name with no area (UTC) goes under "Other". */
export function groupTimeZones(names: string[], now: Date): TimeZoneGroup[] {
  const groups = new Map<string, TimeZoneGroup["zones"]>();
  for (const name of names) {
    const area = name.includes("/")
      ? name.slice(0, name.indexOf("/"))
      : "Other";
    const zones = groups.get(area) ?? [];
    zones.push({ name, label: zoneLabel(name, now) });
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
