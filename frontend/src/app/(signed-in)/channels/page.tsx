import type { Metadata } from "next";

import { ChannelsPage } from "@/features/channels/channels-page";

export const metadata: Metadata = { title: "Channels" };

export default function ChannelsRoute() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Channels</h1>
      <p className="mt-1 text-sm text-muted-foreground">
        Only you see the channels you follow.
      </p>
      <div className="mt-6">
        <ChannelsPage />
      </div>
    </>
  );
}
