"use client";

import { useQuery } from "@tanstack/react-query";
import { ExternalLinkIcon } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useLayoutEffect, useRef } from "react";

import {
  contentLang,
  formatDuration,
  publishedLabel,
} from "@/shared/lib/formatting";
import {
  channelName,
  fetchTranscript,
  fetchVideo,
  hasTranscript,
  transcriptKey,
  videoKey,
  type VideoDetails,
} from "@/features/library/library-api";
import { ProcessingNotice } from "@/features/library/processing-state";
import { summaryBlocks } from "@/features/library/summary-text";
import {
  FullTranscript,
  TimestampedTranscript,
} from "@/features/library/transcript-views";
import { ApiError } from "@/shared/api/request";
import { Button } from "@/shared/ui/button";
import { ErrorState } from "@/shared/ui/error-state";
import { LoadingState } from "@/shared/ui/loading-state";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui/tabs";
import { useTimeZone } from "@/shared/lib/time-zone";

// FR-10 names the third tab "Timestamped transcript"; on a phone its second
// word is left to screen readers, so that the three tabs fit 320 px.
const TABS = [
  { value: "summary", label: "Summary", phoneHides: "" },
  { value: "transcript", label: "Full transcript", phoneHides: "" },
  { value: "timestamps", label: "Timestamped", phoneHides: "transcript" },
] as const;
type Tab = (typeof TABS)[number]["value"];

// While the pipeline works on a video, look again now and then, so that the
// page moves on to the transcript and summary without a reload.
const PROCESSING_REFRESH_MS = 30_000;

function isTab(value: string | null): value is Tab {
  return TABS.some((tab) => tab.value === value);
}

/**
 * Video details (spec section 11, FR-10, design brief T5): the summary, the
 * readable transcript and the timestamped transcript, in tabs whose choice is
 * in the address (`?tab=`), with how far processing has come shown where the
 * missing content would be.
 */
export function VideoDetailsPage({ videoId }: { videoId: string }) {
  const requestedTab = useSearchParams().get("tab");
  const tab: Tab = isTab(requestedTab) ? requestedTab : "summary";
  const video = useQuery({
    queryKey: videoKey(videoId),
    queryFn: () => fetchVideo(videoId),
    refetchInterval: (query) => {
      const state = query.state.data?.processing_state;
      return state === "queued" ||
        state === "transcribing" ||
        state === "summarising"
        ? PROCESSING_REFRESH_MS
        : false;
    },
  });
  const transcriptReady =
    video.data !== undefined && hasTranscript(video.data.processing_state);
  const transcript = useQuery({
    queryKey: transcriptKey(videoId),
    queryFn: () => fetchTranscript(videoId),
    enabled: transcriptReady,
  });
  // Where each tab was left, so that coming back to a long transcript finds
  // the same place. The panels stay mounted (hidden when not chosen), so that
  // the page keeps its height and a place is still the same place.
  const scrollPlaces = useRef(new Map<Tab, number>());
  const tabsElement = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const place = scrollPlaces.current.get(tab);
    if (place !== undefined) window.scrollTo(0, place);
  }, [tab]);

  if (video.isPending) {
    return <LoadingState label="Loading the video…" />;
  }
  if (video.isError) {
    // A video of a channel the user does not follow is answered as a missing one.
    if (video.error instanceof ApiError && video.error.status === 404) {
      return <VideoNotFound />;
    }
    return (
      <ErrorState
        title="This video could not be loaded"
        description="Try again; if it keeps failing, NT2W may be restarting."
        action={
          <Button variant="outline" onClick={() => void video.refetch()}>
            Try again
          </Button>
        }
      />
    );
  }

  function chooseTab(chosen: string) {
    scrollPlaces.current.set(tab, window.scrollY);
    // A tab not seen yet opens at its start, not part-way down the page.
    const tabsTop =
      (tabsElement.current?.getBoundingClientRect().top ?? 0) + window.scrollY;
    if (isTab(chosen) && !scrollPlaces.current.has(chosen)) {
      scrollPlaces.current.set(chosen, Math.min(window.scrollY, tabsTop));
    }
    const address = new URLSearchParams(window.location.search);
    address.set("tab", chosen);
    // Replaced, not pushed: going back leaves the video rather than stepping through its tabs.
    window.history.replaceState(null, "", `?${address.toString()}`);
  }

  const details = video.data;
  return (
    <article>
      <VideoHeader video={details} />
      <Tabs
        ref={tabsElement}
        value={tab}
        onValueChange={chooseTab}
        className="mt-6 gap-4"
      >
        <div className="sticky top-0 z-10 bg-background py-2">
          <TabsList className="h-11 w-full md:w-fit">
            {TABS.map(({ value, label, phoneHides }) => (
              <TabsTrigger key={value} value={value} className="px-2 sm:px-3">
                {/* One inline box, so that the trigger's flex gap does not widen the space. */}
                <span>
                  {label}
                  {phoneHides && (
                    <>
                      {" "}
                      <span className="sr-only sm:not-sr-only">
                        {phoneHides}
                      </span>
                    </>
                  )}
                </span>
              </TabsTrigger>
            ))}
          </TabsList>
        </div>
        <TabsContent value="summary" forceMount hidden={tab !== "summary"}>
          <Summary video={details} />
        </TabsContent>
        <TabsContent
          value="transcript"
          forceMount
          hidden={tab !== "transcript"}
        >
          {transcriptReady ? (
            <FullTranscript transcript={transcript} />
          ) : (
            <ProcessingNotice state={details.processing_state} />
          )}
        </TabsContent>
        <TabsContent
          value="timestamps"
          forceMount
          hidden={tab !== "timestamps"}
        >
          {transcriptReady ? (
            <TimestampedTranscript transcript={transcript} />
          ) : (
            <ProcessingNotice state={details.processing_state} />
          )}
        </TabsContent>
      </Tabs>
    </article>
  );
}

function VideoHeader({ video }: { video: VideoDetails }) {
  const timeZone = useTimeZone();
  const facts = [publishedLabel(video, new Date(), timeZone)];
  if (video.duration_seconds !== null) {
    facts.push(formatDuration(video.duration_seconds));
  }
  return (
    <header className="space-y-2">
      <p
        lang=""
        className="text-sm font-medium [overflow-wrap:anywhere] text-muted-foreground"
      >
        {/* The channel's other videos in NT2W (WI-038). */}
        <Link
          href={`/videos?channel=${encodeURIComponent(video.channel.youtube_channel_id)}`}
          className="text-primary underline-offset-4 hover:underline"
        >
          {channelName(video)}
        </Link>
      </p>
      <h1
        lang=""
        className="text-2xl leading-tight font-semibold tracking-tight [overflow-wrap:anywhere]"
      >
        {video.title ?? "Untitled video"}
      </h1>
      <p className="text-sm text-muted-foreground">{facts.join(" · ")}</p>
      <Button asChild variant="outline" size="lg" className="mt-2">
        <a href={video.youtube_url} target="_blank" rel="noopener noreferrer">
          Watch on YouTube
          <ExternalLinkIcon aria-hidden="true" />
          <span className="sr-only">(opens in a new tab)</span>
        </a>
      </Button>
    </header>
  );
}

function Summary({ video }: { video: VideoDetails }) {
  if (video.summary === null) {
    return <ProcessingNotice state={video.processing_state} />;
  }
  return (
    <section aria-label="Summary">
      <p className="text-sm text-muted-foreground">
        Written by a machine from the transcript; it may contain errors. Check
        it against the transcript.
      </p>
      <div
        lang={contentLang(video.summary.language)}
        className="mt-4 text-reading space-y-4"
      >
        {summaryBlocks(video.summary.text).map((block, index) => {
          // The blocks of one text never move, so their place is their identity.
          if (block.kind === "heading") {
            return (
              <h2 key={index} className="pt-2 text-lg font-semibold">
                {block.text}
              </h2>
            );
          }
          if (block.kind === "list") {
            return (
              <ul key={index} className="list-disc space-y-2 pl-6">
                {block.items.map((item, itemIndex) => (
                  <li key={itemIndex}>{item}</li>
                ))}
              </ul>
            );
          }
          return (
            <p key={index} className="whitespace-pre-line">
              {block.text}
            </p>
          );
        })}
      </div>
    </section>
  );
}

function VideoNotFound() {
  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold tracking-tight">
        This video is not in your library
      </h1>
      <p className="text-muted-foreground">
        It may belong to a channel you do not follow or have paused, or the link
        may be incomplete.
      </p>
      <Button asChild size="lg">
        <Link href="/">Go to your feed</Link>
      </Button>
    </section>
  );
}
