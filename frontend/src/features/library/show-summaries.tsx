"use client";

import { useSyncExternalStore } from "react";

import { Label } from "@/shared/ui/label";
import { Switch } from "@/shared/ui/switch";

// Whether the Feed and All videos show each video's summary (UX-110): on
// unless the person turns it off. It is how this browser shows the lists, not
// a setting of the account, so the browser keeps it.
const STORAGE_KEY = "nt2w-show-summaries";
// Sent in this tab when the choice changes; "storage" covers other tabs.
const CHANGED = "nt2w-show-summaries-changed";

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(CHANGED, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(CHANGED, onChange);
  };
}

function summariesShown() {
  return localStorage.getItem(STORAGE_KEY) !== "off";
}

function showSummaries(shown: boolean) {
  localStorage.setItem(STORAGE_KEY, shown ? "on" : "off");
  window.dispatchEvent(new Event(CHANGED));
}

/** Whether the lists show summaries; on while the page is rendered on the server. */
export function useSummariesShown() {
  return useSyncExternalStore(subscribe, summariesShown, () => true);
}

/** The switch that shows or hides the summaries in both lists. */
export function SummariesSwitch() {
  const shown = useSummariesShown();
  return (
    <Label className="min-h-11 cursor-pointer">
      Summaries
      <Switch
        checked={shown}
        onCheckedChange={showSummaries}
        // The track when off must stand out from the page (3:1) in both themes,
        // which the component's own greys do not.
        className="data-[state=unchecked]:bg-muted-foreground dark:data-[state=unchecked]:bg-muted-foreground"
      />
    </Label>
  );
}
