import { Spinner } from "@/shared/ui/spinner";

/**
 * Shown while something takes a few seconds (not for waits under a second, and
 * not for background work, which shows its stage instead). The visible label
 * says what is loading and is what screen readers announce.
 */
export function LoadingState({ label }: { label: string }) {
  return (
    <div
      role="status"
      className="text-muted-foreground flex items-center justify-center gap-2 py-12 text-sm"
    >
      {/* Decorative here: the label beside it is announced instead. */}
      <Spinner role="presentation" aria-label={undefined} aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}
