import { apiRequest } from "@/shared/api/request";
import type { components } from "@/shared/api/schema";

export type Video = components["schemas"]["VideoResponse"];
export type VideoDetails = components["schemas"]["VideoDetails"];
export type Transcript = components["schemas"]["TranscriptResponse"];
export type Segment = components["schemas"]["SegmentResponse"];
export type ProcessingState = components["schemas"]["ProcessingState"];
type VideoList = components["schemas"]["VideoList"];
type SubscriptionList = components["schemas"]["SubscriptionList"];

/** Videos shown a page at a time on the Feed and Videos pages. */
const PAGE_SIZE = 20;

export const feedKey = ["feed"] as const;

export function videosKey(channel: string | null) {
  return ["videos", channel] as const;
}

export function videoKey(videoId: string) {
  return ["video", videoId] as const;
}

export function transcriptKey(videoId: string) {
  return ["video", videoId, "transcript"] as const;
}

export const followedChannelsKey = ["subscriptions", "for filter"] as const;

function pageQuery(cursor: string | null, channel: string | null = null) {
  const query = new URLSearchParams({ limit: String(PAGE_SIZE) });
  if (cursor) query.set("cursor", cursor);
  if (channel) query.set("channel", channel);
  return query.toString();
}

export function fetchFeedPage(cursor: string | null) {
  return apiRequest<VideoList>("GET", `/feed?${pageQuery(cursor)}`);
}

export function fetchVideosPage(cursor: string | null, channel: string | null) {
  return apiRequest<VideoList>("GET", `/videos?${pageQuery(cursor, channel)}`);
}

export function fetchVideo(videoId: string) {
  return apiRequest<VideoDetails>(
    "GET",
    `/videos/${encodeURIComponent(videoId)}`,
  );
}

export function fetchTranscript(videoId: string) {
  return apiRequest<Transcript>(
    "GET",
    `/videos/${encodeURIComponent(videoId)}/transcript`,
  );
}

/**
 * The channels the user follows and has not paused, for the Videos page's
 * filter and to tell an empty library from one with nothing new: every page
 * of the subscriptions, read in turn.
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

/** Whether the video's transcript is stored, so that it can be read. */
export function hasTranscript(state: ProcessingState) {
  return state === "summarising" || state === "ready";
}

/** A channel's name, or its ID until the name is known. */
export function channelName(video: Video) {
  return video.channel.name ?? video.channel.youtube_channel_id;
}
