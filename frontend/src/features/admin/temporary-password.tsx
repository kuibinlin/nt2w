"use client";

import { CopyIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/shared/ui/button";

/**
 * A temporary password, shown this once: the API keeps only its hash and
 * never returns it again (WI-010 C8).
 */
export function TemporaryPassword({
  username,
  password,
  onDone,
}: {
  username: string;
  password: string;
  onDone: () => void;
}) {
  const [copied, setCopied] = useState<"yes" | "unavailable" | null>(null);
  const heading = useRef<HTMLParagraphElement>(null);

  // A secret shown only once must not go unnoticed: focus brings it into view
  // and has it announced.
  useEffect(() => {
    heading.current?.focus();
  }, []);

  async function copy() {
    // The clipboard needs a secure page (HTTPS or this machine).
    if (!navigator.clipboard) {
      setCopied("unavailable");
      return;
    }
    await navigator.clipboard.writeText(password).then(
      () => setCopied("yes"),
      () => setCopied("unavailable"),
    );
  }

  return (
    <div className="space-y-3 rounded-lg border p-4">
      <p ref={heading} tabIndex={-1} className="font-medium outline-none">
        Temporary password for{" "}
        <span className="[overflow-wrap:anywhere]">{username}</span>
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <code
          aria-label={`Temporary password for ${username}`}
          className="rounded-md bg-muted px-3 py-2 font-mono text-base [overflow-wrap:anywhere] select-all"
        >
          {password}
        </code>
        <Button
          type="button"
          variant="outline"
          className="h-11"
          onClick={() => void copy()}
        >
          <CopyIcon aria-hidden="true" />
          Copy
        </Button>
      </div>
      <p role="status" className="text-sm">
        {copied === "yes" && "Copied."}
        {copied === "unavailable" &&
          "This browser cannot copy it here: select it and copy it yourself."}
      </p>
      <p className="text-sm text-muted-foreground">
        It will not be shown again: NT2W keeps no copy. Give it to {username}{" "}
        privately; they choose their own password when they sign in.
      </p>
      <Button type="button" variant="outline" className="h-11" onClick={onDone}>
        Done, I have passed it on
      </Button>
    </div>
  );
}
