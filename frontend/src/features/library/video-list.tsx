"use client";

import type {
  UseInfiniteQueryResult,
  InfiniteData,
} from "@tanstack/react-query";
import { TvMinimalPlayIcon } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import type { Video } from "@/features/library/library-api";
import { VideoListItem } from "@/features/library/video-list-item";
import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";
import { ErrorState } from "@/shared/ui/error-state";
import { LoadingState } from "@/shared/ui/loading-state";
import { Spinner } from "@/shared/ui/spinner";
import { useTimeZone } from "@/shared/lib/time-zone";

type VideoPages = UseInfiniteQueryResult<
  InfiniteData<{ items: Video[]; next_cursor: string | null }>
>;

/**
 * A list of videos read a page at a time, in each of its states: loading,
 * failed, empty (`empty`), and the videos with a way to read more, then
 * `end` after the last page. Shared by the Feed and the Videos page.
 */
export function VideoList({
  pages,
  showSummaries,
  empty,
  end,
}: {
  pages: VideoPages;
  showSummaries: boolean;
  empty: ReactNode;
  end: ReactNode;
}) {
  if (pages.isPending) {
    return <LoadingState label="Loading videos…" />;
  }
  if (pages.isError && pages.data === undefined) {
    return (
      <ErrorState
        title="Videos could not be loaded"
        description="Try again; if it keeps failing, N2Watch may be restarting."
        action={
          <Button variant="outline" onClick={() => void pages.refetch()}>
            Try again
          </Button>
        }
      />
    );
  }

  const videos = pages.data.pages.flatMap((page) => page.items);
  if (videos.length === 0) return empty;
  // Read once per render, so that every item's age is counted from the same moment.
  const now = new Date();
  const timeZone = useTimeZone();

  return (
    <>
      <ol className="divide-y border-y">
        {videos.map((video) => (
          <VideoListItem
            key={video.youtube_video_id}
            video={video}
            now={now}
            timeZone={timeZone}
            showSummary={showSummaries}
          />
        ))}
      </ol>
      {pages.isFetchNextPageError && (
        <p role="alert" className="mt-4 text-sm text-destructive">
          More videos could not be loaded. Try again.
        </p>
      )}
      {pages.hasNextPage ? (
        <Button
          variant="outline"
          size="lg"
          className="mt-4 w-full md:w-auto"
          disabled={pages.isFetchingNextPage}
          onClick={() => void pages.fetchNextPage()}
        >
          {pages.isFetchingNextPage && <Spinner aria-hidden="true" />}
          {pages.isFetchingNextPage
            ? "Loading older videos…"
            : "Show older videos"}
        </Button>
      ) : (
        end
      )}
    </>
  );
}

/** The empty Feed or Videos page of someone who follows no channel, or has paused every one. */
export function NoChannelsYet() {
  return (
    <EmptyState
      icon={<TvMinimalPlayIcon />}
      title="Follow a channel to fill this page"
      description="Summaries of the videos of the YouTube channels you follow appear here. You follow none yet, or every one is paused."
      action={
        <Button asChild size="lg">
          <Link href="/channels">Follow a channel</Link>
        </Button>
      }
    />
  );
}
