"use client";

import { Button } from "@/shared/ui/button";
import { ErrorState } from "@/shared/ui/error-state";

/**
 * The reference Next.js gives an error from a Server Component, which its
 * server log carries too, or undefined for an error raised in the browser.
 */
function logReference(error: unknown): string | undefined {
  if (
    error instanceof Error &&
    "digest" in error &&
    typeof error.digest === "string"
  ) {
    return error.digest;
  }
  return undefined;
}

// What a page shows, inside the shell, when it fails while rendering. The
// error's message is not shown: in production it holds nothing useful to the
// user, and from the server only the reference.
export default function ErrorPage({
  error,
  retry,
}: {
  error: unknown;
  retry: () => void;
}) {
  const reference = logReference(error);
  const whatToTell = reference
    ? `quote the reference ${reference}`
    : "say what you were doing and when";

  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">
        Something went wrong
      </h1>
      <div className="mt-6">
        <ErrorState
          title="N2Watch could not show this page"
          description={`It may work if you try again. If it keeps happening, tell an administrator and ${whatToTell}.`}
          action={
            <Button size="lg" onClick={retry}>
              Try again
            </Button>
          }
        />
      </div>
    </>
  );
}
