"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import type { Account } from "@/features/admin/accounts";
import { administer } from "@/features/admin/administer";
import { formatDate } from "@/features/admin/dates";
import { Button } from "@/shared/ui/button";
import { Spinner } from "@/shared/ui/spinner";

/** Accounts that asked to join, oldest first, each approved or rejected in one action (T8). */
export function WaitingAccounts({ accounts }: { accounts: Account[] }) {
  if (accounts.length === 0) {
    return (
      <p className="mt-3 text-sm text-muted-foreground">
        No one is waiting. Requests for an account appear here.
      </p>
    );
  }
  return (
    <ul className="mt-3 divide-y border-y">
      {accounts.map((account) => (
        <WaitingAccount key={account.id} account={account} />
      ))}
    </ul>
  );
}

function WaitingAccount({ account }: { account: Account }) {
  const router = useRouter();
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  async function decide(decision: "approve" | "reject") {
    setBusy(decision);
    setFailure(null);
    const outcome = await administer<Account>(
      "POST",
      `/admin/accounts/${account.id}/${decision}`,
    );
    setBusy(null);
    if (!outcome.ok) {
      setFailure(outcome.message);
      return;
    }
    router.refresh();
  }

  return (
    <li className="flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <p className="font-medium [overflow-wrap:anywhere]">
          {account.username}
        </p>
        <p className="text-sm [overflow-wrap:anywhere] text-muted-foreground">
          {account.email}
        </p>
        <p className="text-sm text-muted-foreground">
          Asked on {formatDate(account.created_at)}
        </p>
        {failure && (
          <p role="alert" className="mt-2 text-sm text-destructive">
            {failure}
          </p>
        )}
      </div>
      <div className="flex shrink-0 gap-2">
        <Button
          className="h-11 flex-1 sm:flex-none"
          disabled={busy !== null}
          aria-label={`Approve ${account.username}`}
          onClick={() => void decide("approve")}
        >
          {busy === "approve" && <Spinner aria-hidden="true" />}
          Approve
        </Button>
        <Button
          variant="outline"
          className="h-11 flex-1 sm:flex-none"
          disabled={busy !== null}
          aria-label={`Reject ${account.username}`}
          onClick={() => void decide("reject")}
        >
          {busy === "reject" && <Spinner aria-hidden="true" />}
          Reject
        </Button>
      </div>
    </li>
  );
}
