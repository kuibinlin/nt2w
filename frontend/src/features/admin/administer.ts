import {
  failureMessage,
  readProblem,
  UNREACHABLE,
  type Problem,
} from "@/shared/api/problem";
import type { components } from "@/shared/api/schema";

type ProblemCode = components["schemas"]["ProblemCode"];

export type Outcome<T> =
  { ok: true; value: T } | { ok: false; message: string; problem: Problem };

// The API's own wording for these is written for people.
const explainedCodes = new Set<ProblemCode>([
  "invalid_state",
  "last_administrator",
  "account_taken",
  "not_found",
]);

/**
 * Send one administrative request to the API and say how it went, in words
 * an administrator can act on when it failed.
 */
export async function administer<T>(
  method: "POST" | "PUT",
  path: string,
  body?: unknown,
): Promise<Outcome<T>> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers:
        body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    return { ok: false, message: UNREACHABLE, problem: {} };
  }
  if (response.ok) {
    return { ok: true, value: (await response.json()) as T };
  }
  const problem = await readProblem(response);
  return {
    ok: false,
    message: failureMessage(problem, "That", explainedCodes),
    problem,
  };
}
