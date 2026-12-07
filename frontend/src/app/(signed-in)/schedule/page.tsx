import type { Metadata } from "next";

import { SchedulePage } from "@/features/schedule/schedule-page";

export const metadata: Metadata = { title: "Schedule" };

export default function ScheduleRoute() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Schedule</h1>
      <p className="mt-1 text-sm text-muted-foreground">
        Choose when N2Watch checks the channels you follow for new videos, or
        check a date yourself. Only you see your schedule and your checks.
      </p>
      <div className="mt-6">
        <SchedulePage />
      </div>
    </>
  );
}
