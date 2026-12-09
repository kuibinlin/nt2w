import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { fetchCurrentUser } from "@/features/accounts/current-user";
import { signInPathFor } from "@/features/accounts/sign-in-path";
import { AdminSections } from "@/features/admin/admin-sections";
import { JobsNotPermitted, JobsPage } from "@/features/admin/jobs-page";

export const metadata: Metadata = { title: "Admin jobs" };

/**
 * The Admin jobs page (spec §17.8, WI-026). Someone who is not an
 * administrator is told so at once; the API refuses them in any case.
 */
export default async function AdminJobsRoute() {
  const user = await fetchCurrentUser();
  // Never null here: the layout has sent anyone signed out to sign in.
  if (user === null) redirect(signInPathFor("/admin/jobs"));

  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Admin</h1>
      {user.role !== "admin" ? (
        <div className="mt-6">
          <JobsNotPermitted />
        </div>
      ) : (
        <>
          <AdminSections current="/admin/jobs" />
          <p className="mt-4 text-sm text-muted-foreground">
            What the background work is doing: alerts, the scheduler, the queue
            and recent failures. Refreshed every 30 seconds while this page is
            open.
          </p>
          <div className="mt-6">
            <JobsPage />
          </div>
        </>
      )}
    </>
  );
}
