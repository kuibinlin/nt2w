"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import {
  AutomaticChecksForm,
  nextCheckSentence,
} from "@/features/schedule/automatic-checks-form";
import { CheckDatesForm } from "@/features/schedule/check-dates-form";
import {
  fetchSchedule,
  scheduleKey,
  type AcceptedSyncRequest,
} from "@/features/schedule/schedule-api";
import { SyncRequestList } from "@/features/schedule/sync-request-list";
import { Button } from "@/shared/ui/button";
import { ErrorState } from "@/shared/ui/error-state";
import { LoadingState } from "@/shared/ui/loading-state";

function requestedSentence(request: AcceptedSyncRequest) {
  if (request.already_requested) {
    return "You already asked for these dates and that check is still running. Its progress is just below.";
  }
  const channels =
    request.runs.length === 1 ? "1 channel" : `${request.runs.length} channels`;
  return `Checking ${channels}. You can leave this page: the result appears just below, under Recent checks.`;
}

/**
 * When the user's channels are checked, a check of any past date, and how
 * the checks went (spec section 11, design brief T7). Times and dates are in
 * the user's time zone, which the schedule names, so it loads first.
 */
export function SchedulePage() {
  const schedule = useQuery({ queryKey: scheduleKey, queryFn: fetchSchedule });
  const [savedMessage, setSavedMessage] = useState("");
  const [requestedMessage, setRequestedMessage] = useState("");

  if (schedule.isPending) {
    return <LoadingState label="Loading your schedule…" />;
  }
  if (schedule.isError) {
    return (
      <ErrorState
        title="Your schedule could not be loaded"
        description="Your channels are still checked as before. Try again; if it keeps failing, N2Watch may be restarting."
        action={
          <Button variant="outline" onClick={() => void schedule.refetch()}>
            Try again
          </Button>
        }
      />
    );
  }

  const timezone = schedule.data.timezone;
  return (
    <div className="space-y-10">
      <section aria-labelledby="automatic-heading">
        <h2 id="automatic-heading" className="text-lg font-semibold">
          Automatic checks
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          {nextCheckSentence(schedule.data)}
          {schedule.data.is_default &&
            " These are the standard times until you save your own."}
        </p>
        <div className="mt-4">
          <AutomaticChecksForm
            schedule={schedule.data}
            onSaved={(saved) =>
              setSavedMessage(`Schedule saved. ${nextCheckSentence(saved)}`)
            }
          />
        </div>
        {/* Always present, even empty, so that screen readers notice what is put in it. */}
        <p role="status" className="mt-3 text-sm font-medium empty:mt-0">
          {savedMessage}
        </p>
      </section>

      <section aria-labelledby="check-heading">
        <h2 id="check-heading" className="text-lg font-semibold">
          Check a date
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Look for videos published on a day or days you choose, even long ago.
        </p>
        <div className="mt-4">
          <CheckDatesForm
            timezone={timezone}
            onRequested={(request) =>
              setRequestedMessage(requestedSentence(request))
            }
          />
        </div>
        <p role="status" className="mt-3 text-sm font-medium empty:mt-0">
          {requestedMessage}
        </p>
      </section>

      <section aria-labelledby="recent-heading">
        <h2 id="recent-heading" className="text-lg font-semibold">
          Recent checks
        </h2>
        <SyncRequestList timezone={timezone} />
      </section>
    </div>
  );
}
