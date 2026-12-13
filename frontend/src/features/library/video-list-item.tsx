import { ExternalLinkIcon } from "lucide-react";
import Link from "next/link";

import {
  contentLang,
  formatDuration,
  publishedLabel,
} from "@/shared/lib/formatting";
import { channelName, type Video } from "@/features/library/library-api";
import { ProcessingLabel } from "@/features/library/processing-state";
import { summaryPreview } from "@/features/library/summary-text";

/**
 * One video in a list (design brief T1): channel, age and length (once known:
 * the RSS feed does not give it, the transcription does), then the title,
 * then the start of its summary, labelled as machine-written, or how far it
 * has come. The title's link covers the whole item, so that any of it opens
 * the video; only "Watch on YouTube" sits above it. Channel names and titles
 * are text from YouTube in an unknown language.
 */
export function VideoListItem({
  video,
  now,
  timeZone,
  showSummary,
}: {
  video: Video;
  now: Date;
  timeZone: string;
  showSummary: boolean;
}) {
  return (
    <li className="py-4">
      <article className="relative space-y-1 rounded-md">
        <p className="flex flex-wrap gap-x-2 text-sm text-muted-foreground">
          <span lang="" className="font-medium [overflow-wrap:anywhere]">
            {channelName(video)}
          </span>
          <span aria-hidden="true">·</span>
          <span>{publishedLabel(video, now, timeZone)}</span>
          {video.duration_seconds !== null && (
            <>
              <span aria-hidden="true">·</span>
              <span>{formatDuration(video.duration_seconds)}</span>
            </>
          )}
        </p>
        <h2 className="text-base leading-snug font-semibold">
          <Link
            href={`/videos/${video.youtube_video_id}`}
            lang=""
            className="-my-1 block py-1 [overflow-wrap:anywhere] after:absolute after:inset-0 after:content-[''] hover:underline"
          >
            {video.title ?? "Untitled video"}
          </Link>
        </h2>
        {showSummary && video.summary !== null ? (
          // Labelled as machine-written, as Search and the video page are, so
          // that nobody takes the overview for the video's own description
          // (UX-094).
          <p className="line-clamp-4 text-base leading-relaxed [overflow-wrap:anywhere]">
            <span
              lang="en"
              className="text-sm font-medium text-muted-foreground"
            >
              Machine-written summary:
            </span>{" "}
            <span lang={contentLang(video.summary.language)}>
              {summaryPreview(video.summary.text)}
            </span>
          </p>
        ) : (
          <ProcessingLabel state={video.processing_state} />
        )}
        <p>
          <a
            href={video.youtube_url}
            target="_blank"
            rel="noopener noreferrer"
            // Above the item's own link, and 44 px tall on a phone, where a
            // near miss would open the NT2W page instead (UX-093).
            className="relative z-10 inline-flex min-h-11 items-center gap-1 text-sm font-medium text-primary underline-offset-4 hover:underline md:min-h-6"
          >
            Watch on YouTube
            <ExternalLinkIcon aria-hidden="true" className="size-3.5" />
            <span className="sr-only">(opens in a new tab)</span>
          </a>
        </p>
      </article>
    </li>
  );
}
