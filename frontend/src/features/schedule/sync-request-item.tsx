import Link from "next/link";
import type { ReactNode } from "react";
import {
  CheckIcon,
  CircleDashedIcon,
  CircleSlashIcon,
  LoaderIcon,
  TriangleAlertIcon,
} from "lucide-react";

import {
  isUnfinished,
  type Progress,
  type SyncRequest,
  type SyncRun,
} from "@/features/schedule/schedule-api";
import { formatCalendarDate, formatMoment } from "@/shared/lib/formatting";
import { Badge } from "@/shared/ui/badge";

const STATUS: Record<
  Progress,
  { label: string; icon: ReactNode; variant: "outline" | "destructive" }
> = {
  pending: {
    label: "Waiting",
    icon: <CircleDashedIcon aria-hidden="true" />,
    variant: "outline",
  },
  running: {
    label: "Checking",
    icon: <LoaderIcon aria-hidden="true" />,
    variant: "outline",
  },
  succeeded: {
    label: "Done",
    icon: <CheckIcon aria-hidden="true" />,
    variant: "outline",
  },
  failed: {
    label: "Failed",
    icon: <TriangleAlertIcon aria-hidden="true" />,
    variant: "destructive",
  },
  cancelled: {
    label: "Cancelled",
    icon: <CircleSlashIcon aria-hidden="true" />,
    variant: "outline",
  },
};

function channelName(run: SyncRun) {
  return run.channel.name ?? run.channel.youtube_channel_id;
}

/** "26 Nov 2026" with non-breaking spaces, so a long title never breaks inside a date (UX-107). */
function unbrokenDate(isoDate: string) {
  return formatCalendarDate(isoDate).replaceAll(" ", "\u00a0");
}

/** What was checked: "Check of 5 Dec 2026", "Scheduled check", "First sync of …". */
function title(request: SyncRequest) {
  const [onlyRun] = request.runs;
  if (request.trigger === "initial") {
    return onlyRun ? `First sync of ${channelName(onlyRun)}` : "First sync";
  }
  if (request.trigger === "scheduled") return "Scheduled check";
  const { from_date, to_date } = request;
  if (from_date === null || to_date === null) return "Check";
  const dates =
    from_date === to_date
      ? unbrokenDate(from_date)
      : `${unbrokenDate(from_date)} to ${unbrokenDate(to_date)}`;
  return `Check of ${dates}`;
}

function plural(count: number, word: string) {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

/** A channel's name as YouTube gives it: any language. */
function ChannelName({ run }: { run: SyncRun }) {
  return <span lang="">{channelName(run)}</span>;
}

/**
 * "2 videos found", linked to the videos of the checked dates on the Videos
 * page when a check of past dates found any (UX-099): of one channel, or of
 * all the person follows for the whole check. The Feed holds only the last
 * seven days, so older videos are not found there. A check counts a video
 * known only by its date when that date touches the dates in any time zone
 * (ADR-0011); the Videos page takes such a date as given, so near an edge it
 * can list one fewer than the count.
 */
function FoundVideos({
  request,
  count,
  channel,
}: {
  request: SyncRequest;
  count: number;
  /** The channel's YouTube ID, or null for all the channels checked. */
  channel: string | null;
}) {
  const found = `${plural(count, "video")} found`;
  const { from_date, to_date } = request;
  // Only a check of past dates has dates; a scheduled check or a first sync has none.
  if (from_date === null || to_date === null || count === 0) return found;
  // In the order the Videos page writes its own address.
  const query = new URLSearchParams();
  if (channel !== null) query.set("channel", channel);
  query.set("from", from_date);
  query.set("to", to_date);
  return (
    <Link
      href={`/videos?${query.toString()}`}
      className="text-primary underline underline-offset-2"
    >
      {found}
    </Link>
  );
}

/**
 * How it went, in a sentence, naming the channel when there is one; never a
 * progress that was not measured, nor a cause the API did not give.
 */
function outcome(request: SyncRequest): ReactNode {
  const runs = request.runs;
  const finished = runs.filter((run) => !isUnfinished(run.status)).length;
  const failed = runs.filter((run) => run.status === "failed").length;
  const foundCount = runs.reduce(
    (sum, run) => sum + (run.discovered_count ?? 0),
    0,
  );
  const found = plural(foundCount, "video");
  const tryAgain =
    request.trigger === "manual"
      ? "Ask for this check again later."
      : "The next check tries again.";
  const [onlyRun] = runs;
  if (runs.length === 1 && onlyRun) {
    const name = <ChannelName run={onlyRun} />;
    switch (request.status) {
      case "pending":
        return <>Waiting to check {name}. You can leave this page.</>;
      case "running":
        return <>Checking {name}. You can leave this page.</>;
      case "succeeded":
        return (
          <>
            {name} checked,{" "}
            <FoundVideos
              request={request}
              count={onlyRun.discovered_count ?? 0}
              channel={onlyRun.channel.youtube_channel_id}
            />
            .
          </>
        );
      case "failed":
        return (
          <>
            {name} could not be checked. {tryAgain}
          </>
        );
      case "cancelled":
        return (
          <>Cancelled: {name} was paused or removed before it was checked.</>
        );
    }
  }
  const channels = plural(runs.length, "channel");
  switch (request.status) {
    case "pending":
      return `Waiting to check ${channels}. You can leave this page.`;
    case "running":
      return `${finished} of ${channels} checked so far. You can leave this page.`;
    case "succeeded":
      return (
        <>
          {channels} checked,{" "}
          <FoundVideos request={request} count={foundCount} channel={null} />.
        </>
      );
    case "failed":
      return `${failed} of ${channels} could not be checked; ${
        runs.length - failed === 1 ? "the other" : "the others"
      } found ${found}. ${tryAgain}`;
    case "cancelled":
      return "Cancelled: the channels were paused or removed before they were checked.";
  }
}

function runOutcome(request: SyncRequest, run: SyncRun): ReactNode {
  switch (run.status) {
    case "pending":
      return "Waiting";
    case "running":
      return "Checking";
    case "succeeded":
      return (
        <FoundVideos
          request={request}
          count={run.discovered_count ?? 0}
          channel={run.channel.youtube_channel_id}
        />
      );
    case "failed":
      return "Could not be checked";
    case "cancelled":
      return "Paused or removed first";
  }
}

/**
 * One check: what it covered, when, and how it went. A check of several
 * channels lists them on demand. Channel names are YouTube's: any language.
 */
export function SyncRequestItem({
  request,
  timezone,
}: {
  request: SyncRequest;
  timezone: string;
}) {
  const status = STATUS[request.status];
  const shortened = request.runs.filter((run) => run.window_shortened);
  const [firstShortened] = shortened;

  return (
    <li className="py-4">
      {/* The badge stays on the title's first line however long the title (UX-057). */}
      <div className="flex items-start justify-between gap-4">
        <p lang="" className="min-w-0 font-medium [overflow-wrap:anywhere]">
          {title(request)}
        </p>
        <Badge variant={status.variant} className="shrink-0">
          {status.icon}
          {status.label}
        </Badge>
      </div>
      <p className="mt-1 text-sm text-muted-foreground">
        {formatMoment(request.created_at, timezone)} · {outcome(request)}
      </p>
      {firstShortened && (
        <p className="mt-1 text-sm text-muted-foreground">
          NT2W was away for a long time:{" "}
          {shortened.length === 1 ? (
            <ChannelName run={firstShortened} />
          ) : (
            plural(shortened.length, "channel")
          )}{" "}
          {shortened.length === 1 ? "was" : "were"} checked only from{" "}
          {formatMoment(firstShortened.window_start, timezone)}. Ask for a check
          of earlier dates to fill the gap.
        </p>
      )}
      {request.runs.length > 1 && (
        <details className="mt-2 text-sm">
          {/* Left as display: list-item, so that its triangle shows whether it is open. */}
          <summary className="cursor-pointer py-3 font-medium text-primary underline-offset-4 hover:underline md:py-2">
            Each of the {plural(request.runs.length, "channel")}
          </summary>
          <ul className="mt-1 space-y-1">
            {request.runs.map((run) => (
              <li
                key={run.channel.youtube_channel_id}
                className="flex flex-wrap gap-x-4"
              >
                <span lang="" className="min-w-0 [overflow-wrap:anywhere]">
                  {channelName(run)}
                </span>
                <span className="text-muted-foreground">
                  {runOutcome(request, run)}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </li>
  );
}
