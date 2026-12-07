import { headers } from "next/headers";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { fetchCurrentUser } from "@/features/accounts/current-user";
import {
  PAGE_PATH_HEADER,
  signInPathFor,
} from "@/features/accounts/sign-in-path";
import { PageShell } from "@/features/shell/page-shell";

/**
 * Every page but the Login page: only for a signed-in user, inside the shell.
 * The API decides who is signed in; nobody is sent to the Login page, and
 * back here afterwards.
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
  return <PageShell user={user}>{children}</PageShell>;
}
