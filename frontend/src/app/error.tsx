"use client";

import { Button } from "@/shared/ui/button";
import { ErrorState } from "@/shared/ui/error-state";

// What a page shows, inside the shell, when it fails while rendering. The error
// itself is not shown: in production it carries only a reference for the logs.
export default function ErrorPage({
  retry,
}: {
  error: unknown;
  retry: () => void;
}) {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">
        Something went wrong
      </h1>
      <div className="mt-6">
        <ErrorState
          title="This page could not be shown"
          description="Try again. If it keeps happening, tell an administrator."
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
