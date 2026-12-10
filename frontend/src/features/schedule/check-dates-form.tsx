"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm, useWatch, type UseFormRegisterReturn } from "react-hook-form";
import { cn } from "cn";
import { z } from "zod";

import {
  channelChoicesKey,
  failureMessage,
  fetchChannelChoices,
  requestSync,
  syncRequestsKey,
  type AcceptedSyncRequest,
} from "@/features/schedule/schedule-api";
import { ApiError } from "@/shared/api/request";
import { fieldError } from "@/shared/api/problem";
import { localDate } from "@/shared/lib/formatting";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { Label } from "@/shared/ui/label";
import { Spinner } from "@/shared/ui/spinner";

const ALL_CHANNELS = "all";

const DATE_CHOICES = [
  ["today", "Today"],
  ["yesterday", "Yesterday"],
  ["date", "Another date"],
  ["range", "Several dates"],
] as const;

const checkSchema = z
  .object({
    dates: z.enum(["today", "yesterday", "date", "range"]),
    fromDate: z.string(),
    toDate: z.string(),
    channel: z.string(),
  })
  .superRefine((values, context) => {
    if (values.dates !== "date" && values.dates !== "range") return;
    if (values.fromDate === "") {
      context.addIssue({
        code: "custom",
        path: ["fromDate"],
        message: "Choose a date.",
      });
    }
    if (values.dates === "range" && values.toDate === "") {
      context.addIssue({
        code: "custom",
        path: ["toDate"],
        message: "Choose the last date.",
      });
    }
  });

type CheckForm = z.infer<typeof checkSchema>;

/**
 * Ask for a past date or range, for one channel or all (design brief, T7).
 * The request returns at once; the check's progress appears under Recent
 * checks, so nobody waits on this page. Dates are the user's own time zone's.
 */
export function CheckDatesForm({
  timezone,
  onRequested,
}: {
  timezone: string;
  onRequested: (request: AcceptedSyncRequest) => void;
}) {
  const queryClient = useQueryClient();
  const channels = useQuery({
    queryKey: channelChoicesKey,
    queryFn: fetchChannelChoices,
  });
  const ask = useMutation({ mutationFn: requestSync });
  const [failure, setFailure] = useState<string | null>(null);
  const today = localDate(timezone);
  const {
    register,
    control,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<CheckForm>({
    resolver: zodResolver(checkSchema),
    defaultValues: {
      dates: "yesterday",
      fromDate: "",
      toDate: "",
      channel: ALL_CHANNELS,
    },
  });
  const dates = useWatch({ control, name: "dates" });

  async function submit(values: CheckForm) {
    setFailure(null);
    const yesterday = localDate(timezone, 1);
    const datesAsked: Record<CheckForm["dates"], [string, string]> = {
      today: [today, today],
      yesterday: [yesterday, yesterday],
      date: [values.fromDate, values.fromDate],
      range: [values.fromDate, values.toDate],
    };
    const [fromDate, toDate] = datesAsked[values.dates];
    try {
      const request = await ask.mutateAsync({
        from_date: fromDate,
        to_date: toDate,
        subscription_id:
          values.channel === ALL_CHANNELS ? null : values.channel,
      });
      onRequested(request);
      await queryClient.invalidateQueries({ queryKey: syncRequestsKey });
    } catch (error) {
      if (error instanceof ApiError && error.status === 422) {
        const fromProblem = fieldError(error.problem, "from_date");
        const toProblem = fieldError(error.problem, "to_date");
        if (values.dates === "date" || values.dates === "range") {
          if (toProblem) {
            // With a single date, one field holds both ends of the range.
            setError(
              values.dates === "range" ? "toDate" : "fromDate",
              { message: toProblem },
              { shouldFocus: true },
            );
          }
          // Set last, so that the earlier field gets the cursor.
          if (fromProblem) {
            setError(
              "fromDate",
              { message: fromProblem },
              { shouldFocus: true },
            );
          }
          if (fromProblem ?? toProblem) return;
        }
      }
      setFailure(failureMessage(error, "Asking for this check"));
    }
  }

  return (
    <form
      noValidate
      onSubmit={(event) => void handleSubmit(submit)(event)}
      className="space-y-5"
    >
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Which dates</legend>
        <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
          {DATE_CHOICES.map(([value, label]) => (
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
                {...register("dates")}
              />
              {label}
            </label>
          ))}
        </div>
      </fieldset>

      {(dates === "date" || dates === "range") && (
        <div className="flex flex-wrap gap-4">
          <DateField
            id="check-from"
            label={dates === "range" ? "From" : "Date"}
            max={today}
            error={errors.fromDate?.message}
            registration={register("fromDate")}
          />
          {dates === "range" && (
            <DateField
              id="check-to"
              label="To"
              max={today}
              error={errors.toDate?.message}
              registration={register("toDate")}
            />
          )}
        </div>
      )}

      <div className="space-y-2">
        <Label htmlFor="check-channel">Which channels</Label>
        <select
          id="check-channel"
          className="block h-11 w-full max-w-md rounded-md border bg-background px-3 text-base"
          aria-describedby="check-channel-hint"
          {...register("channel")}
        >
          <option value={ALL_CHANNELS}>All the channels you follow</option>
          {channels.data?.map((choice) => (
            <option key={choice.subscriptionId} value={choice.subscriptionId}>
              {choice.label}
            </option>
          ))}
        </select>
        <p id="check-channel-hint" className="text-sm text-muted-foreground">
          Paused channels are left out; resume one on the Channels page to check
          it.
        </p>
        {channels.isError && (
          <p className="text-sm text-muted-foreground">
            Your channels could not be listed; you can still check all of them.
          </p>
        )}
      </div>

      <Button
        type="submit"
        size="lg"
        className="h-11 w-full sm:w-auto"
        disabled={isSubmitting}
      >
        {isSubmitting && <Spinner aria-hidden="true" />}
        {isSubmitting ? "Asking…" : "Check for videos"}
      </Button>
      {failure && (
        <Alert variant="destructive" role="alert">
          <AlertDescription>{failure}</AlertDescription>
        </Alert>
      )}
    </form>
  );
}

function DateField({
  id,
  label,
  max,
  error,
  registration,
}: {
  id: string;
  label: string;
  max: string;
  error: string | undefined;
  registration: UseFormRegisterReturn;
}) {
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        type="date"
        max={max}
        className="h-11 w-44 md:text-base"
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        {...registration}
      />
      {error && (
        <p id={`${id}-error`} className="max-w-xs text-sm text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}
