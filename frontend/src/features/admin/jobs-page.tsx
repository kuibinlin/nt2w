"use client";

import { useQuery } from "@tanstack/react-query";
import { ExternalLinkIcon, TriangleAlertIcon } from "lucide-react";
import Link from "next/link";
import { cn } from "cn";

import {
  fetchJobsOverview,
  jobsOverviewKey,
  REFRESH_EVERY_MS,
  STAGE_NAMES,
  type JobsOverview,
} from "@/features/admin/jobs-api";
import { NotPermitted } from "@/features/admin/not-permitted";
import { ApiError } from "@/shared/api/request";
import { formatDuration, formatMoment } from "@/shared/lib/formatting";
import { useTimeZone } from "@/shared/lib/time-zone";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { ErrorState } from "@/shared/ui/error-state";
import { LoadingState } from "@/shared/ui/loading-state";

/**
 * The Admin jobs page (spec §17.8): open alerts first, since they are what an
 * administrator must act on, then the scheduler, the queue, the last day's
 * outcomes and the latest failures. Asked again every 30 seconds while open.
 * What a failure shows is its error class, never its message: the API sends
 * nothing else.
 */
export function JobsPage() {
  const overview = useQuery({
    queryKey: jobsOverviewKey,
    queryFn: fetchJobsOverview,
    refetchInterval: REFRESH_EVERY_MS,
  });

  if (overview.isPending) {
    return <LoadingState label="Loading jobs…" />;
  }
  if (overview.isError && overview.data === undefined) {
    if (overview.error instanceof ApiError && overview.error.status === 403) {
      return <JobsNotPermitted />;
    }
    return (
      <ErrorState
        title="The jobs could not be loaded"
        description="Nothing has changed. Try again; if it keeps failing, NT2W may be restarting."
        action={
          <Button variant="outline" onClick={() => void overview.refetch()}>
            Try again
          </Button>
        }
      />
    );
  }

  const jobs = overview.data;
  return (
    <div className="space-y-10">
      {overview.isError && (
        <p role="alert" className="text-sm text-destructive">
          The latest refresh did not work; this is what was loaded before. It is
          tried again every 30 seconds.
        </p>
      )}
      <OpenAlerts
        alerts={jobs.alerts}
        checksMayHaveStopped={jobs.scheduler.is_stale}
        reachesYou={jobs.alert_destinations > 0}
      />
      <Scheduler scheduler={jobs.scheduler} />
      <Queues queues={jobs.queues} />
      <Outcomes outcomes={jobs.outcomes} windowHours={jobs.window_hours} />
      <FailedJobs failedJobs={jobs.failed_jobs} />
    </div>
  );
}

export function JobsNotPermitted() {
  return (
    <NotPermitted description="Administrators see the queue, failed jobs and alerts here. If something seems stuck, tell one of them." />
  );
}

/**
 * The checks that raise alerts run in the scheduler's process (ADR-0021), so
 * while the scheduler is not ticking an empty list is no sign that all is well.
 * `reachesYou` is false when no destination of this administrator is sent alerts.
 */
function OpenAlerts({
  alerts,
  checksMayHaveStopped,
  reachesYou,
}: {
  alerts: JobsOverview["alerts"];
  checksMayHaveStopped: boolean;
  reachesYou: boolean;
}) {
  const timeZone = useTimeZone();
  return (
    <section aria-labelledby="alerts-heading">
      <h2 id="alerts-heading" className="text-lg font-semibold">
        Open alerts
        {alerts.length > 0 && (
          <span className="text-muted-foreground"> ({alerts.length})</span>
        )}
      </h2>
      {checksMayHaveStopped ? (
        <p className="mt-2 flex gap-2 text-sm font-medium text-destructive">
          <TriangleAlertIcon
            aria-hidden="true"
            className="mt-0.5 size-4 shrink-0"
          />
          NT2W’s checks run inside the scheduler, which is not ticking: until it
          ticks again, this list cannot be trusted, and new alerts may be
          neither raised nor sent.
        </p>
      ) : (
        alerts.length === 0 && (
          <p className="mt-2 text-sm text-muted-foreground">
            None. The scheduler regularly checks disk space, waiting jobs,
            repeated failures and backups, and sends each new alert to the
            destinations of every administrator.
          </p>
        )
      )}
      {alerts.length > 0 && (
        <ul className="mt-3 space-y-3">
          {alerts.map((alert) => (
            <li
              key={`${alert.condition}:${alert.subject}`}
              className="flex gap-3 rounded-md border border-destructive p-4"
            >
              <TriangleAlertIcon
                aria-hidden="true"
                className="mt-0.5 size-4 shrink-0 text-destructive"
              />
              <div className="min-w-0 space-y-1">
                <p className="font-medium [overflow-wrap:anywhere]">
                  {alert.message}
                </p>
                <p className="text-sm text-muted-foreground">
                  Raised {formatMoment(alert.raised_at, timeZone)}.{" "}
                  {alert.notified_at
                    ? `Last tried on administrators’ destinations ${formatMoment(alert.notified_at, timeZone)}.`
                    : "Not tried on administrators’ destinations yet."}
                </p>
              </div>
            </li>
          ))}
        </ul>
      )}
      {!reachesYou && (
        <p className="mt-3 text-sm">
          You have no notification destination turned on, so alerts reach you
          only on this page.{" "}
          <Link
            href="/notifications"
            className="font-medium text-primary underline-offset-4 hover:underline"
          >
            Add one in Notifications
          </Link>
        </p>
      )}
    </section>
  );
}

function Scheduler({ scheduler }: { scheduler: JobsOverview["scheduler"] }) {
  const timeZone = useTimeZone();
  return (
    <section aria-labelledby="scheduler-heading">
      <h2 id="scheduler-heading" className="text-lg font-semibold">
        Scheduler
      </h2>
      <p className="mt-2 flex flex-wrap items-center gap-2 text-sm">
        {scheduler.is_stale ? (
          <Badge variant="destructive">Not ticking</Badge>
        ) : (
          <Badge variant="secondary">Ticking</Badge>
        )}
        {scheduler.last_beat_at === null || scheduler.age_seconds === null ? (
          <span>It has not finished a tick yet.</span>
        ) : (
          <span>
            Last tick {formatDuration(scheduler.age_seconds).toLowerCase()} ago,{" "}
            {formatMoment(scheduler.last_beat_at, timeZone)}.
          </span>
        )}
      </p>
      {scheduler.is_stale && (
        <p className="mt-1 text-sm text-muted-foreground">
          Scheduled channel checks are not starting, and the checks that raise
          alerts may have stopped with them. Its log says why:{" "}
          <Command>docker compose logs scheduler</Command>.
        </p>
      )}
    </section>
  );
}

/** A command an operator types on the host, to be read and copied as it is. */
function Command({ children }: { children: string }) {
  return (
    <code className="font-mono [overflow-wrap:anywhere] text-foreground">
      {children}
    </code>
  );
}

function Queues({ queues }: { queues: JobsOverview["queues"] }) {
  return (
    <section aria-labelledby="queue-heading">
      <h2 id="queue-heading" className="text-lg font-semibold">
        Queue
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">
        Jobs waiting to start or to retry. Longest wait: how long the first job
        in line has been ready to start.
      </p>
      <table className="mt-3 w-full text-sm">
        <caption className="sr-only">
          Jobs waiting and running, by stage
        </caption>
        <thead>
          <tr className="border-b text-left text-muted-foreground">
            <th scope="col" className="py-2 pr-3 font-medium">
              Stage
            </th>
            <th scope="col" className="py-2 pr-3 text-right font-medium">
              Waiting
            </th>
            <th scope="col" className="py-2 pr-3 text-right font-medium">
              Running
            </th>
            <th
              scope="col"
              className="py-2 text-right font-medium whitespace-nowrap"
            >
              Longest wait
            </th>
          </tr>
        </thead>
        <tbody>
          {queues.map((queue) => (
            <tr key={queue.stage} className="border-b align-top">
              <th scope="row" className="py-2 pr-3 text-left font-medium">
                {STAGE_NAMES[queue.stage]}
              </th>
              <td className="py-2 pr-3 text-right tabular-nums">
                {queue.waiting}
                {queue.waiting_to_retry > 0 && (
                  <span className="block text-muted-foreground">
                    {queue.waiting_to_retry} to retry
                  </span>
                )}
              </td>
              <td className="py-2 pr-3 text-right tabular-nums">
                {queue.running}
              </td>
              <td className="py-2 text-right whitespace-nowrap tabular-nums">
                {queue.oldest_due_seconds === null
                  ? "None ready"
                  : formatDuration(queue.oldest_due_seconds)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Outcomes({
  outcomes,
  windowHours,
}: {
  outcomes: JobsOverview["outcomes"];
  windowHours: number;
}) {
  return (
    <section aria-labelledby="outcomes-heading">
      <h2 id="outcomes-heading" className="text-lg font-semibold">
        Last {windowHours} hours
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">
        Jobs that finished, and how many of them needed more than one attempt.
      </p>
      <table className="mt-3 w-full text-sm">
        <caption className="sr-only">
          Jobs finished in the last {windowHours} hours, by stage
        </caption>
        <thead>
          <tr className="border-b text-left text-muted-foreground">
            <th scope="col" className="py-2 pr-3 font-medium">
              Stage
            </th>
            <th scope="col" className="py-2 pr-3 text-right font-medium">
              Succeeded
            </th>
            <th scope="col" className="py-2 pr-3 text-right font-medium">
              Failed
            </th>
            <th scope="col" className="py-2 text-right font-medium">
              Retried
            </th>
          </tr>
        </thead>
        <tbody>
          {outcomes.map((outcome) => (
            <tr key={outcome.stage} className="border-b">
              <th scope="row" className="py-2 pr-3 text-left font-medium">
                {STAGE_NAMES[outcome.stage]}
              </th>
              <td className="py-2 pr-3 text-right tabular-nums">
                {outcome.succeeded}
              </td>
              <td
                className={cn(
                  "py-2 pr-3 text-right tabular-nums",
                  outcome.failed > 0 && "font-semibold text-destructive",
                )}
              >
                {outcome.failed}
              </td>
              <td className="py-2 text-right tabular-nums">
                {outcome.retried}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function FailedJobs({
  failedJobs,
}: {
  failedJobs: JobsOverview["failed_jobs"];
}) {
  const timeZone = useTimeZone();
  return (
    <section aria-labelledby="failed-heading">
      <h2 id="failed-heading" className="text-lg font-semibold">
        Latest failed jobs
      </h2>
      {failedJobs.length === 0 ? (
        <p className="mt-2 text-sm text-muted-foreground">
          No job has failed for good. A job that does is listed here with the
          kind of error and the video it was about; its full message is in the
          log of the worker that ran it.
        </p>
      ) : (
        <>
          <div className="mt-1 text-sm text-muted-foreground">
            <p>
              Each failed for good after its retries. Its full message is in the
              log of the worker that ran it, next to its job ID:
            </p>
            <ul className="mt-1 list-disc space-y-1 pl-5">
              <li>
                download and transcription:{" "}
                <Command>docker compose logs transcription-worker</Command>, or{" "}
                <Command>make transcription-log</Command> when that worker runs
                outside Docker;
              </li>
              <li>
                the other stages: <Command>docker compose logs worker</Command>.
              </li>
            </ul>
          </div>
          <ul
            aria-labelledby="failed-heading"
            className="mt-3 divide-y border-y"
          >
            {failedJobs.map((job) => (
              <li key={job.id} className="space-y-1 py-3 text-sm">
                <p className="font-medium">
                  {STAGE_NAMES[job.stage]}:{" "}
                  <code className="font-mono [overflow-wrap:anywhere]">
                    {job.error_class ?? "Unknown error"}
                  </code>
                </p>
                {job.video && <FailedJobVideo video={job.video} />}
                <p className="text-muted-foreground">
                  {formatMoment(job.finished_at, timeZone)}, after{" "}
                  {job.attempts === 1
                    ? "1 attempt"
                    : `${job.attempts} attempts`}
                  .
                </p>
                <p className="font-mono text-xs [overflow-wrap:anywhere] text-muted-foreground">
                  Job {job.id}
                </p>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

/**
 * The video a failed job was about. Its NT2W page opens only for someone who
 * follows its channel (FR-02), so an administrator who does not is sent to
 * YouTube instead, and told why.
 */
function FailedJobVideo({
  video,
}: {
  video: NonNullable<JobsOverview["failed_jobs"][number]["video"]>;
}) {
  const title = video.title ?? "Untitled video";
  const linkStyle =
    "font-medium [overflow-wrap:anywhere] text-primary underline-offset-4 hover:underline";
  if (video.can_open) {
    return (
      <p>
        <Link
          href={`/videos/${video.youtube_video_id}`}
          lang=""
          className={linkStyle}
        >
          {title}
        </Link>
      </p>
    );
  }
  return (
    <p>
      <a
        href={video.youtube_url}
        target="_blank"
        rel="noopener noreferrer"
        lang=""
        className={linkStyle}
      >
        {title}{" "}
        <ExternalLinkIcon
          aria-hidden="true"
          className="inline size-3.5 align-[-0.125em]"
        />
        <span className="sr-only">(opens YouTube in a new tab)</span>
      </a>{" "}
      <span className="text-muted-foreground">
        On YouTube: you do not follow its channel, so its page in NT2W does not
        open for you.
      </span>
    </p>
  );
}
