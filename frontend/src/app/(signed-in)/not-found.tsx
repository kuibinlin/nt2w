import { CompassIcon } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";

export const metadata: Metadata = { title: "Page not found" };

// Also what a navigation entry shows until its page is built.
export default function NotFoundPage() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Page not found</h1>
      <div className="mt-6">
        <EmptyState
          icon={<CompassIcon />}
          title="Nothing at this address"
          description="The address may be mistyped, or this page has not been built yet."
          action={
            <Button asChild size="lg">
              <Link href="/">Go to the feed</Link>
            </Button>
          }
        />
      </div>
    </>
  );
}
