import type { components } from "@/shared/api/schema";

export type Problem = Partial<components["schemas"]["Problem"]>;

/** The API answered with an error: its status and its problem details (ADR-0002). */
export class ApiError extends Error {
  override name = "ApiError";

  constructor(
    readonly status: number,
    readonly problem: Problem,
  ) {
    super(problem.detail ?? `The API answered ${status}`);
  }
}

/**
 * Ask the API, from the browser, through this site's /api with the person's
 * own session cookie. Resolves with the parsed body (undefined for 204);
 * rejects with an ApiError when the API refuses, or with the browser's own
 * error when it cannot be reached at all.
 */
export async function apiRequest<T>(
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
  path: string,
  body?: unknown,
): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers:
      body === undefined ? undefined : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  if (!response.ok) {
    const problem = (await response.json().catch(() => ({}))) as Problem;
    throw new ApiError(response.status, problem);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
