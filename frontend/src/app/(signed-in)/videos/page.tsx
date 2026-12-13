import type { Metadata } from "next";

import { LibraryViews } from "@/features/library/library-views";
import { SummariesSwitch } from "@/features/library/show-summaries";
import { VideosPage } from "@/features/library/videos-page";

export const metadata: Metadata = { title: "All videos" };

export default function VideosRoute() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Feed</h1>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <LibraryViews current="/videos" />
        <SummariesSwitch />
      </div>
      <p className="mt-3 text-sm text-muted-foreground">
        Every video of the channels you follow, newest first. Summaries are
        written by a machine.
      </p>
      <div className="mt-6">
        <VideosPage />
      </div>
    </>
  );
}
