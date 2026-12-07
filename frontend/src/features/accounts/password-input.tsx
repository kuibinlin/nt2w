"use client";

import { Eye, EyeOff } from "lucide-react";
import { useState, type ComponentProps } from "react";

import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";

/**
 * A password field with a button that shows what was typed, so that a long
 * passphrase can be checked before it is sent.
 */
export function PasswordInput({
  showLabel = "Show password",
  ...props
}: Omit<ComponentProps<typeof Input>, "type"> & { showLabel?: string }) {
  const [shown, setShown] = useState(false);
  return (
    <div className="relative">
      <Input
        type={shown ? "text" : "password"}
        autoCapitalize="none"
        autoCorrect="off"
        spellCheck={false}
        className="h-11 pr-12"
        {...props}
      />
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className="absolute inset-y-0 right-0 h-11 w-11"
        aria-label={showLabel}
        aria-pressed={shown}
        onClick={() => setShown((isShown) => !isShown)}
      >
        {shown ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
      </Button>
    </div>
  );
}
