import type { Metadata } from "next";

import { VideoDetailsPage } from "@/features/library/video-details-page";

// The title is the video's, which the page learns from the API in the browser.
export const metadata: Metadata = { title: "Video" };

export default async function VideoDetailsRoute({
  params,
}: {
  params: Promise<{ videoId: string }>;
}) {
  const { videoId } = await params;
  return <VideoDetailsPage videoId={videoId} />;
}
