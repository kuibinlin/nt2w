"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { ChevronRightIcon, ListVideoIcon } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";

import {
  fetchVideosPage,
  videosKey,
  type VideosFilter,
} from "@/features/library/library-api";
import { useSummariesShown } from "@/features/library/show-summaries";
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
  const showSummaries = useSummariesShown();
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
          showSummaries={showSummaries}
          empty={
            <NoVideos
              channel={channel}
              hasDates={hasDates}
              followsNone={channels.data?.length === 0}
              show={show}
            />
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

// The API's bounds: YouTube has no older videos, and later dates are no dates.
const EARLIEST_DATE = "2005-01-01";
const LATEST_DATE = "9000-01-01";

/**
 * A date the API takes ("2026-11-20"), or null for anything else: from the
 * address, so ignored; or a date half typed on a keyboard ("0002-11-20"),
 * so not applied yet.
 */
function calendarDate(text: string | null): string | null {
  if (text === null || !/^\d{4}-\d{2}-\d{2}$/.test(text)) return null;
  if (text < EARLIEST_DATE || text > LATEST_DATE) return null;
  // A day the calendar does not have, such as 30 February, would roll over.
  const day = new Date(`${text}T00:00:00Z`);
  if (Number.isNaN(day.getTime())) return null;
  return day.toISOString().slice(0, 10) === text ? text : null;
}

/** What an empty list means, for the channel and dates chosen, and the way out. */
function NoVideos({
  channel,
  hasDates,
  followsNone,
  show,
}: {
  channel: string | null;
  hasDates: boolean;
  followsNone: boolean;
  show: (changes: Partial<VideosFilter>) => void;
}) {
  if (channel === null && followsNone) return <NoChannelsYet />;
  if (hasDates) {
    return (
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
    );
  }
  if (channel === null) {
    return (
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
    );
  }
  return (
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
  );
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
        <div className="mt-2 grid gap-3 sm:grid-cols-2">
          <DateField
            id="videos-from"
            label="Published from"
            chosen={from}
            min={EARLIEST_DATE}
            max={to ?? LATEST_DATE}
            choose={(date) => show({ from: date })}
          />
          <DateField
            id="videos-to"
            label="Published until"
            chosen={to}
            min={from ?? EARLIEST_DATE}
            max={LATEST_DATE}
            choose={(date) => show({ to: date })}
          />
        </div>
      </details>
    </div>
  );
}

/**
 * One date field. What is typed is kept as a draft and chosen only once it is
 * a whole date: typed on a keyboard, a year passes through 0002, 0020 and 0202
 * on its way to 2026. The draft starts again whenever the chosen date changes
 * elsewhere (Back, or "Show all dates").
 */
function DateField({
  id,
  label,
  chosen,
  min,
  max,
  choose,
}: {
  id: string;
  label: string;
  chosen: string | null;
  min: string;
  max: string;
  choose: (date: string | null) => void;
}) {
  const [draft, setDraft] = useState(chosen ?? "");
  const [draftFor, setDraftFor] = useState(chosen);
  if (chosen !== draftFor) {
    setDraftFor(chosen);
    setDraft(chosen ?? "");
  }
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <Input
        id={id}
        type="date"
        value={draft}
        min={min}
        max={max}
        onChange={(event) => {
          const typed = event.target.value;
          setDraft(typed);
          if (typed === "") choose(null);
          else if (calendarDate(typed) !== null) choose(typed);
        }}
        className="h-11 md:text-base"
      />
    </div>
  );
}
