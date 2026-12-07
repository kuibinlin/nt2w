import type { ReactNode } from "react";
import {
  CheckIcon,
  CircleDashedIcon,
  CircleSlashIcon,
  LoaderIcon,
  TriangleAlertIcon,
} from "lucide-react";

import {
  formatDate,
  formatMoment,
  type Progress,
  type SyncRequest,
  type SyncRun,
} from "@/features/schedule/schedule-api";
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
      ? formatDate(from_date)
      : `${formatDate(from_date)} to ${formatDate(to_date)}`;
  return `Check of ${dates}`;
}

function plural(count: number, word: string) {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

/** How it went, in a sentence; never a progress that was not measured. */
function outcome(request: SyncRequest) {
  const runs = request.runs;
  const finished = runs.filter(
    (run) => run.status !== "pending" && run.status !== "running",
  ).length;
  const failed = runs.filter((run) => run.status === "failed").length;
  const found = runs.reduce((sum, run) => sum + (run.discovered_count ?? 0), 0);
  const channels = plural(runs.length, "channel");
  switch (request.status) {
    case "pending":
      return `Waiting to start: ${channels}. You can leave this page.`;
    case "running":
      return `${finished} of ${channels} checked so far. You can leave this page.`;
    case "succeeded":
      return `${channels} checked, ${plural(found, "video")} found.`;
    case "failed":
      return request.trigger === "manual"
        ? `${failed} of ${channels} could not be checked: YouTube did not answer. Ask again later.`
        : `${failed} of ${channels} could not be checked: YouTube did not answer. The next check tries again.`;
    case "cancelled":
      return "Cancelled: the channel was paused or removed before it was checked.";
  }
}

function runOutcome(run: SyncRun) {
  switch (run.status) {
    case "pending":
      return "Waiting";
    case "running":
      return "Checking";
    case "succeeded":
      return `${plural(run.discovered_count ?? 0, "video")} found`;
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
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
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
          N2Watch was away for a long time:{" "}
          {plural(shortened.length, "channel")}{" "}
          {shortened.length === 1 ? "was" : "were"} checked only from{" "}
          {formatMoment(firstShortened.window_start, timezone)}. Ask for a check
          of earlier dates to fill the gap.
        </p>
      )}
      {request.runs.length > 1 && (
        <details className="mt-2 text-sm">
          <summary className="inline-flex min-h-11 cursor-pointer items-center font-medium md:min-h-9">
            Show the {plural(request.runs.length, "channel")}
          </summary>
          <ul className="mt-1 space-y-1">
            {request.runs.map((run) => (
              <li
                key={run.channel.youtube_channel_id}
                className="flex flex-wrap justify-between gap-x-4"
              >
                <span lang="" className="min-w-0 [overflow-wrap:anywhere]">
                  {channelName(run)}
                </span>
                <span className="text-muted-foreground">{runOutcome(run)}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </li>
  );
}
