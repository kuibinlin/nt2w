"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { SearchXIcon } from "lucide-react";
import { useSearchParams } from "next/navigation";

import { SearchForm } from "@/features/search/search-form";
import { SearchResult } from "@/features/search/search-result";
import {
  fetchSearchPage,
  type SearchRequest,
  searchAddress,
  searchKey,
  searchRequestFrom,
} from "@/features/search/search-api";
import { ApiError } from "@/shared/api/request";
import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";
import { ErrorState } from "@/shared/ui/error-state";
import { LoadingState } from "@/shared/ui/loading-state";
import { Spinner } from "@/shared/ui/spinner";

/**
 * The Search page (spec section 11, design brief T2): a word or phrase, and
 * the videos of the channels the user follows that contain it, newest first.
 * The search and its filters live in the address (`/search?q=…&channel=…`),
 * so that back, reload and a copied link return to the same results.
 */
export function SearchPage() {
  const request = searchRequestFrom(useSearchParams());

  function search(next: SearchRequest) {
    // Next.js keeps useSearchParams in step with the browser's history.
    window.history.pushState(null, "", searchAddress(next));
  }

  return (
    <div className="space-y-6">
      {/* A new key when the address changes (back, a new search) refills the fields from it. */}
      <SearchForm
        key={searchAddress(request)}
        request={request}
        onSearch={search}
      />
      {request.q.trim() && (
        <SearchResults
          request={request}
          removeFilters={() =>
            search({ ...request, channel: null, from: null, to: null })
          }
        />
      )}
    </div>
  );
}

function SearchResults({
  request,
  removeFilters,
}: {
  request: SearchRequest;
  removeFilters: () => void;
}) {
  const results = useInfiniteQuery({
    queryKey: searchKey(request),
    queryFn: ({ pageParam }) => fetchSearchPage(request, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.next_cursor,
    // A refused or timed-out search fails the same way again.
    retry: false,
  });
  const hasFilters = Boolean(request.channel ?? request.from ?? request.to);

  if (results.isPending) {
    return <LoadingState label="Searching…" />;
  }
  if (results.isError && results.data === undefined) {
    return (
      <ErrorState
        title="The search did not run"
        description={searchFailure(results.error)}
        action={
          <Button variant="outline" onClick={() => void results.refetch()}>
            Try again
          </Button>
        }
      />
    );
  }

  const videos = results.data.pages.flatMap((page) => page.videos);
  if (videos.length === 0) {
    return (
      <EmptyState
        icon={<SearchXIcon />}
        title={`Nothing found for “${request.q.trim()}”`}
        description={
          hasFilters
            ? "No video matches this search with these filters. Remove the filters, or try fewer words."
            : "No transcript, title or summary of the channels you follow contains this text. Check the spelling, or try fewer words."
        }
        action={
          hasFilters ? (
            <Button variant="outline" size="lg" onClick={removeFilters}>
              Remove the filters
            </Button>
          ) : null
        }
      />
    );
  }
  // Read once per render, so that every result's age is counted from the same moment.
  const now = new Date();

  return (
    <section aria-labelledby="search-results-heading">
      <h2 id="search-results-heading" className="sr-only">
        Results
      </h2>
      <p role="status" className="text-sm text-muted-foreground">
        {videos.length === 1 ? "1 video" : `${videos.length} videos`}
        {results.hasNextPage ? " so far" : ""}, newest first.
      </p>
      <ol className="mt-2 divide-y border-y">
        {videos.map((video) => (
          <SearchResult key={video.youtube_video_id} video={video} now={now} />
        ))}
      </ol>
      {results.isFetchNextPageError && (
        <p role="alert" className="mt-4 text-sm text-destructive">
          More results could not be loaded. {searchFailure(results.error)}
        </p>
      )}
      {results.hasNextPage ? (
        <Button
          variant="outline"
          size="lg"
          className="mt-4 w-full md:w-auto"
          disabled={results.isFetchingNextPage}
          onClick={() => void results.fetchNextPage()}
        >
          {results.isFetchingNextPage && <Spinner aria-hidden="true" />}
          {results.isFetchingNextPage
            ? "Loading older videos…"
            : "Show older videos"}
        </Button>
      ) : (
        <p className="mt-6 text-center text-sm text-muted-foreground">
          That is every video that matches.
        </p>
      )}
    </section>
  );
}

/** What went wrong, in the API's words when it gave a reason (a refused or too slow search). */
function searchFailure(error: Error | null): string {
  if (
    error instanceof ApiError &&
    error.status !== 500 &&
    error.problem.detail
  ) {
    return error.problem.detail;
  }
  return "Try again; if it keeps failing, N2Watch may be restarting.";
}
