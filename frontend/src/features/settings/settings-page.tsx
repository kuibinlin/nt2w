"use client";

import { useQuery } from "@tanstack/react-query";

import {
  fetchPreferences,
  preferencesKey,
} from "@/features/settings/preferences-api";
import { PreferencesForm } from "@/features/settings/preferences-form";
import { Button } from "@/shared/ui/button";
import { ErrorState } from "@/shared/ui/error-state";
import { LoadingState } from "@/shared/ui/loading-state";

/** The signed-in user's own settings: their time zone and playback lead-in (spec section 11). */
export function SettingsPage() {
  const preferences = useQuery({
    queryKey: preferencesKey,
    queryFn: fetchPreferences,
  });

  if (preferences.isPending) {
    return <LoadingState label="Loading your settings…" />;
  }
  if (preferences.isError) {
    return (
      <ErrorState
        title="Your settings could not be loaded"
        description="Nothing has changed: your time zone and links stay as they were. Try again; if it keeps failing, N2Watch may be restarting."
        action={
          <Button variant="outline" onClick={() => void preferences.refetch()}>
            Try again
          </Button>
        }
      />
    );
  }
  return <PreferencesForm preferences={preferences.data} />;
}
