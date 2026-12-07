import { ApiError, apiRequest } from "@/shared/api/request";
import {
  failureMessage as problemMessage,
  UNREACHABLE,
} from "@/shared/api/problem";
import type { components } from "@/shared/api/schema";

export type Schedule = components["schemas"]["ScheduleResponse"];
export type SyncRequest = components["schemas"]["SyncRequestResponse"];
export type AcceptedSyncRequest = components["schemas"]["AcceptedSyncRequest"];
export type SyncRun = components["schemas"]["SyncRunResponse"];
export type Progress = components["schemas"]["Progress"];
type SyncRequestList = components["schemas"]["SyncRequestList"];
type SubscriptionList = components["schemas"]["SubscriptionList"];
type ProblemCode = components["schemas"]["ProblemCode"];

/** The query keys of the signed-in user's schedule, checks and channels. */
export const scheduleKey = ["schedule"] as const;
export const syncRequestsKey = ["sync-requests"] as const;
export const channelChoicesKey = ["schedule", "channel-choices"] as const;

export function fetchSchedule() {
  return apiRequest<Schedule>("GET", "/schedule");
}

export interface ScheduleChange {
  check_times: string[];
  interval_minutes: number | null;
  enabled: boolean;
}

export function saveSchedule(change: ScheduleChange) {
  return apiRequest<Schedule>("PUT", "/schedule", change);
}

export function fetchSyncRequestPage(cursor: string | null) {
  const query = cursor ? `?cursor=${encodeURIComponent(cursor)}` : "";
  return apiRequest<SyncRequestList>("GET", `/sync-requests${query}`);
}

export interface SyncRequestAsked {
  from_date: string;
  to_date: string;
  subscription_id: string | null;
}

export function requestSync(asked: SyncRequestAsked) {
  return apiRequest<AcceptedSyncRequest>("POST", "/sync-requests", asked);
}

export interface ChannelChoice {
  subscriptionId: string;
  label: string;
}

/**
 * The channels a check can be asked for: every channel the user follows and
 * has not paused, by name. All pages, since they fill one list to choose from.
 */
export async function fetchChannelChoices(): Promise<ChannelChoice[]> {
  const choices: ChannelChoice[] = [];
  let cursor: string | null = null;
  do {
    const query: string = cursor ? `&cursor=${encodeURIComponent(cursor)}` : "";
    const page: SubscriptionList = await apiRequest<SubscriptionList>(
      "GET",
      `/subscriptions?limit=100${query}`,
    );
    for (const subscription of page.items) {
      if (!subscription.enabled) continue;
      choices.push({
        subscriptionId: subscription.id,
        label:
          subscription.channel.name ?? subscription.channel.youtube_channel_id,
      });
    }
    cursor = page.next_cursor;
  } while (cursor !== null);
  return choices.sort((first, second) =>
    first.label.localeCompare(second.label),
  );
}

/** Whether a check is still going: the list keeps itself up to date until none is. */
export function isUnfinished(status: Progress) {
  return status === "pending" || status === "running";
}

/** The local date in the user's time zone, as YYYY-MM-DD, `daysAgo` days before now. */
export function localDate(timezone: string, daysAgo = 0, now = new Date()) {
  // en-CA writes dates as YYYY-MM-DD.
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: timezone }).format(
    now,
  );
  const date = new Date(`${today}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() - daysAgo);
  return date.toISOString().slice(0, 10);
}

/** "5 Dec 2026", for a YYYY-MM-DD date as it is, in no time zone. */
export function formatDate(isoDate: string) {
  return new Intl.DateTimeFormat("en-GB", {
    dateStyle: "medium",
    timeZone: "UTC",
  }).format(new Date(`${isoDate}T00:00:00Z`));
}

/** "Mon 7 Dec, 20:00", for a moment, in the user's time zone. */
export function formatMoment(moment: string, timezone: string) {
  return new Intl.DateTimeFormat("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: timezone,
  }).format(new Date(moment));
}

// The API's own wording for these is written for people (WI-019).
const explainedCodes = new Set<ProblemCode>([
  "subscription_paused",
  "no_channels_to_check",
  "too_many_syncs",
  "validation_failed",
  "not_found",
]);

/** What to tell the person when saving the schedule or asking for a check did not work. */
export function failureMessage(error: unknown, attempted: string): string {
  if (!(error instanceof ApiError)) return UNREACHABLE;
  return problemMessage(error.problem, attempted, explainedCodes);
}
