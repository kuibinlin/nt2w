import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { fetchCurrentUser } from "@/features/accounts/current-user";
import { signInPathFor } from "@/features/accounts/sign-in-path";
import { AdminSections } from "@/features/admin/admin-sections";
import { NotPermitted } from "@/features/admin/not-permitted";
import { UnreferencedChannels } from "@/features/admin/unreferenced-channels";

export const metadata: Metadata = { title: "Admin channels" };

/**
 * The channels no one follows, to purge (WI-029, ADR-0019). Someone who is
 * not an administrator is told so at once; the API refuses them in any case.
 */
export default async function AdminChannelsRoute() {
  const user = await fetchCurrentUser();
  // Never null here: the layout has sent anyone signed out to sign in.
  if (user === null) redirect(signInPathFor("/admin/channels"));

  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Admin</h1>
      {user.role !== "admin" ? (
        <div className="mt-6">
          <NotPermitted description="Administrators purge the channels no one follows here. If a channel should go, tell one of them." />
        </div>
      ) : (
        <>
          <AdminSections current="/admin/channels" />
          <section aria-labelledby="unreferenced-heading" className="mt-8">
            <UnreferencedChannels />
          </section>
        </>
      )}
    </>
  );
}
