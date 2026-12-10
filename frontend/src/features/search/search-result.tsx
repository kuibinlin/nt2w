"use client";

import { ExternalLinkIcon } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { HighlightedText } from "@/features/search/highlighted-text";
import type { Place, SearchVideo } from "@/features/search/search-api";
import {
  contentLang,
  formatTimestamp,
  publishedLabel,
} from "@/shared/lib/formatting";
import { useTimeZone } from "@/shared/lib/time-zone";
import { Button } from "@/shared/ui/button";

/** Places shown before the person asks for the rest of a video's. */
const PLACES_SHOWN_FIRST = 3;

/**
 * Where the browser's history entry for these results lists the videos whose
 * places were all shown, so that back from a video shows them again (UX-064).
 */
const SHOWN_IN_FULL = "nt2wPlacesShownInFull";

/**
 * One video that matches (FR-13): channel and date, the title, where it
 * matched, then each place in the transcript with its time, which opens
 * YouTube a moment before it (design brief T2). Text from the video is shown
 * as runs of plain text with the matches marked.
 */
export function SearchResult({
  video,
  now,
}: {
  video: SearchVideo;
  now: Date;
}) {
  const timeZone = useTimeZone();
  const [showingAll, setShowingAll] = useState(() =>
    videosShownInFull().includes(video.youtube_video_id),
  );
  const places = showingAll
    ? video.places
    : video.places.slice(0, PLACES_SHOWN_FIRST);
  const hidden = video.places.length - places.length;
  const matched = whereItMatched(video);

  return (
    <li className="py-5">
      <article className="space-y-2">
        <p className="flex flex-wrap gap-x-2 text-sm text-muted-foreground">
          <span lang="" className="font-medium [overflow-wrap:anywhere]">
            {video.channel.name ?? video.channel.youtube_channel_id}
          </span>
          <span aria-hidden="true">·</span>
          <span>{publishedLabel(video, now, timeZone)}</span>
        </p>
        <h3 className="text-base leading-snug font-semibold">
          <Link
            href={`/videos/${video.youtube_video_id}`}
            lang=""
            className="-my-1 block py-1 [overflow-wrap:anywhere] hover:underline"
          >
            {video.title ? (
              <HighlightedText runs={video.title} />
            ) : (
              "Untitled video"
            )}
          </Link>
        </h3>
        {matched && <p className="text-sm text-muted-foreground">{matched}</p>}
        {!video.transcript_ready && (
          <p className="text-sm text-muted-foreground">
            Not transcribed yet: only its title was searched.
          </p>
        )}

        {places.length > 0 && (
          // One grid for the video's places, so that its times line up in one column.
          <ol className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
            {places.map((place) => (
              <PlaceItem
                key={place.segment_index}
                place={place}
                language={video.language}
              />
            ))}
          </ol>
        )}
        {hidden > 0 && (
          <Button
            variant="outline"
            onClick={() => {
              setShowingAll(true);
              rememberShownInFull(video.youtube_video_id);
            }}
          >
            {/* With more_places the count above is larger than the places listed: say how many will show. */}
            {video.more_places
              ? `Show the first ${video.places.length} places in this video`
              : `Show ${hidden} more ${hidden === 1 ? "place" : "places"} in this video`}
          </Button>
        )}
        {hidden === 0 && video.more_places && (
          <p className="text-sm text-muted-foreground">
            These are the first {video.places.length} places.{" "}
            <Link
              href={`/videos/${video.youtube_video_id}?tab=timestamps`}
              className="underline underline-offset-4"
            >
              Read the timestamped transcript
            </Link>{" "}
            for the rest.
          </p>
        )}

        {video.summary_excerpt && (
          <div className="space-y-1">
            <p className="text-sm font-medium">
              In the summary{" "}
              <span className="font-normal text-muted-foreground">
                (written by a machine)
              </span>
            </p>
            <p
              lang={contentLang(video.summary_language)}
              // The summary's own line breaks keep its headings and bullets apart.
              className="text-reading [overflow-wrap:anywhere] whitespace-pre-line"
            >
              <HighlightedText runs={video.summary_excerpt} />
            </p>
          </div>
        )}

        <p>
          <a
            href={video.youtube_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex min-h-6 items-center gap-1 text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
          >
            Watch on YouTube from the start
            <ExternalLinkIcon aria-hidden="true" className="size-3.5" />
            <span className="sr-only">(opens in a new tab)</span>
          </a>
        </p>
      </article>
    </li>
  );
}

function PlaceItem({
  place,
  language,
}: {
  place: Place;
  language: string | null;
}) {
  return (
    <li className="col-span-2 grid grid-cols-subgrid">
      <a
        href={place.playback_url}
        target="_blank"
        rel="noopener noreferrer"
        lang="en"
        className="inline-flex min-h-11 min-w-14 items-start pt-0.5 font-medium text-primary tabular-nums underline-offset-4 hover:underline"
      >
        <span className="sr-only">Play from</span>{" "}
        {formatTimestamp(place.start_ms)}{" "}
        <span className="sr-only">(opens in a new tab)</span>
      </a>
      <p
        lang={contentLang(language)}
        className="text-reading min-w-0 pt-0.5 [overflow-wrap:anywhere]"
      >
        <HighlightedText runs={place.text} />
      </p>
    </li>
  );
}

/**
 * Where the search was found: "Said 3 times · In the title". Matches in the
 * transcript are counted in one unit everywhere, times said (FR-13). A match
 * in the summary is not listed: the summary's own heading says so below.
 */
function whereItMatched(video: SearchVideo): string {
  const found: string[] = [];
  if (video.occurrence_count === 1) found.push("Said once");
  if (video.occurrence_count > 1) {
    found.push(`Said ${video.occurrence_count} times`);
  }
  if (video.title_matches) found.push("In the title");
  return found.join(" · ");
}

/** The videos this history entry's results showed every place of. */
function videosShownInFull(): string[] {
  const state: unknown = window.history.state;
  if (typeof state !== "object" || state === null) return [];
  const shown = (state as Record<string, unknown>)[SHOWN_IN_FULL];
  return Array.isArray(shown)
    ? shown.filter((id): id is string => typeof id === "string")
    : [];
}

/** Note in this history entry that the video's places are all shown. Next.js keeps its own fields of the entry. */
function rememberShownInFull(videoId: string) {
  const state: unknown = window.history.state;
  window.history.replaceState(
    {
      ...(typeof state === "object" ? state : {}),
      [SHOWN_IN_FULL]: [...videosShownInFull(), videoId],
    },
    "",
  );
}
