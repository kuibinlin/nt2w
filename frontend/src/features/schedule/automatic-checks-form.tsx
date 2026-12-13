"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { XIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useFieldArray, useForm, useWatch } from "react-hook-form";
import { cn } from "cn";
import { z } from "zod";

import {
  failureMessage,
  saveSchedule,
  scheduleKey,
  type Schedule,
} from "@/features/schedule/schedule-api";
import { ApiError } from "@/shared/api/request";
import { fieldError } from "@/shared/api/problem";
import { formatMoment } from "@/shared/lib/formatting";
import { zoneLabel } from "@/shared/lib/zone-names";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { Label } from "@/shared/ui/label";
import { Spinner } from "@/shared/ui/spinner";

// The intervals offered, in minutes; those under the server's minimum are left out.
const INTERVALS = [5, 10, 15, 30, 60, 120, 180, 240, 360, 720];
const MAX_CHECK_TIMES = 24;

const scheduleSchema = z
  .object({
    enabled: z.boolean(),
    mode: z.enum(["times", "interval"]),
    times: z.array(z.object({ value: z.string() })),
    interval: z.string(),
  })
  .superRefine((values, context) => {
    if (values.mode !== "times") return;
    const seen = new Set<string>();
    values.times.forEach((time, index) => {
      if (time.value === "") {
        context.addIssue({
          code: "custom",
          path: ["times", index, "value"],
          message: "Choose a time, or remove this one.",
        });
      } else if (seen.has(time.value)) {
        context.addIssue({
          code: "custom",
          path: ["times", index, "value"],
          message: "This time is already listed.",
        });
      }
      seen.add(time.value);
    });
  });

type ScheduleForm = z.infer<typeof scheduleSchema>;

function intervalLabel(minutes: number) {
  if (minutes < 60) return `Every ${minutes} minutes`;
  const hours = minutes / 60;
  return hours === 1 ? "Every hour" : `Every ${hours} hours`;
}

/** What the schedule does now, in one sentence. */
export function nextCheckSentence(schedule: Schedule) {
  if (!schedule.enabled || schedule.next_check_at === null) {
    return "Automatic checks are paused. Your times are kept for when you switch them back on.";
  }
  return `Next check: ${formatMoment(schedule.next_check_at, schedule.timezone)}.`;
}

function formOf(schedule: Schedule): ScheduleForm {
  return {
    enabled: schedule.enabled,
    mode: schedule.interval_minutes === null ? "times" : "interval",
    times: (schedule.check_times.length > 0
      ? schedule.check_times
      : ["08:00"]
    ).map((time) => ({ value: time.slice(0, 5) })),
    interval: String(schedule.interval_minutes ?? 60),
  };
}

/**
 * When the user's channels are checked: set times each day, or every so
 * often, and whether at all. Switching automatic checks off keeps the times
 * (design brief, principle 6). The API checks every value; its refusal is
 * shown where it applies. Until a change is saved, the form says so, rather
 * than an earlier "saved" that no longer describes it.
 */
export function AutomaticChecksForm({ schedule }: { schedule: Schedule }) {
  const queryClient = useQueryClient();
  const save = useMutation({ mutationFn: saveSchedule });
  const [failure, setFailure] = useState<string | null>(null);
  const [savedMessage, setSavedMessage] = useState("");
  const {
    register,
    control,
    handleSubmit,
    reset,
    setError,
    setFocus,
    formState: { errors, isDirty, isSubmitting },
  } = useForm<ScheduleForm>({
    resolver: zodResolver(scheduleSchema),
    defaultValues: formOf(schedule),
  });
  const times = useFieldArray({ control, name: "times" });
  const [askingToLeave, setAskingToLeave] = useState(false);
  const settingsLink = useRef<HTMLAnchorElement>(null);
  // Saved or undone meanwhile: the question is answered, and must not come
  // back, taking the focus, at the next edit.
  if (askingToLeave && !isDirty) setAskingToLeave(false);

  // Closing or reloading the tab with unsaved changes asks first; the
  // browser's own prompt is the only one a page may show then (UX-070).
  useEffect(() => {
    if (!isDirty) return;
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault();
    }
    // iOS Safari shows no prompt at all; nothing more can be done there.
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [isDirty]);
  const mode = useWatch({ control, name: "mode" });
  const enabled = useWatch({ control, name: "enabled" });
  const zone = zoneLabel(schedule.timezone, new Date());
  const intervals = INTERVALS.filter(
    (minutes) => minutes >= schedule.min_interval_minutes,
  );
  if (
    schedule.interval_minutes !== null &&
    !intervals.includes(schedule.interval_minutes)
  ) {
    intervals.push(schedule.interval_minutes);
    intervals.sort((first, second) => first - second);
  }

  // Focus goes where the removed field was, so that it is not lost (UX-011).
  function removeTime(index: number) {
    times.remove(index);
    const next = Math.min(index, times.fields.length - 2);
    requestAnimationFrame(() => setFocus(`times.${next}.value`));
  }

  async function submit(values: ScheduleForm) {
    setFailure(null);
    try {
      const saved = await save.mutateAsync({
        enabled: values.enabled,
        check_times:
          values.mode === "times" ? values.times.map((time) => time.value) : [],
        interval_minutes:
          values.mode === "interval" ? Number(values.interval) : null,
      });
      reset(formOf(saved));
      queryClient.setQueryData(scheduleKey, saved);
      setSavedMessage(`Schedule saved. ${nextCheckSentence(saved)}`);
    } catch (error) {
      if (error instanceof ApiError && error.status === 422) {
        const intervalProblem = fieldError(error.problem, "interval_minutes");
        if (intervalProblem) {
          setError(
            "interval",
            { message: intervalProblem },
            { shouldFocus: true },
          );
          return;
        }
      }
      setFailure(failureMessage(error, "Saving your schedule"));
    }
  }

  return (
    <form
      noValidate
      onSubmit={(event) => void handleSubmit(submit)(event)}
      className="space-y-5"
    >
      <label className="flex min-h-11 items-center gap-3 text-sm font-medium">
        <input
          type="checkbox"
          className="size-5 accent-primary"
          {...register("enabled")}
        />
        Check my channels automatically
      </label>

      {/* Outside the fieldset, so that it is not dimmed while checks are off. */}
      <p id="schedule-zone" className="text-sm text-muted-foreground">
        {schedule.timezone_is_default
          ? `Times are in NT2W's default time zone, ${zone}, until you choose yours.`
          : `Times are in your time zone, ${zone}.`}{" "}
        <Link
          ref={settingsLink}
          href="/settings"
          className="font-medium text-primary underline underline-offset-4"
          onClick={(event) => {
            if (!isDirty) return;
            event.preventDefault();
            setAskingToLeave(true);
          }}
        >
          Change it in Settings
        </Link>
      </p>
      {askingToLeave && (
        <LeaveQuestion
          onStay={() => {
            setAskingToLeave(false);
            settingsLink.current?.focus();
          }}
        />
      )}

      <fieldset
        disabled={!enabled}
        className="space-y-3 disabled:opacity-60"
        aria-describedby="schedule-zone"
      >
        <legend className="text-sm font-medium">When</legend>
        <div className="grid gap-2 sm:grid-cols-2">
          {(
            [
              ["times", "At set times each day"],
              ["interval", "Every so often"],
            ] as const
          ).map(([value, label]) => (
            <label
              key={value}
              className={cn(
                "flex min-h-11 cursor-pointer items-center gap-3 rounded-md border px-3 text-sm font-medium",
                "has-[:checked]:border-primary has-[:checked]:bg-accent has-[:focus-visible]:ring-[3px] has-[:focus-visible]:ring-ring/50",
              )}
            >
              <input
                type="radio"
                value={value}
                className="size-4 accent-primary"
                {...register("mode")}
              />
              {label}
            </label>
          ))}
        </div>

        {mode === "times" ? (
          <div className="space-y-2">
            <ul className="space-y-2" aria-label="Check times">
              {times.fields.map((field, index) => {
                const id = `check-time-${index}`;
                const error = errors.times?.[index]?.value?.message;
                return (
                  <li key={field.id}>
                    <div className="flex items-center gap-2">
                      <Label htmlFor={id} className="sr-only">
                        Check time {index + 1}
                      </Label>
                      <Input
                        id={id}
                        type="time"
                        step={60}
                        className="h-11 w-36 md:text-base"
                        aria-invalid={error ? true : undefined}
                        aria-describedby={error ? `${id}-error` : undefined}
                        {...register(`times.${index}.value`)}
                      />
                      {times.fields.length > 1 && (
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          className="size-11"
                          aria-label={`Remove check time ${index + 1}`}
                          onClick={() => removeTime(index)}
                        >
                          <XIcon aria-hidden="true" />
                        </Button>
                      )}
                    </div>
                    {error && (
                      <p
                        id={`${id}-error`}
                        className="mt-1 text-sm text-destructive"
                      >
                        {error}
                      </p>
                    )}
                  </li>
                );
              })}
            </ul>
            {times.fields.length < MAX_CHECK_TIMES && (
              <Button
                type="button"
                variant="outline"
                className="h-11 md:h-9"
                // The new field takes the focus (react-hook-form's default).
                onClick={() => times.append({ value: "" })}
              >
                Add a time
              </Button>
            )}
          </div>
        ) : (
          <div className="space-y-2">
            <Label htmlFor="check-interval">How often</Label>
            <select
              id="check-interval"
              className="block h-11 rounded-md border bg-background px-3 text-base"
              aria-invalid={errors.interval ? true : undefined}
              aria-describedby={
                errors.interval ? "check-interval-error" : undefined
              }
              {...register("interval")}
            >
              {intervals.map((minutes) => (
                <option key={minutes} value={minutes}>
                  {intervalLabel(minutes)}
                </option>
              ))}
            </select>
            {errors.interval && (
              <p id="check-interval-error" className="text-sm text-destructive">
                {errors.interval.message}
              </p>
            )}
          </div>
        )}
      </fieldset>

      <Button
        type="submit"
        size="lg"
        className="h-11 w-full sm:w-auto"
        disabled={isSubmitting}
      >
        {isSubmitting && <Spinner aria-hidden="true" />}
        {isSubmitting ? "Saving…" : "Save schedule"}
      </Button>
      {/* Always present, even empty, so that screen readers notice what is put in it. */}
      <p role="status" className="text-sm font-medium empty:hidden">
        {isDirty ? "Not saved yet." : savedMessage}
      </p>
      {failure && (
        <Alert variant="destructive" role="alert">
          <AlertDescription>{failure}</AlertDescription>
        </Alert>
      )}
    </form>
  );
}

/** Asked before "Change it in Settings" drops unsaved changes (UX-070). */
function LeaveQuestion({ onStay }: { onStay: () => void }) {
  const stayButton = useRef<HTMLButtonElement>(null);
  // The safe choice has the focus when the question appears.
  useEffect(() => stayButton.current?.focus(), []);

  return (
    <div
      role="group"
      aria-label="Leave without saving?"
      aria-describedby="leave-question-detail"
      className="rounded-md bg-muted p-3"
    >
      <p id="leave-question-detail" className="text-sm">
        Your changes to the automatic checks are not saved yet. Leave without
        saving them?
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button asChild variant="outline" className="h-11 md:h-9">
          <Link href="/settings">Leave without saving</Link>
        </Button>
        <Button
          ref={stayButton}
          type="button"
          className="h-11 md:h-9"
          onClick={onStay}
        >
          Stay and keep editing
        </Button>
      </div>
    </div>
  );
}
