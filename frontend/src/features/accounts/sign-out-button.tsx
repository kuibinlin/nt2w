"use client";

import { LogOutIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/shared/ui/button";

/**
 * Sign out, for pages outside the shell, whose Account menu has the same
 * action. A failure is said, not swallowed: on a shared computer, believing
 * you signed out when you did not is the failure that matters.
 */
export function SignOutButton() {
  const router = useRouter();
  const [failed, setFailed] = useState(false);

  async function signOut() {
    setFailed(false);
    const response = await fetch("/api/auth/logout", { method: "POST" }).catch(
      () => null,
    );
    if (!response?.ok) {
      setFailed(true);
      return;
    }
    router.replace("/login");
    router.refresh();
  }

  return (
    <div className="space-y-3">
      <Button
        type="button"
        variant="outline"
        size="lg"
        className="h-11 w-full"
        onClick={() => void signOut()}
      >
        <LogOutIcon aria-hidden="true" />
        Sign out instead
      </Button>
      {failed && (
        <p role="alert" className="text-sm text-destructive">
          You are still signed in: signing out did not work. Check your
          connection and try again.
        </p>
      )}
    </div>
  );
}
