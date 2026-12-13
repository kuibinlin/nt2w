import type { ReactNode } from "react";

import { Label } from "@/shared/ui/label";

/**
 * A label, an optional hint, its input and the input's error. The input sets
 * `aria-describedby` to `fieldDescription(id, …)` so that both are read out.
 */
export function FormField({
  id,
  label,
  hint,
  error,
  children,
}: {
  id: string;
  label: string;
  hint?: string;
  error: string | undefined;
  children: ReactNode;
}) {
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      {/* Before the field, so that a phone keyboard never covers it (UX-022). */}
      {hint && (
        <p id={`${id}-hint`} className="text-sm text-muted-foreground">
          {hint}
        </p>
      )}
      {children}
      {error && (
        <p id={`${id}-error`} className="text-sm text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

/** The ids an input's `aria-describedby` should name: its hint and its error. */
export function fieldDescription(
  id: string,
  { hint, error }: { hint?: string; error?: string },
): string | undefined {
  const ids = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean);
  return ids.length > 0 ? ids.join(" ") : undefined;
}
