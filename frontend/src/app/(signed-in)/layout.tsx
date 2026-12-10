import { headers } from "next/headers";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { fetchCurrentUser } from "@/features/accounts/current-user";
import {
  changePasswordPathFor,
  PAGE_PATH_HEADER,
  signInPathFor,
} from "@/features/accounts/sign-in-path";
import { PageShell } from "@/features/shell/page-shell";
import { TimeZoneProvider } from "@/shared/lib/time-zone";

import { QueryProvider } from "./query-provider";

/**
 * Every page but the Login, Request an account and Change password pages,
 * inside the shell, with the user's time zone for the dates they show.
 * Anyone the API does not know is sent to the Login page, and anyone who must
 * choose a new password to the Change password page; both are brought back
 * here afterwards.
 *
 * This is a convenience, not the access check: Next.js can render a page
 * without its layout. Each page gets its data from the API with the person's
 * own cookie, and the API decides what they may see.
 */
export default async function SignedInLayout({
  children,
}: {
  children: ReactNode;
}) {
  const user = await fetchCurrentUser();
  const pagePath = (await headers()).get(PAGE_PATH_HEADER) ?? "/";
  if (user === null) redirect(signInPathFor(pagePath));
  // The API refuses everything else until then (password_change_required).
  if (user.must_change_password) redirect(changePasswordPathFor(pagePath));
  return (
    <PageShell user={user}>
      <TimeZoneProvider timeZone={user.timezone}>
        <QueryProvider>{children}</QueryProvider>
      </TimeZoneProvider>
    </PageShell>
  );
}
