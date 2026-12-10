"use client";

import { EllipsisIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import type { Account } from "@/features/admin/accounts";
import { administer } from "@/features/admin/administer";
import { formatDate } from "@/shared/lib/formatting";
import { useTimeZone } from "@/shared/lib/time-zone";
import { TemporaryPassword } from "@/features/admin/temporary-password";
import type { components } from "@/shared/api/schema";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/shared/ui/alert-dialog";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/shared/ui/dropdown-menu";
import { Spinner } from "@/shared/ui/spinner";

type AccountAction =
  | "approve"
  | "suspend"
  | "reactivate"
  | "make-administrator"
  | "remove-administrator"
  | "reset-password";

interface Confirmation {
  title: string;
  description: string;
  confirm: string;
  keep: string;
}

/** The accounts not waiting for approval, each with what an administrator may do to it. */
export function AccountList({
  accounts,
  currentUserId,
}: {
  accounts: Account[];
  currentUserId: string;
}) {
  return (
    <ul className="mt-3 divide-y border-y">
      {accounts.map((account) => (
        <AccountRow
          key={account.id}
          account={account}
          isYou={account.id === currentUserId}
        />
      ))}
    </ul>
  );
}

function AccountRow({ account, isYou }: { account: Account; isYou: boolean }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<AccountAction | null>(null);
  const [temporaryPassword, setTemporaryPassword] = useState<string | null>(
    null,
  );
  const name = account.username;
  const timeZone = useTimeZone();

  async function act(action: AccountAction) {
    setConfirming(null);
    setBusy(true);
    setFailure(null);
    const outcome = await send(account, action);
    setBusy(false);
    if (!outcome.ok) {
      setFailure(outcome.message);
      return;
    }
    if (outcome.temporaryPassword)
      setTemporaryPassword(outcome.temporaryPassword);
    router.refresh();
  }

  function choose(action: AccountAction) {
    if (confirmationFor(action, name, isYou)) setConfirming(action);
    else void act(action);
  }

  const confirmation = confirming && confirmationFor(confirming, name, isYou);

  return (
    <li className="space-y-3 py-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-medium [overflow-wrap:anywhere]">
            {name}
            {isYou && (
              <span className="font-normal text-muted-foreground"> (you)</span>
            )}
          </p>
          <p className="text-sm [overflow-wrap:anywhere] text-muted-foreground">
            {account.email}
          </p>
          <AccountBadges account={account} />
          <p className="mt-1 text-sm text-muted-foreground">
            {account.last_login_at
              ? `Last signed in on ${formatDate(account.last_login_at, timeZone)}`
              : "Never signed in"}
          </p>
        </div>
        <DropdownMenu modal={false}>
          <DropdownMenuTrigger asChild>
            <Button
              variant="outline"
              className="h-11 shrink-0"
              disabled={busy}
              aria-label={`Actions for ${name}`}
            >
              {busy ? (
                <Spinner aria-hidden="true" />
              ) : (
                <EllipsisIcon aria-hidden="true" />
              )}
              Actions
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="min-w-56">
            {actionsFor(account, isYou).map(({ action, label }) => (
              <DropdownMenuItem
                key={action}
                className="min-h-11 md:min-h-9"
                onSelect={() => choose(action)}
              >
                {label}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
      {failure && (
        <p role="alert" className="text-sm text-destructive">
          {failure}
        </p>
      )}
      {temporaryPassword && (
        <TemporaryPassword
          username={name}
          password={temporaryPassword}
          onDone={() => setTemporaryPassword(null)}
        />
      )}
      <AlertDialog
        open={confirmation !== null}
        onOpenChange={(open) => {
          if (!open) setConfirming(null);
        }}
      >
        {confirmation && confirming && (
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>{confirmation.title}</AlertDialogTitle>
              <AlertDialogDescription>
                {confirmation.description}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel className="h-11">
                {confirmation.keep}
              </AlertDialogCancel>
              <AlertDialogAction
                className="h-11"
                onClick={() => void act(confirming)}
              >
                {confirmation.confirm}
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        )}
      </AlertDialog>
    </li>
  );
}

function AccountBadges({ account }: { account: Account }) {
  const badges = [
    account.role === "admin" && "Administrator",
    account.status === "suspended" && "Suspended",
    account.status === "rejected" && "Rejected",
    account.status === "active" &&
      account.must_change_password &&
      "Has a temporary password",
  ].filter((badge): badge is string => Boolean(badge));
  if (badges.length === 0) return null;
  return (
    <p className="mt-1.5 flex flex-wrap gap-1.5">
      {badges.map((badge) => (
        <Badge key={badge} variant="secondary">
          {badge}
        </Badge>
      ))}
    </p>
  );
}

function actionsFor(
  account: Account,
  isYou: boolean,
): { action: AccountAction; label: string }[] {
  const byStatus: Record<
    components["schemas"]["UserStatus"],
    { action: AccountAction; label: string }[]
  > = {
    active: [{ action: "suspend", label: "Suspend" }],
    suspended: [{ action: "reactivate", label: "Reactivate" }],
    rejected: [{ action: "approve", label: "Approve after all" }],
    pending: [],
  };
  return [
    ...byStatus[account.status],
    account.role === "admin"
      ? { action: "remove-administrator", label: "Remove administrator role" }
      : { action: "make-administrator", label: "Make administrator" },
    // Not for one's own account: a reset ends every session, this one too, and
    // the temporary password would vanish with the page. Change password instead.
    ...(isYou
      ? []
      : [{ action: "reset-password" as const, label: "Reset password" }]),
  ];
}

/** What a change that is hard to undo will do, asked once; null for one that is easy to undo. */
function confirmationFor(
  action: AccountAction,
  name: string,
  isYou: boolean,
): Confirmation | null {
  switch (action) {
    case "suspend":
      return {
        title: isYou ? "Suspend your own account?" : `Suspend ${name}?`,
        description: `${isYou ? "You are" : `${name} is`} signed out everywhere at once and cannot sign in until an administrator reactivates the account.`,
        confirm: `Suspend ${name}`,
        keep: "Keep active",
      };
    case "make-administrator":
      return {
        title: `Make ${name} an administrator?`,
        description: `${name} will be able to approve, suspend and reset any account, including yours.`,
        confirm: `Make ${name} an administrator`,
        keep: "Keep as a regular user",
      };
    case "remove-administrator":
      return isYou
        ? {
            title: "Remove your own administrator role?",
            description:
              "You will no longer see this page. Only another administrator can give the role back.",
            confirm: "Remove my administrator role",
            keep: "Stay an administrator",
          }
        : null;
    case "reset-password":
      return {
        title: `Reset the password of ${name}?`,
        description: `${name} is signed out everywhere at once. You get a temporary password to pass on, which must be changed at the next sign-in.`,
        confirm: "Reset password",
        keep: "Keep the password",
      };
    default:
      return null;
  }
}

async function send(
  account: Account,
  action: AccountAction,
): Promise<
  { ok: true; temporaryPassword?: string } | { ok: false; message: string }
> {
  const path = `/admin/accounts/${account.id}`;
  switch (action) {
    case "make-administrator":
    case "remove-administrator":
      return administer<Account>("PUT", `${path}/role`, {
        role: action === "make-administrator" ? "admin" : "user",
      });
    case "reset-password": {
      const outcome = await administer<
        components["schemas"]["TemporaryPassword"]
      >("POST", `${path}/reset-password`);
      return outcome.ok
        ? { ok: true, temporaryPassword: outcome.value.temporary_password }
        : outcome;
    }
    default:
      return administer<Account>("POST", `${path}/${action}`);
  }
}
