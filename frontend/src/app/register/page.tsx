import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";

import {
  fetchCurrentUser,
  fetchRegistrationOpen,
} from "@/features/accounts/current-user";
import { RegistrationForm } from "@/features/accounts/registration-form";

export const metadata: Metadata = { title: "Request an account" };

/** Anyone may open it (src/proxy.ts); the form appears only while registration is open. */
export default async function RegisterPage() {
  if ((await fetchCurrentUser()) !== null) redirect("/");
  const open = await fetchRegistrationOpen();

  return (
    <main
      id="content"
      className="mx-auto w-full max-w-sm px-4 pt-12 pb-12 md:pt-24"
    >
      <p className="text-base font-semibold tracking-tight">N2Watch</p>
      <h1 className="mt-6 text-2xl font-semibold tracking-tight">
        Request an account
      </h1>
      <p className="mt-2 text-sm text-muted-foreground">
        {open
          ? "An administrator approves each request before you can sign in."
          : "This N2Watch does not take requests for accounts. Ask an administrator to create one for you."}
      </p>
      {open && (
        <div className="mt-8">
          <RegistrationForm />
        </div>
      )}
      <p className="mt-8 text-sm">
        Already have an account?{" "}
        <Link
          href="/login"
          className="font-medium text-primary underline-offset-4 hover:underline"
        >
          Sign in
        </Link>
      </p>
    </main>
  );
}
