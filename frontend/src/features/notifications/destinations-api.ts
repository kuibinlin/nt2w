import { infiniteQueryOptions } from "@tanstack/react-query";

import { apiRequest, ApiError } from "@/shared/api/request";
import {
  failureMessage as problemMessage,
  UNREACHABLE,
} from "@/shared/api/problem";
import type { components } from "@/shared/api/schema";

export type Destination = components["schemas"]["DestinationResponse"];
export type Platform = components["schemas"]["Platform"];
export type TestResult = components["schemas"]["DestinationTestResult"];
type DestinationList = components["schemas"]["DestinationList"];
type ProblemCode = components["schemas"]["ProblemCode"];

/** The query key of the signed-in user's destinations, read page by page. */
export const destinationsKey = ["notification-destinations"] as const;

function fetchDestinationPage(cursor: string | null) {
  const query = cursor ? `?cursor=${encodeURIComponent(cursor)}` : "";
  return apiRequest<DestinationList>(
    "GET",
    `/notification-destinations${query}`,
  );
}

/** The signed-in user's destinations, page by page; the page and the list share it. */
export const destinationsQuery = infiniteQueryOptions({
  queryKey: destinationsKey,
  queryFn: ({ pageParam }) => fetchDestinationPage(pageParam),
  initialPageParam: null as string | null,
  getNextPageParam: (lastPage) => lastPage.next_cursor,
});

export function addDestination(
  platform: Platform,
  name: string,
  fields: Record<string, string>,
) {
  return apiRequest<Destination>("POST", "/notification-destinations", {
    platform,
    name,
    fields,
  });
}

export function setDestinationEnabled(id: string, enabled: boolean) {
  return apiRequest<Destination>("PATCH", `/notification-destinations/${id}`, {
    enabled,
  });
}

export function removeDestination(id: string) {
  return apiRequest<undefined>("DELETE", `/notification-destinations/${id}`);
}

export function sendTestMessage(id: string) {
  return apiRequest<TestResult>(
    "POST",
    `/notification-destinations/${id}/test`,
  );
}

// The API's own wording for these is written for people.
const explainedCodes = new Set<ProblemCode>([
  "notifications_not_configured",
  "too_many_tests",
]);

/** What to tell the person when adding, testing, changing or removing did not work. */
export function failureMessage(error: unknown, attempted: string): string {
  if (!(error instanceof ApiError)) return UNREACHABLE;
  return problemMessage(error.problem, attempted, explainedCodes);
}
