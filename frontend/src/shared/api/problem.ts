import type { components } from "@/shared/api/schema";

export type Problem = Partial<components["schemas"]["Problem"]>;

/** The problem an API error answered with, or an empty one if its body is not JSON. */
export async function readProblem(response: Response): Promise<Problem> {
  return (await response.json().catch(() => ({}))) as Problem;
}

/**
 * What to tell a person when a request failed: the API's own explanation when
 * it is meant for people, otherwise a plain sentence and the request's
 * reference for an administrator.
 */
export function failureMessage(
  problem: Problem,
  whatFailed: string,
  explainedCodes: ReadonlySet<components["schemas"]["ProblemCode"]>,
): string {
  if (problem.code && explainedCodes.has(problem.code) && problem.detail) {
    return problem.detail;
  }
  const reference = problem.request_id
    ? ` If it keeps failing, give an administrator the reference ${problem.request_id}.`
    : "";
  return `${whatFailed} did not work. Try again.${reference}`;
}

/** The message a 422 answer gives for a body field: `username` finds the error for `body.username`. */
export function fieldError(
  problem: Problem,
  field: string,
): string | undefined {
  return problem.errors?.find((error) => error.field === `body.${field}`)
    ?.message;
}

export const UNREACHABLE =
  "NT2W could not be reached. Check your connection and try again.";

/** "Try again in 5 minutes.", from a 429 answer's Retry-After header. */
export function tryAgainIn(response: Response): string {
  const seconds = Number(response.headers.get("retry-after") ?? "0");
  const minutes = Math.max(1, Math.ceil(seconds / 60));
  return `Try again in ${minutes} minute${minutes === 1 ? "" : "s"}.`;
}
