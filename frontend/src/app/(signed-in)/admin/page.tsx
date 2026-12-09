import { ShieldXIcon } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";

import { fetchCurrentUser } from "@/features/accounts/current-user";
import { signInPathFor } from "@/features/accounts/sign-in-path";
import { AccountList } from "@/features/admin/account-list";
import { AdminSections } from "@/features/admin/admin-sections";
import { fetchAccounts } from "@/features/admin/accounts";
import { CreateAccountForm } from "@/features/admin/create-account-form";
import { UnreferencedChannels } from "@/features/admin/unreferenced-channels";
import { WaitingAccounts } from "@/features/admin/waiting-accounts";
import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";

export const metadata: Metadata = { title: "Admin" };

/**
 * Accounts: those waiting for approval first, then everyone else, then a form
 * to create one (design brief T8); last, the channels no one follows, to purge
 * (WI-029). The API decides who may see it.
 */
export default async function AdminPage() {
  const [accounts, user] = await Promise.all([
    fetchAccounts(),
    fetchCurrentUser(),
  ]);

  // Never null here: the layout has sent anyone signed out to sign in.
  if (user === null) redirect(signInPathFor("/admin"));

  if (accounts === "not permitted") {
    return (
      <>
        <h1 className="text-2xl font-semibold tracking-tight">Admin</h1>
        <div className="mt-6">
          <EmptyState
            icon={<ShieldXIcon />}
            title="Only administrators can open this page"
            description="Administrators approve, create and reset accounts here. If your own account needs a change, ask one of them."
            action={
              <Button asChild size="lg">
                <Link href="/">Go to the feed</Link>
              </Button>
            }
          />
        </div>
      </>
    );
  }

  const waiting = accounts.filter((account) => account.status === "pending");
  const others = accounts.filter((account) => account.status !== "pending");

  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Admin</h1>
      <AdminSections current="/admin" />
      <p className="mt-4 text-sm text-muted-foreground">
        Approve requests, create accounts and decide who may sign in. Every
        change is recorded with your name.
      </p>

      <section aria-labelledby="waiting-heading" className="mt-8">
        <h2 id="waiting-heading" className="text-lg font-semibold">
          Waiting for approval
          {waiting.length > 0 && (
            <span className="text-muted-foreground"> ({waiting.length})</span>
          )}
        </h2>
        <WaitingAccounts accounts={waiting} />
      </section>

      <section aria-labelledby="accounts-heading" className="mt-10">
        <h2 id="accounts-heading" className="text-lg font-semibold">
          Accounts
        </h2>
        <AccountList accounts={others} currentUserId={user.id} />
      </section>

      <section aria-labelledby="create-heading" className="mt-10">
        <h2 id="create-heading" className="text-lg font-semibold">
          Create an account
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          It can sign in at once, with a temporary password you pass on.
        </p>
        <CreateAccountForm />
      </section>

      <section aria-labelledby="unreferenced-heading" className="mt-10">
        <UnreferencedChannels />
      </section>
    </>
  );
}
