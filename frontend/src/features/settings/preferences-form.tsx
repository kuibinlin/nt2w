"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useMemo, useState, useSyncExternalStore } from "react";
import { useForm, useWatch } from "react-hook-form";
import { z } from "zod";

import {
  failureMessage,
  preferencesKey,
  savePreferences,
  type Preferences,
} from "@/features/settings/preferences-api";
import { groupTimeZones } from "@/features/settings/time-zones";
import { ApiError } from "@/shared/api/request";
import { fieldError } from "@/shared/api/problem";
import { formatTimestamp } from "@/shared/lib/formatting";
import { placeLabel, utcOffset, zoneLabel } from "@/shared/lib/zone-names";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { fieldDescription, FormField } from "@/shared/ui/form-field";
import { Input } from "@/shared/ui/input";
import { Spinner } from "@/shared/ui/spinner";

// The specification's example moment (FR-14): a sentence said at 02:34.4.
const EXAMPLE_MOMENT_MS = 154_400;

interface PreferencesValues {
  timezone: string;
  leadIn: string;
}

function valuesOf(preferences: Preferences): PreferencesValues {
  return {
    timezone: preferences.timezone,
    leadIn: String(preferences.lead_in_seconds),
  };
}

function seconds(count: number) {
  return count === 1 ? "1 second" : `${count} seconds`;
}

function savedSentence(saved: Preferences) {
  const links =
    saved.lead_in_seconds === 0
      ? "links start at the moment itself"
      : `links start ${seconds(saved.lead_in_seconds)} before the moment`;
  return `Settings saved. Times are in ${zoneLabel(saved.timezone, new Date())}, and ${links}.`;
}

// A device's zone is read once per page: a change shows on the next visit.
function neverChanges() {
  return () => undefined;
}

/**
 * The zone this device is set to, or null while the page is drawn on the
 * server, which cannot know it.
 */
function useDeviceTimeZone(): string | null {
  return useSyncExternalStore(
    neverChanges,
    () => Intl.DateTimeFormat().resolvedOptions().timeZone,
    () => null,
  );
}

/**
 * The user's time zone and lead-in. The device's zone is suggested when it
 * differs from the one chosen; nothing changes until the form is saved, and
 * until then it says so. After saving, every page's dates are read again in
 * the new zone.
 */
export function PreferencesForm({ preferences }: { preferences: Preferences }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const save = useMutation({ mutationFn: savePreferences });
  const deviceTimeZone = useDeviceTimeZone();
  const [savedMessage, setSavedMessage] = useState("");
  const [failure, setFailure] = useState<string | null>(null);
  const maxLeadIn = preferences.max_lead_in_seconds;
  const leadInMessage = `Enter whole seconds, from 0 to ${maxLeadIn}.`;
  const {
    register,
    control,
    handleSubmit,
    reset,
    setError,
    setFocus,
    setValue,
    formState: { errors, isDirty, isSubmitting },
  } = useForm<PreferencesValues>({
    resolver: zodResolver(
      z.object({
        timezone: z.string().min(1, "Choose a time zone."),
        leadIn: z
          .string()
          .trim()
          .regex(/^\d+$/, leadInMessage)
          .refine((value) => Number(value) <= maxLeadIn, leadInMessage),
      }),
    ),
    defaultValues: valuesOf(preferences),
  });
  const timezone = useWatch({ control, name: "timezone" });
  const leadIn = useWatch({ control, name: "leadIn" });

  const offered = new Set(preferences.timezones);
  // Some 400 labels, each with an offset: worked out once, not per keystroke.
  const groups = useMemo(
    () => groupTimeZones(preferences.timezones, new Date()),
    [preferences.timezones],
  );
  // The operator's default, or an older name saved before, may not be offered.
  const savedButNotOffered = !offered.has(preferences.timezone);
  const suggested =
    deviceTimeZone !== null &&
    deviceTimeZone !== timezone &&
    offered.has(deviceTimeZone)
      ? deviceTimeZone
      : null;

  const leadInSeconds = /^\d+$/.test(leadIn.trim()) ? Number(leadIn) : null;
  const example =
    leadInSeconds !== null && leadInSeconds <= maxLeadIn
      ? ` With ${seconds(leadInSeconds)}, a sentence said at ${formatTimestamp(EXAMPLE_MOMENT_MS)} opens at ${formatTimestamp(Math.max(0, EXAMPLE_MOMENT_MS - leadInSeconds * 1000))}.`
      : "";
  // Until a user chooses, the operator's default applies: say so, not "yours".
  const isDefault =
    preferences.timezone_is_default && timezone === preferences.timezone;
  const zone = `${timezone} (${utcOffset(timezone, new Date())})`;
  const timezoneHint = `${isDefault ? `NT2W's default, ${zone}, until you choose yours.` : `${zone}.`} Your first syncs, check times, the dates you search and the dates on every page follow it.`;
  const leadInHint = `How much earlier than a moment playback starts, so that you hear what led up to it.${example}`;

  async function submit(values: PreferencesValues) {
    setFailure(null);
    try {
      const saved = await save.mutateAsync({
        timezone: values.timezone,
        lead_in_seconds: Number(values.leadIn),
      });
      reset(valuesOf(saved));
      queryClient.setQueryData(preferencesKey, saved);
      // Dates, the next check and playback links elsewhere follow the new
      // settings: read every other query again, and refresh the layout, which
      // holds the user's zone.
      void queryClient.invalidateQueries({
        predicate: (query) => query.queryKey[0] !== preferencesKey[0],
      });
      router.refresh();
      setSavedMessage(savedSentence(saved));
    } catch (error) {
      if (error instanceof ApiError && error.status === 422) {
        const zoneProblem = fieldError(error.problem, "timezone");
        const leadInProblem = fieldError(error.problem, "lead_in_seconds");
        if (leadInProblem) {
          setError("leadIn", { message: leadInProblem }, { shouldFocus: true });
        }
        // Set last, so that the first field refused is the one with the cursor.
        if (zoneProblem) {
          setError("timezone", { message: zoneProblem }, { shouldFocus: true });
        }
        if (zoneProblem || leadInProblem) return;
      }
      setFailure(failureMessage(error));
    }
  }

  return (
    <form
      noValidate
      onSubmit={(event) => void handleSubmit(submit)(event)}
      className="space-y-8"
    >
      <section aria-labelledby="timezone-heading" className="space-y-3">
        <h2 id="timezone-heading" className="text-lg font-semibold">
          Time zone
        </h2>
        <FormField
          id="timezone"
          label="Your time zone"
          hint={timezoneHint}
          error={errors.timezone?.message}
        >
          <select
            id="timezone"
            className="block h-11 w-full rounded-md border bg-background px-3 text-base sm:w-80"
            aria-invalid={errors.timezone ? true : undefined}
            aria-describedby={fieldDescription("timezone", {
              hint: timezoneHint,
              error: errors.timezone?.message,
            })}
            {...register("timezone")}
          >
            {savedButNotOffered && (
              <option value={preferences.timezone}>
                {preferences.timezone}
              </option>
            )}
            {groups.map((group) => (
              <optgroup key={group.area} label={group.area}>
                {group.zones.map((zone) => (
                  <option key={zone.name} value={zone.name}>
                    {zone.label}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </FormField>
        {suggested && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm">
            <p>This device is set to {zoneLabel(suggested, new Date())}.</p>
            <Button
              type="button"
              variant="outline"
              className="h-11 md:h-9"
              onClick={() => {
                setValue("timezone", suggested, {
                  shouldDirty: true,
                  shouldValidate: true,
                });
                // This button goes away once used: keep focus on the field.
                setFocus("timezone");
              }}
            >
              Use {placeLabel(suggested)}
            </Button>
          </div>
        )}
      </section>

      <section aria-labelledby="playback-heading" className="space-y-3">
        <h2 id="playback-heading" className="text-lg font-semibold">
          Playback links
        </h2>
        <FormField
          id="lead-in"
          label="Start before the moment, in seconds"
          hint={leadInHint}
          error={errors.leadIn?.message}
        >
          <Input
            id="lead-in"
            type="number"
            inputMode="numeric"
            enterKeyHint="done"
            min={0}
            max={maxLeadIn}
            step={1}
            className="h-11 w-24 md:text-base"
            aria-invalid={errors.leadIn ? true : undefined}
            aria-describedby={fieldDescription("lead-in", {
              hint: leadInHint,
              error: errors.leadIn?.message,
            })}
            {...register("leadIn")}
          />
        </FormField>
      </section>

      <div className="space-y-3">
        <Button
          type="submit"
          size="lg"
          className="h-11 w-full sm:w-auto"
          disabled={isSubmitting}
        >
          {isSubmitting && <Spinner aria-hidden="true" />}
          {isSubmitting ? "Saving…" : "Save settings"}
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
      </div>
    </form>
  );
}
