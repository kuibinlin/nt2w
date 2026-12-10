import {
  AudioLinesIcon,
  ClockIcon,
  MicOffIcon,
  PenLineIcon,
  TriangleAlertIcon,
  type LucideIcon,
} from "lucide-react";
import { cn } from "cn";

import type { ProcessingState } from "@/features/library/library-api";

interface StateWording {
  icon: LucideIcon;
  /** A few words, for a line in a list. */
  label: string;
  /** What is happening and what comes next, where the content would be. */
  explanation: string;
}

// Design brief T4 and principle 5: the real stage, what happens next, and that
// the person may leave. No percentage and no time: none is measured.
const wording: Record<Exclude<ProcessingState, "ready">, StateWording> = {
  queued: {
    icon: ClockIcon,
    label: "Waiting to be transcribed",
    explanation:
      "This video is in the queue. Its transcript and summary will appear here when they are ready; you can leave this page.",
  },
  transcribing: {
    icon: AudioLinesIcon,
    label: "Transcribing",
    explanation:
      "The audio is being downloaded and transcribed now. The summary follows; you can leave this page.",
  },
  summarising: {
    icon: PenLineIcon,
    label: "Writing the summary",
    explanation:
      "The transcript is ready to read. The summary will appear here when it is written.",
  },
  summary_failed: {
    icon: TriangleAlertIcon,
    label: "Summary could not be written",
    explanation:
      "The transcript is ready to read, but the summary could not be written. An administrator can see what went wrong.",
  },
  // Done, not failed: the audio held no words (music, silence).
  no_speech: {
    icon: MicOffIcon,
    label: "No speech found",
    explanation:
      "No speech was found in this video, so it has no transcript or summary. You can still watch it on YouTube.",
  },
  failed: {
    icon: TriangleAlertIcon,
    label: "Could not be processed",
    explanation:
      "Something went wrong while downloading or transcribing this video, so it has no transcript or summary. You can still watch it on YouTube. An administrator can see what went wrong.",
  },
};

function hasFailed(state: ProcessingState) {
  return state === "failed" || state === "summary_failed";
}

/** One line saying how far a video has come, for a list. Nothing once it is ready. */
export function ProcessingLabel({ state }: { state: ProcessingState }) {
  if (state === "ready") return null;
  const { icon: Icon, label } = wording[state];
  return (
    <p
      className={cn(
        "flex items-center gap-1.5 text-sm",
        hasFailed(state) ? "text-destructive" : "text-muted-foreground",
      )}
    >
      <Icon aria-hidden="true" className="size-4 shrink-0" />
      {label}
    </p>
  );
}

/** Where a summary or transcript is not there yet: why, and what comes next. */
export function ProcessingNotice({ state }: { state: ProcessingState }) {
  if (state === "ready") return null;
  const { icon: Icon, label, explanation } = wording[state];
  return (
    <div className="flex gap-3">
      <Icon
        aria-hidden="true"
        className={cn(
          "mt-0.5 size-5 shrink-0",
          hasFailed(state) ? "text-destructive" : "text-muted-foreground",
        )}
      />
      <div>
        <p className="font-medium">{label}</p>
        <p className="mt-1 text-sm text-muted-foreground">{explanation}</p>
      </div>
    </div>
  );
}
