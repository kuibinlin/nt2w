import { cookies } from "next/headers";

import type { components } from "@/shared/api/schema";
import { readServerConfig } from "@/shared/lib/config";

export type CurrentUser = components["schemas"]["Me"];

/**
 * The signed-in user, asked of the API with the browser's own cookie, or null
 * when nobody is signed in. For server components only: the API decides.
 */
export async function fetchCurrentUser(): Promise<CurrentUser | null> {
  // Reading the cookie first also tells Next.js that every page asking for
  // the user is built per request, never ahead of time.
  const cookie = (await cookies()).toString();
  const { apiInternalUrl } = readServerConfig(process.env);
  const response = await fetch(new URL("/me", apiInternalUrl), {
    headers: { cookie },
    cache: "no-store",
  });
  if (response.status === 401) return null;
  if (!response.ok) {
    throw new Error(`The API answered ${response.status} to GET /me`);
  }
  return (await response.json()) as CurrentUser;
}
