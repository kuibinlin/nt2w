import type { Metadata } from "next";

import { FeedPage } from "@/features/library/feed-page";
import { LibraryViews } from "@/features/library/library-views";

export const metadata: Metadata = { title: "Feed" };

export default function FeedRoute() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Feed</h1>
      <LibraryViews current="/" />
      <p className="mt-3 text-sm text-muted-foreground">
        The last seven days from the channels you follow, newest first.
      </p>
      <div className="mt-4">
        <FeedPage />
      </div>
    </>
  );
}
