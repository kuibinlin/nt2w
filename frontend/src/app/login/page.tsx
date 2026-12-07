import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { fetchCurrentUser } from "@/features/accounts/current-user";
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

  return (
    <main
      id="content"
      className="mx-auto w-full max-w-sm px-4 pt-12 pb-12 md:pt-24"
    >
      <p className="text-base font-semibold tracking-tight">N2Watch</p>
      <h1 className="mt-6 text-2xl font-semibold tracking-tight">Sign in</h1>
      <p className="mt-2 text-sm text-muted-foreground">
        {nextPath === "/"
          ? "An administrator gives you your username and password."
          : "Sign in to see the page you opened. An administrator gives you your username and password."}
      </p>
      <div className="mt-8">
        <LoginForm next={nextPath} />
      </div>
    </main>
  );
}
