"use client";

import { useQuery } from "@tanstack/react-query";
import { ExternalLinkIcon, SearchXIcon } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";

import {
  contentLang,
  formatDuration,
  publishedLabel,
} from "@/features/library/formatting";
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
import {
  FullTranscript,
  TimestampedTranscript,
} from "@/features/library/transcript-views";
import { ApiError } from "@/shared/api/request";
import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";
import { ErrorState } from "@/shared/ui/error-state";
import { LoadingState } from "@/shared/ui/loading-state";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui/tabs";

const TABS = [
  { value: "summary", label: "Summary" },
  { value: "transcript", label: "Full transcript" },
  { value: "timestamps", label: "Timestamped" },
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
      return state === undefined || state === "ready" || state === "failed"
        ? false
        : PROCESSING_REFRESH_MS;
    },
  });
  const transcriptReady =
    video.data !== undefined && hasTranscript(video.data.processing_state);
  const transcript = useQuery({
    queryKey: transcriptKey(videoId),
    queryFn: () => fetchTranscript(videoId),
    enabled: transcriptReady,
  });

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
        description="Try again; if it keeps failing, N2Watch may be restarting."
        action={
          <Button variant="outline" onClick={() => void video.refetch()}>
            Try again
          </Button>
        }
      />
    );
  }

  function chooseTab(chosen: string) {
    const address = new URLSearchParams(window.location.search);
    address.set("tab", chosen);
    // Replaced, not pushed: going back leaves the video rather than stepping through its tabs.
    window.history.replaceState(null, "", `?${address.toString()}`);
  }

  const details = video.data;
  return (
    <article>
      <VideoHeader video={details} />
      <Tabs value={tab} onValueChange={chooseTab} className="mt-6 gap-4">
        <TabsList className="h-11 w-full md:w-fit">
          {TABS.map(({ value, label }) => (
            <TabsTrigger key={value} value={value} className="px-3">
              {label}
            </TabsTrigger>
          ))}
        </TabsList>
        <TabsContent value="summary">
          <Summary video={details} />
        </TabsContent>
        <TabsContent value="transcript">
          {transcriptReady ? (
            <FullTranscript transcript={transcript} />
          ) : (
            <ProcessingNotice state={details.processing_state} />
          )}
        </TabsContent>
        <TabsContent value="timestamps">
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
  const facts = [publishedLabel(video, new Date())];
  if (video.duration_seconds !== null) {
    facts.push(formatDuration(video.duration_seconds));
  }
  return (
    <header className="space-y-2">
      <p
        lang=""
        className="text-sm font-medium [overflow-wrap:anywhere] text-muted-foreground"
      >
        {channelName(video)}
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
  // Blank lines in the model's text separate its parts (overview, takeaways).
  const parts = video.summary.text.split(/\n\s*\n/);
  return (
    <section aria-label="Summary">
      <p className="text-sm text-muted-foreground">
        Written by a machine from the transcript; it may contain errors. Check
        it against the transcript.
      </p>
      <div
        lang={contentLang(video.summary.language)}
        className="mt-4 text-reading space-y-4 whitespace-pre-line"
      >
        {parts.map((part, index) => (
          // The parts of one text never move, so their place is their identity.
          <p key={index}>{part}</p>
        ))}
      </div>
    </section>
  );
}

function VideoNotFound() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Video not found</h1>
      <div className="mt-6">
        <EmptyState
          icon={<SearchXIcon />}
          title="This video is not in your library"
          description="It may belong to a channel you do not follow or have paused, or the link may be incomplete."
          action={
            <Button asChild size="lg">
              <Link href="/">Go to your feed</Link>
            </Button>
          }
        />
      </div>
    </>
  );
}
