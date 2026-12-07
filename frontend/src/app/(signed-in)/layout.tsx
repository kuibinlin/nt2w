import { headers } from "next/headers";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { fetchCurrentUser } from "@/features/accounts/current-user";
import {
  PAGE_PATH_HEADER,
  signInPathFor,
} from "@/features/accounts/sign-in-path";
import { PageShell } from "@/features/shell/page-shell";

import { QueryProvider } from "./query-provider";

/**
 * Every page but the Login page, inside the shell. Anyone the API does not
 * know is sent to the Login page, and brought back here afterwards.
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
  if (user === null) {
    redirect(signInPathFor((await headers()).get(PAGE_PATH_HEADER) ?? "/"));
  }
  return (
    <PageShell user={user}>
      <QueryProvider>{children}</QueryProvider>
    </PageShell>
  );
}
