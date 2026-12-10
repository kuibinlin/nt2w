import { apiRequest } from "@/shared/api/request";
import type { components } from "@/shared/api/schema";

export type UnreferencedChannel = components["schemas"]["UnreferencedChannel"];
type UnreferencedChannelList = components["schemas"]["UnreferencedChannelList"];

/** The query key of the channels no one follows (WI-029). */
export const unreferencedChannelsKey = ["admin", "unreferenced-channels"];

export async function fetchUnreferencedChannels() {
  const list = await apiRequest<UnreferencedChannelList>(
    "GET",
    "/admin/unreferenced-channels",
  );
  return list.channels;
}

/** Delete a channel no one follows, with everything that hangs off it (ADR-0019). */
export function purgeChannel(id: string) {
  return apiRequest<undefined>("DELETE", `/admin/unreferenced-channels/${id}`);
}

/** What to call a channel: its name, or its ID until the name is known. */
export function channelLabel(channel: UnreferencedChannel) {
  return channel.name ?? channel.youtube_channel_id;
}

/** "1 video", "12 videos". */
export function videoCount(count: number) {
  return `${count} video${count === 1 ? "" : "s"}`;
}
