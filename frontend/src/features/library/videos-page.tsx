"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { ChevronRightIcon, ListVideoIcon } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";

import {
  fetchVideosPage,
  videosKey,
  type VideosFilter,
} from "@/features/library/library-api";
import { NoChannelsYet, VideoList } from "@/features/library/video-list";
import {
  fetchFollowedChannels,
  followedChannelsKey,
} from "@/shared/api/followed-channels";
import { formatCalendarDate } from "@/shared/lib/formatting";
import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";
import { Input } from "@/shared/ui/input";

/**
 * Every video of the channels the user follows, newest first (spec section
 * 11), optionally of one channel and of some publication dates (WI-038). The
 * choice is in the address (`?channel=UC…&from=2026-11-20&to=2026-11-26`), so
 * that back, reload and a copied link keep it, and a check of past dates can
 * link here.
 */
export function VideosPage() {
  const address = useSearchParams();
  const filter: VideosFilter = {
    channel: address.get("channel"),
    from: calendarDate(address.get("from")),
    to: calendarDate(address.get("to")),
  };
  const { channel } = filter;
  const hasDates = filter.from !== null || filter.to !== null;
  // ISO dates compare as text.
  const datesInWrongOrder =
    filter.from !== null && filter.to !== null && filter.from > filter.to;
  const channels = useQuery({
    queryKey: followedChannelsKey,
    queryFn: fetchFollowedChannels,
  });
  const videos = useInfiniteQuery({
    queryKey: videosKey(filter),
    queryFn: ({ pageParam }) => fetchVideosPage(pageParam, filter),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.next_cursor,
    enabled: !datesInWrongOrder,
  });

  const followed = channels.data ?? [];
  // A channel from the address that is not in the list (paused, or not
  // followed) still shows as chosen; its list is empty.
  const isFollowed = (youtubeChannelId: string) =>
    followed.some((listed) => listed.youtube_channel_id === youtubeChannelId);

  function show(changes: Partial<VideosFilter>) {
    const next = { ...filter, ...changes };
    const query = new URLSearchParams();
    if (next.channel) query.set("channel", next.channel);
    if (next.from) query.set("from", next.from);
    if (next.to) query.set("to", next.to);
    const search = query.toString();
    // Next.js keeps useSearchParams in step with the browser's history.
    window.history.pushState(
      null,
      "",
      search ? `/videos?${search}` : "/videos",
    );
  }

  return (
    <div className="space-y-6">
      {/* The filters stay close together, so that on a phone the list starts high. */}
      <div className="space-y-3">
        <div className="flex flex-col gap-1.5">
          <label htmlFor="channel-filter" className="text-sm font-medium">
            Channel
          </label>
          <select
            id="channel-filter"
            value={channel ?? ""}
            onChange={(event) => show({ channel: event.target.value || null })}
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
        <DatesFilter from={filter.from} to={filter.to} show={show} />
      </div>
      {datesInWrongOrder ? (
        <p role="alert" className="text-sm text-destructive">
          The start date is after the end date. Change one of them to see
          videos.
        </p>
      ) : (
        <VideoList
          pages={videos}
          showSummaries={false}
          empty={
            channel === null && channels.data?.length === 0 ? (
              <NoChannelsYet />
            ) : hasDates ? (
              <EmptyState
                icon={<ListVideoIcon />}
                title="No videos published on these dates"
                description={
                  channel === null
                    ? "None of the videos of the channels you follow were published then."
                    : "None of this channel's videos were published then, or it is paused."
                }
                action={
                  <Button
                    variant="outline"
                    size="lg"
                    onClick={() => show({ from: null, to: null })}
                  >
                    Show all dates
                  </Button>
                }
              />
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
                    onClick={() => show({ channel: null })}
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
      )}
    </div>
  );
}

/** A date from the address, if it is one ("2026-11-20"); anything else is ignored. */
function calendarDate(text: string | null): string | null {
  if (text === null || !/^\d{4}-\d{2}-\d{2}$/.test(text)) return null;
  return Number.isNaN(Date.parse(`${text}T00:00:00Z`)) ? null : text;
}

/** "Published 20 Nov 2026 to 26 Nov 2026", for the dates chosen. */
function chosenDates(from: string | null, to: string | null): string {
  if (from !== null && to !== null) {
    return from === to
      ? `Published on ${formatCalendarDate(from)}`
      : `Published ${formatCalendarDate(from)} to ${formatCalendarDate(to)}`;
  }
  if (from !== null) return `Published on or after ${formatCalendarDate(from)}`;
  return `Published on or before ${formatCalendarDate(to ?? "")}`;
}

/**
 * The publication dates, behind one "Dates" control so that on a phone the
 * list stays near the top; while dates are chosen, one line says which, with
 * the way back to every date beside it.
 */
function DatesFilter({
  from,
  to,
  show,
}: {
  from: string | null;
  to: string | null;
  show: (changes: Partial<VideosFilter>) => void;
}) {
  const hasDates = from !== null || to !== null;
  return (
    <div>
      {hasDates && (
        <p className="flex flex-wrap items-center gap-x-3 text-sm">
          <span>{chosenDates(from, to)}</span>
          <Button
            variant="link"
            className="h-11 px-0"
            onClick={() => show({ from: null, to: null })}
          >
            Show all dates
          </Button>
        </p>
      )}
      <details className="group">
        {/* Laid out as flex, the summary loses its triangle; the chevron replaces it. */}
        <summary className="inline-flex min-h-11 cursor-pointer items-center gap-1 text-sm font-medium underline-offset-4 hover:underline">
          <ChevronRightIcon
            aria-hidden="true"
            className="size-4 group-open:rotate-90 motion-safe:transition-transform"
          />
          {hasDates ? "Change dates" : "Dates"}
        </summary>
        <div className="mt-2 grid gap-3 sm:grid-cols-2 md:w-[40rem]">
          <div className="flex flex-col gap-1.5">
            <label htmlFor="videos-from" className="text-sm font-medium">
              Published from
            </label>
            <Input
              id="videos-from"
              type="date"
              value={from ?? ""}
              max={to ?? undefined}
              onChange={(event) => show({ from: event.target.value || null })}
              className="h-11 md:text-base"
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <label htmlFor="videos-to" className="text-sm font-medium">
              Published until
            </label>
            <Input
              id="videos-to"
              type="date"
              value={to ?? ""}
              min={from ?? undefined}
              onChange={(event) => show({ to: event.target.value || null })}
              className="h-11 md:text-base"
            />
          </div>
        </div>
      </details>
    </div>
  );
}
