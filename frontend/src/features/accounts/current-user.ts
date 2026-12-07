import type { components } from "@/shared/api/schema";
import { getFromApi } from "@/shared/api/server";

export type CurrentUser = components["schemas"]["Me"];

/**
 * The signed-in user, asked of the API with the browser's own cookie, or null
 * when nobody is signed in. For server components only: the API decides.
 */
export async function fetchCurrentUser(): Promise<CurrentUser | null> {
  const response = await getFromApi("/me");
  if (response.status === 401) return null;
  if (!response.ok) {
    throw new Error(`The API answered ${response.status} to GET /me`);
  }
  return (await response.json()) as CurrentUser;
}

/** Whether people may ask for an account (N2WATCH_SELF_REGISTRATION). */
export async function fetchRegistrationOpen(): Promise<boolean> {
  const response = await getFromApi("/auth/registration");
  if (!response.ok) {
    throw new Error(
      `The API answered ${response.status} to GET /auth/registration`,
    );
  }
  const registration =
    (await response.json()) as components["schemas"]["Registration"];
  return registration.open;
}
