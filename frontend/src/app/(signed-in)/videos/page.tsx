import type { Metadata } from "next";

import { LibraryViews } from "@/features/library/library-views";
import { VideosPage } from "@/features/library/videos-page";

export const metadata: Metadata = { title: "All videos" };

export default function VideosRoute() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Feed</h1>
      <LibraryViews current="/videos" />
      <p className="mt-3 text-sm text-muted-foreground">
        Every video of the channels you follow, newest first.
      </p>
      <div className="mt-6">
        <VideosPage />
      </div>
    </>
  );
}
