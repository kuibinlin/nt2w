import { apiRequest } from "@/shared/api/request";
import type { components } from "@/shared/api/schema";

type SubscriptionList = components["schemas"]["SubscriptionList"];

export const followedChannelsKey = ["subscriptions", "for filter"] as const;

/**
 * The channels the user follows and has not paused, read from every page of
 * the subscriptions. The Videos and Search pages filter by them; the Feed and
 * Videos pages use them to tell an empty library from one with nothing new.
 */
export async function fetchFollowedChannels() {
  const subscriptions: SubscriptionList["items"] = [];
  let cursor: string | null = null;
  do {
    const query = new URLSearchParams({ limit: "100" });
    if (cursor) query.set("cursor", cursor);
    const page: SubscriptionList = await apiRequest<SubscriptionList>(
      "GET",
      `/subscriptions?${query.toString()}`,
    );
    subscriptions.push(...page.items);
    cursor = page.next_cursor;
  } while (cursor);
  return subscriptions
    .filter((subscription) => subscription.enabled)
    .map((subscription) => subscription.channel);
}
