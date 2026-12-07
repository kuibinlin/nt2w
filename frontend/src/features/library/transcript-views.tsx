"use client";

import type { UseQueryResult } from "@tanstack/react-query";
import { CopyIcon } from "lucide-react";
import { useState, type ReactNode } from "react";

import { contentLang, formatTimestamp } from "@/features/library/formatting";
import type { Transcript } from "@/features/library/library-api";
import { Button } from "@/shared/ui/button";
import { ErrorState } from "@/shared/ui/error-state";
import { LoadingState } from "@/shared/ui/loading-state";

type TranscriptQuery = UseQueryResult<Transcript>;

// A long transcript is thousands of blocks: the browser skips laying out those
// off screen (find-in-page still finds them), guessing each one's height.
const OFF_SCREEN_SKIPPED =
  "[content-visibility:auto] [contain-intrinsic-size:auto_4rem]";

/** The readable transcript in paragraphs, copied whole in one action (FR-10, design brief T5). */
export function FullTranscript({
  transcript,
}: {
  transcript: TranscriptQuery;
}) {
  const [copyResult, setCopyResult] = useState("");

  return (
    <TranscriptStates transcript={transcript}>
      {({ paragraphs, language }) => {
        async function copy() {
          try {
            await navigator.clipboard.writeText(paragraphs.join("\n\n"));
            setCopyResult("Transcript copied.");
          } catch {
            setCopyResult(
              "The transcript could not be copied. Select the text and copy it instead.",
            );
          }
        }
        return (
          <>
            <div className="flex flex-wrap items-center gap-3">
              <Button variant="outline" size="lg" onClick={() => void copy()}>
                <CopyIcon aria-hidden="true" />
                Copy transcript
              </Button>
              <p role="status" className="text-sm font-medium">
                {copyResult}
              </p>
            </div>
            <div
              lang={contentLang(language)}
              className="mt-6 text-reading space-y-4"
            >
              {paragraphs.map((paragraph, index) => (
                <p key={index} className={OFF_SCREEN_SKIPPED}>
                  {paragraph}
                </p>
              ))}
            </div>
          </>
        );
      }}
    </TranscriptStates>
  );
}

/**
 * Every segment with the time it starts, as a link that plays the video on
 * YouTube from there (design brief principle 2: every timestamp is a door).
 */
export function TimestampedTranscript({
  transcript,
}: {
  transcript: TranscriptQuery;
}) {
  return (
    <TranscriptStates transcript={transcript}>
      {({ segments, language }) => (
        <ol lang={contentLang(language)} className="divide-y">
          {segments.map((segment) => (
            <li
              key={segment.index}
              className={`flex gap-3 py-2 ${OFF_SCREEN_SKIPPED}`}
            >
              <a
                href={segment.playback_url}
                target="_blank"
                rel="noopener noreferrer"
                lang="en"
                className="inline-flex min-h-11 min-w-14 shrink-0 items-start pt-0.5 font-medium text-primary tabular-nums underline-offset-4 hover:underline"
              >
                <span className="sr-only">Play from</span>{" "}
                {formatTimestamp(segment.start_ms)}{" "}
                <span className="sr-only">(opens in a new tab)</span>
              </a>
              <p className="text-reading min-w-0 pt-0.5">{segment.text}</p>
            </li>
          ))}
        </ol>
      )}
    </TranscriptStates>
  );
}

/** The transcript's loading, failed and empty states, its machine-made label, then `children`. */
function TranscriptStates({
  transcript,
  children,
}: {
  transcript: TranscriptQuery;
  children: (transcript: Transcript) => ReactNode;
}) {
  if (transcript.isPending) {
    return <LoadingState label="Loading the transcript…" />;
  }
  if (transcript.isError) {
    return (
      <ErrorState
        title="The transcript could not be loaded"
        description="Try again; if it keeps failing, N2Watch may be restarting."
        action={
          <Button variant="outline" onClick={() => void transcript.refetch()}>
            Try again
          </Button>
        }
      />
    );
  }
  const { data } = transcript;
  if (data.segments.length === 0) {
    return (
      <p className="text-muted-foreground">
        No speech was found in this video, so its transcript is empty.
      </p>
    );
  }
  return (
    <section aria-label="Transcript">
      <p className="mb-4 text-sm text-muted-foreground">
        Machine-generated from the audio; it may contain errors.
        {data.truncated &&
          " Parts of it may be missing: the recogniser stopped early in places."}
      </p>
      {children(data)}
    </section>
  );
}
