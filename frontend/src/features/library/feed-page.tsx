"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { CircleCheckIcon, InboxIcon } from "lucide-react";
import Link from "next/link";

import { feedKey, fetchFeedPage } from "@/features/library/library-api";
import { VideoList } from "@/features/library/video-list";
import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";

/**
 * The Feed (spec section 11, design brief T1): the last seven days of videos
 * from the channels the user follows, newest first, each with the start of
 * its summary. It ends, and says so.
 */
export function FeedPage() {
  const feed = useInfiniteQuery({
    queryKey: feedKey,
    queryFn: ({ pageParam }) => fetchFeedPage(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.next_cursor,
  });

  return (
    <VideoList
      pages={feed}
      showSummaries
      empty={
        <EmptyState
          icon={<InboxIcon />}
          title="Nothing new this week"
          description="Summaries of videos published in the last seven days by the channels you follow appear here. Older videos are under All videos."
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <Button asChild size="lg">
                <Link href="/videos">See all videos</Link>
              </Button>
              <Button asChild size="lg" variant="outline">
                <Link href="/channels">Follow a channel</Link>
              </Button>
            </div>
          }
        />
      }
      end={
        <section
          aria-labelledby="caught-up"
          className="mt-8 flex flex-col items-center gap-2 text-center"
        >
          <CircleCheckIcon
            aria-hidden="true"
            className="size-6 text-muted-foreground"
          />
          <h2 id="caught-up" className="font-semibold">
            You are caught up
          </h2>
          <p className="text-sm text-muted-foreground">
            That is everything from the last seven days.{" "}
            <Link
              href="/videos"
              className="font-medium text-foreground underline underline-offset-4"
            >
              Older videos are under All videos
            </Link>
            .
          </p>
        </section>
      }
    />
  );
}
