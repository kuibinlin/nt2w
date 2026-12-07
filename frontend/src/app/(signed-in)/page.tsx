import type { Metadata } from "next";
import Link from "next/link";

import { FeedPage } from "@/features/library/feed-page";

export const metadata: Metadata = { title: "Feed" };

export default function FeedRoute() {
  return (
    <>
      <div className="flex items-baseline justify-between gap-4">
        <h1 className="text-2xl font-semibold tracking-tight">Feed</h1>
        <Link
          href="/videos"
          className="inline-flex min-h-11 shrink-0 items-center text-sm font-medium text-primary underline underline-offset-4"
        >
          All videos
        </Link>
      </div>
      <p className="mt-1 text-sm text-muted-foreground">
        The last seven days from the channels you follow, newest first.
      </p>
      <div className="mt-4">
        <FeedPage />
      </div>
    </>
  );
}
