import { ApiError, apiRequest } from "@/shared/api/request";
import type { components } from "@/shared/api/schema";

export type Subscription = components["schemas"]["SubscriptionResponse"];
type SubscriptionList = components["schemas"]["SubscriptionList"];
type ProblemCode = components["schemas"]["ProblemCode"];

/** The query key of the signed-in user's subscriptions, read page by page. */
export const subscriptionsKey = ["subscriptions"] as const;

export function fetchSubscriptionPage(cursor: string | null) {
  const query = cursor ? `?cursor=${encodeURIComponent(cursor)}` : "";
  return apiRequest<SubscriptionList>("GET", `/subscriptions${query}`);
}

export function followChannel(channel: string) {
  return apiRequest<Subscription>("POST", "/subscriptions", { channel });
}

export function setSubscriptionEnabled(id: string, enabled: boolean) {
  return apiRequest<Subscription>("PATCH", `/subscriptions/${id}`, {
    enabled,
  });
}

export function restartFailedFirstSync(id: string) {
  return apiRequest<Subscription>("POST", `/subscriptions/${id}/first-sync`);
}

export function removeSubscription(id: string) {
  return apiRequest<undefined>("DELETE", `/subscriptions/${id}`);
}

/** What to call a channel: its name, or its ID until the name is known. */
export function channelLabel(subscription: Subscription) {
  return subscription.channel.name ?? subscription.channel.youtube_channel_id;
}

// The API's own wording for these is written for people.
const explainedCodes = new Set<ProblemCode>([
  "invalid_channel_link",
  "channel_not_found",
  "youtube_unavailable",
  "already_subscribed",
  "channel_limit_reached",
  "too_many_follows",
]);

/** What to tell the person when following, pausing, removing or a restart did not work. */
export function failureMessage(error: unknown, attempted: string): string {
  if (!(error instanceof ApiError)) {
    return "NT2W could not be reached. Check your connection and try again.";
  }
  const { code, detail, request_id } = error.problem;
  if (code && explainedCodes.has(code) && detail) return detail;
  const reference = request_id
    ? ` If it keeps failing, give an administrator the reference ${request_id}.`
    : "";
  return `${attempted} did not work. Try again.${reference}`;
}
