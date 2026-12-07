import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { ChangePasswordForm } from "@/features/accounts/change-password-form";
import { fetchCurrentUser } from "@/features/accounts/current-user";
import { SignOutButton } from "@/features/accounts/sign-out-button";
import {
  changePasswordPathFor,
  safeNextPath,
  signInPathFor,
} from "@/features/accounts/sign-in-path";

export const metadata: Metadata = { title: "Change password" };

/**
 * Outside the page shell, like the Login page: a person whose password an
 * administrator chose can do nothing else until they replace it, so the
 * navigation would lead nowhere.
 */
export default async function ChangePasswordPage({
  searchParams,
}: {
  searchParams: Promise<{ next?: string | string[] }>;
}) {
  const { next } = await searchParams;
  const nextPath = safeNextPath(typeof next === "string" ? next : undefined);
  const user = await fetchCurrentUser();
  if (user === null) redirect(signInPathFor(changePasswordPathFor(nextPath)));
  const forced = user.must_change_password;

  return (
    <main
      id="content"
      className="mx-auto w-full max-w-sm px-4 pt-12 pb-12 md:pt-24"
    >
      <p className="text-base font-semibold tracking-tight">N2Watch</p>
      <h1 className="mt-6 text-2xl font-semibold tracking-tight">
        {forced ? "Choose your own password" : "Change your password"}
      </h1>
      <p className="mt-2 text-sm text-muted-foreground">
        {forced
          ? `Signed in as ${user.username} with a temporary password from an administrator. Choose a password only you know to continue.`
          : `Signed in as ${user.username}. Changing your password signs you out on your other devices.`}
      </p>
      <div className="mt-8">
        <ChangePasswordForm forced={forced} next={nextPath} />
      </div>
      {forced && (
        <div className="mt-8 border-t pt-6">
          <SignOutButton />
        </div>
      )}
    </main>
  );
}
