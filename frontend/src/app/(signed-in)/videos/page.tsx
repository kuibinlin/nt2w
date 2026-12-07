import type { Metadata } from "next";

import { VideosPage } from "@/features/library/videos-page";

export const metadata: Metadata = { title: "Videos" };

export default function VideosRoute() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Videos</h1>
      <p className="mt-1 text-sm text-muted-foreground">
        Every video of the channels you follow, newest first.
      </p>
      <div className="mt-6">
        <VideosPage />
      </div>
    </>
  );
}
