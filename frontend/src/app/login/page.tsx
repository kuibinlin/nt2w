import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";

import {
  fetchCurrentUser,
  fetchRegistrationOpen,
} from "@/features/accounts/current-user";
import { LoginForm } from "@/features/accounts/login-form";
import { safeNextPath } from "@/features/accounts/sign-in-path";

export const metadata: Metadata = { title: "Sign in" };

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ next?: string | string[] }>;
}) {
  const { next } = await searchParams;
  const nextPath = safeNextPath(typeof next === "string" ? next : undefined);
  if ((await fetchCurrentUser()) !== null) redirect(nextPath);
  const registrationOpen = await fetchRegistrationOpen();

  return (
    <main
      id="content"
      className="mx-auto w-full max-w-sm px-4 pt-12 pb-12 md:pt-24"
    >
      <p className="text-base font-semibold tracking-tight">N2Watch</p>
      <h1 className="mt-6 text-2xl font-semibold tracking-tight">Sign in</h1>
      <p className="mt-2 text-sm text-muted-foreground">
        {nextPath === "/" ? "" : "Sign in to see the page you opened. "}
        {registrationOpen
          ? "Use the username and password you chose, or the ones an administrator gave you."
          : "An administrator gives you your username and password."}
      </p>
      <div className="mt-8">
        <LoginForm next={nextPath} />
      </div>
      {registrationOpen && (
        <p className="mt-8 text-sm">
          No account yet?{" "}
          <Link
            href="/register"
            className="font-medium text-primary underline-offset-4 hover:underline"
          >
            Request an account
          </Link>
        </p>
      )}
    </main>
  );
}
