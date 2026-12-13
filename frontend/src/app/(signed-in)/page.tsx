import type { Metadata } from "next";

import { FeedPage } from "@/features/library/feed-page";
import { LibraryViews } from "@/features/library/library-views";
import { SummariesSwitch } from "@/features/library/show-summaries";

export const metadata: Metadata = { title: "Feed" };

export default function FeedRoute() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Feed</h1>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <LibraryViews current="/" />
        <SummariesSwitch />
      </div>
      <p className="mt-3 text-sm text-muted-foreground">
        The last seven days from the channels you follow, newest first.
        Summaries are written by a machine.
      </p>
      <div className="mt-4">
        <FeedPage />
      </div>
    </>
  );
}
