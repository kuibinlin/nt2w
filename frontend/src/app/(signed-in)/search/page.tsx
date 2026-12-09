import type { Metadata } from "next";

import { SearchPage } from "@/features/search/search-page";

export const metadata: Metadata = { title: "Search" };

export default function SearchRoute() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Search</h1>
      <p className="mt-1 text-sm text-muted-foreground">
        Find where something was said in the videos of the channels you follow,
        and play it from that moment.
      </p>
      <div className="mt-6">
        <SearchPage />
      </div>
    </>
  );
}
