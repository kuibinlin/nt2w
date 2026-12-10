import { ShieldXIcon } from "lucide-react";
import Link from "next/link";

import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";

/** What an Admin page shows someone who is not an administrator; `description` says what the page is for. */
export function NotPermitted({ description }: { description: string }) {
  return (
    <EmptyState
      icon={<ShieldXIcon />}
      title="Only administrators can open this page"
      description={description}
      action={
        <Button asChild size="lg">
          <Link href="/">Go to the feed</Link>
        </Button>
      }
    />
  );
}
