"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { ListVideoIcon } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";

import { fetchVideosPage, videosKey } from "@/features/library/library-api";
import { NoChannelsYet, VideoList } from "@/features/library/video-list";
import {
  fetchFollowedChannels,
  followedChannelsKey,
} from "@/shared/api/followed-channels";
import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";

/**
 * Every video of the channels the user follows, newest first (spec section
 * 11), optionally of one channel. The channel is in the address
 * (`?channel=UC…`), so that back, reload and a copied link keep it.
 */
export function VideosPage() {
  const channel = useSearchParams().get("channel");
  const channels = useQuery({
    queryKey: followedChannelsKey,
    queryFn: fetchFollowedChannels,
  });
  const videos = useInfiniteQuery({
    queryKey: videosKey(channel),
    queryFn: ({ pageParam }) => fetchVideosPage(pageParam, channel),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.next_cursor,
  });

  const followed = channels.data ?? [];
  // A channel from the address that is not in the list (paused, or not
  // followed) still shows as chosen; its list is empty.
  const isFollowed = (youtubeChannelId: string) =>
    followed.some((listed) => listed.youtube_channel_id === youtubeChannelId);

  function chooseChannel(chosen: string) {
    const address = chosen
      ? `/videos?channel=${encodeURIComponent(chosen)}`
      : "/videos";
    // Next.js keeps useSearchParams in step with the browser's history.
    window.history.pushState(null, "", address);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-1.5">
        <label htmlFor="channel-filter" className="text-sm font-medium">
          Channel
        </label>
        <select
          id="channel-filter"
          value={channel ?? ""}
          onChange={(event) => chooseChannel(event.target.value)}
          className="h-11 w-full rounded-md border border-input bg-background px-3 text-base md:w-80 dark:bg-input/30"
        >
          <option value="">All channels you follow</option>
          {followed.map(({ youtube_channel_id, name }) => (
            <option key={youtube_channel_id} value={youtube_channel_id}>
              {name ?? youtube_channel_id}
            </option>
          ))}
          {channel !== null && !isFollowed(channel) && (
            <option value={channel}>{channel}</option>
          )}
        </select>
      </div>
      <VideoList
        pages={videos}
        showSummaries={false}
        empty={
          channel === null && channels.data?.length === 0 ? (
            <NoChannelsYet />
          ) : channel === null ? (
            <EmptyState
              icon={<ListVideoIcon />}
              title="No videos yet"
              description="Videos of the channels you follow appear here once their channels have been checked."
              action={
                <Button asChild size="lg" variant="outline">
                  <Link href="/channels">See your channels</Link>
                </Button>
              }
            />
          ) : (
            <EmptyState
              icon={<ListVideoIcon />}
              title="No videos from this channel"
              description="Its videos appear here once it has been checked, while you follow it and it is not paused."
              action={
                <Button
                  variant="outline"
                  size="lg"
                  onClick={() => chooseChannel("")}
                >
                  Show all channels
                </Button>
              }
            />
          )
        }
        end={
          <p className="mt-6 text-center text-sm text-muted-foreground">
            That is every video.
          </p>
        }
      />
    </div>
  );
}
