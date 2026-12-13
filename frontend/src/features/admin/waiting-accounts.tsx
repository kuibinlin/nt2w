"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import type { Account } from "@/features/admin/accounts";
import { administer } from "@/features/admin/administer";
import { formatDate } from "@/shared/lib/formatting";
import { useTimeZone } from "@/shared/lib/time-zone";
import { Button } from "@/shared/ui/button";
import { Spinner } from "@/shared/ui/spinner";

interface Decided {
  account: Account;
  outcome: string;
}

/**
 * Accounts that asked to join, oldest first, each approved or rejected in one
 * action (design brief T8). A decided account keeps its place, with the
 * outcome where its buttons were, so that the outcome is seen where the tap
 * was made and the next account's buttons do not move under the thumb
 * (UX-101).
 */
export function WaitingAccounts({ accounts }: { accounts: Account[] }) {
  // Kept here, not in the row: once the page is refreshed, the server no
  // longer lists a decided account.
  const [decided, setDecided] = useState<Decided[]>([]);
  const decidedIds = new Set(decided.map(({ account }) => account.id));
  const rows = [
    ...accounts
      .filter((account) => !decidedIds.has(account.id))
      .map((account) => ({ account, outcome: null })),
    ...decided,
  ].sort((one, other) =>
    one.account.created_at.localeCompare(other.account.created_at),
  );

  if (rows.length === 0) {
    return (
      <p className="mt-3 text-sm text-muted-foreground">
        No one is waiting. Requests for an account appear here.
      </p>
    );
  }
  return (
    <ul className="mt-3 divide-y border-y">
      {rows.map(({ account, outcome }) => (
        <WaitingAccount
          key={account.id}
          account={account}
          outcome={outcome}
          onDecided={(decision) =>
            setDecided((earlier) => [
              ...earlier,
              { account, outcome: decision },
            ])
          }
        />
      ))}
    </ul>
  );
}

function WaitingAccount({
  account,
  outcome,
  onDecided,
}: {
  account: Account;
  /** What was decided on this page, or null while the account waits. */
  outcome: string | null;
  onDecided: (outcome: string) => void;
}) {
  const router = useRouter();
  const timeZone = useTimeZone();
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  async function decide(decision: "approve" | "reject") {
    setBusy(decision);
    setFailure(null);
    const answer = await administer<Account>(
      "POST",
      `/admin/accounts/${account.id}/${decision}`,
    );
    setBusy(null);
    if (!answer.ok) {
      setFailure(answer.message);
      return;
    }
    onDecided(
      decision === "approve"
        ? `Approved ${account.username}: they can sign in now.`
        : `Rejected ${account.username}. Approve after all from their Actions below.`,
    );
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
          Asked on {formatDate(account.created_at, timeZone)}
        </p>
        {failure && (
          <p role="alert" className="mt-2 text-sm text-destructive">
            {failure}
          </p>
        )}
      </div>
      {outcome === null ? (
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
      ) : (
        <Decision text={outcome} />
      )}
    </li>
  );
}

/** The decision, the height of the buttons it replaces, with the keyboard focus. */
function Decision({ text }: { text: string }) {
  const sentence = useRef<HTMLParagraphElement>(null);
  // The button pressed is gone; the focus moves to what it did, which a
  // screen reader then reads.
  useEffect(() => sentence.current?.focus(), []);

  return (
    <p
      ref={sentence}
      tabIndex={-1}
      className="flex min-h-11 items-center text-sm font-medium [overflow-wrap:anywhere] sm:max-w-xs"
    >
      {text}
    </p>
  );
}
