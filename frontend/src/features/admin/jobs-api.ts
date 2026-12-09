import { apiRequest } from "@/shared/api/request";
import type { components } from "@/shared/api/schema";

export type JobsOverview = components["schemas"]["JobsOverviewResponse"];
export type JobStage = components["schemas"]["JobStage"];

/** The query key of the Admin jobs overview. */
export const jobsOverviewKey = ["admin-jobs"] as const;

/** How often the page asks again while it is open. */
export const REFRESH_EVERY_MS = 30_000;

export function fetchJobsOverview() {
  return apiRequest<JobsOverview>("GET", "/admin/jobs");
}

/** Each stage in the words of the pipeline as people see it (design brief, T4). */
export const STAGE_NAMES: Record<JobStage, string> = {
  noop: "No-op",
  discovery: "Discovery",
  process_video: "Download and transcription",
  summarise_video: "Summary",
  delivery: "Notification",
};
