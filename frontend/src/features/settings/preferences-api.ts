import { ApiError, apiRequest } from "@/shared/api/request";
import {
  failureMessage as problemMessage,
  UNREACHABLE,
} from "@/shared/api/problem";
import type { components } from "@/shared/api/schema";

export type Preferences = components["schemas"]["PreferencesResponse"];
export type PreferencesChange = components["schemas"]["PreferencesUpdate"];

/** The query key of the signed-in user's settings. */
export const preferencesKey = ["preferences"] as const;

export function fetchPreferences() {
  return apiRequest<Preferences>("GET", "/preferences");
}

export function savePreferences(change: PreferencesChange) {
  return apiRequest<Preferences>("PUT", "/preferences", change);
}

/** What to tell the person when saving did not work. */
export function failureMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return UNREACHABLE;
  return problemMessage(error.problem, "Saving your settings", new Set());
}
