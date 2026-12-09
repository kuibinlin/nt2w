"use client";

import {
  keepPreviousData,
  useInfiniteQuery,
  useQuery,
} from "@tanstack/react-query";
import { SearchXIcon, TvMinimalPlayIcon } from "lucide-react";
import Link from "next/link";

import { SEARCH_QUERY_ID, SearchForm } from "@/features/search/search-form";
import { SearchResult } from "@/features/search/search-result";
import {
  fetchSearchPage,
  hasFilters,
  type SearchRequest,
  searchKey,
} from "@/features/search/search-api";
import { useSearchAddress } from "@/features/search/use-search-address";
import {
  fetchFollowedChannels,
  followedChannelsKey,
} from "@/shared/api/followed-channels";
import { ApiError } from "@/shared/api/request";
import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";
import { ErrorState } from "@/shared/ui/error-state";
import { LoadingState } from "@/shared/ui/loading-state";
import { Spinner } from "@/shared/ui/spinner";

/**
 * The Search page (spec section 11, design brief T2): a word or phrase, and
 * the videos of the channels the user follows that contain it, newest first.
 * Results follow the typing, once it pauses. The search and its filters live
 * in the address (`/search?q=…&channel=…`), so that back, reload and a copied
 * link return to the same results.
 */
export function SearchPage() {
  const { request, formKey, searchFromForm, searchFromOutsideForm } =
    useSearchAddress();

  return (
    <div className="space-y-6">
      {/* A new key when the address changes from outside the form (back, "Remove the filters") refills the fields from it. */}
      <SearchForm key={formKey} request={request} onSearch={searchFromForm} />
      {request.q.trim() && (
        <SearchResults
          request={request}
          removeFilters={() =>
            searchFromOutsideForm({
              ...request,
              channel: null,
              from: null,
              to: null,
            })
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
    // While the next search runs, the last results stay, so that the list
    // does not flash empty at every pause in the typing.
    placeholderData: keepPreviousData,
  });
  const followed = useQuery({
    queryKey: followedChannelsKey,
    queryFn: fetchFollowedChannels,
  });
  const filtered = hasFilters(request);

  if (followed.data?.length === 0) {
    return (
      <EmptyState
        icon={<TvMinimalPlayIcon />}
        title="Follow a channel to search its videos"
        description="Search looks in the videos of the YouTube channels you follow. You follow none yet, or every one is paused."
        action={
          <Button asChild size="lg">
            <Link href="/channels">Follow a channel</Link>
          </Button>
        }
      />
    );
  }
  if (results.isPending) {
    return <LoadingState label="Searching…" />;
  }
  if (results.isError && results.data === undefined) {
    const failure = describeFailure(results.error);
    return (
      <ErrorState
        title={failure.title}
        description={failure.detail}
        action={
          failure.canRetry ? (
            <Button variant="outline" onClick={() => void results.refetch()}>
              Try again
            </Button>
          ) : (
            <Button variant="outline" onClick={focusTheQuery}>
              Change the search
            </Button>
          )
        }
      />
    );
  }

  const isEarlierSearch = results.isPlaceholderData;
  const videos = results.data.pages.flatMap((page) => page.videos);
  if (videos.length === 0 && isEarlierSearch) {
    return <LoadingState label="Searching…" />;
  }
  if (videos.length === 0) {
    return (
      <EmptyState
        icon={<SearchXIcon />}
        title={`Nothing found for “${request.q.trim()}”`}
        description={
          filtered
            ? "No video matches this search with these filters. Remove the filters, or try fewer words."
            : "No transcript, title or summary of the channels you follow contains this text. A video still waiting for its transcript is searched by its title only. Try fewer words."
        }
        action={
          filtered ? (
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
    <section
      aria-labelledby="search-results-heading"
      aria-busy={isEarlierSearch}
    >
      <h2 id="search-results-heading" className="sr-only">
        Results
      </h2>
      <p role="status" className="text-sm text-muted-foreground">
        {resultCount(videos.length, results.hasNextPage)}
      </p>
      {/* An earlier search's results fade only if the next one takes a while: a quick search should not flicker. */}
      <ol
        className={
          isEarlierSearch
            ? "mt-2 divide-y border-y opacity-60 transition-opacity delay-300 motion-reduce:duration-0"
            : "mt-2 divide-y border-y"
        }
      >
        {videos.map((video) => (
          <SearchResult key={video.youtube_video_id} video={video} now={now} />
        ))}
      </ol>
      {results.isFetchNextPageError && (
        <p role="alert" className="mt-4 text-sm text-destructive">
          More results could not be loaded.{" "}
          {describeFailure(results.error).detail}
        </p>
      )}
      {results.hasNextPage ? (
        <Button
          variant="outline"
          size="lg"
          className="mt-4 w-full md:w-auto"
          disabled={results.isFetchingNextPage || isEarlierSearch}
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

function resultCount(shown: number, olderFollow: boolean): string {
  if (olderFollow)
    return `The ${shown} newest videos that match; older ones follow.`;
  return shown === 1
    ? "1 video matches."
    : `${shown} videos match, newest first.`;
}

function focusTheQuery() {
  document.getElementById(SEARCH_QUERY_ID)?.focus();
}

/** What went wrong, in the API's words when it gave a reason, and whether the same search could work next time. */
function describeFailure(error: Error | null): {
  title: string;
  detail: string;
  canRetry: boolean;
} {
  if (error instanceof ApiError && error.problem.detail) {
    if (error.problem.code === "search_timed_out") {
      return {
        title: "This search took too long",
        detail: error.problem.detail,
        canRetry: false,
      };
    }
    if (error.problem.code === "too_many_requests") {
      return {
        title: "Wait a moment before searching again",
        detail: error.problem.detail,
        canRetry: true,
      };
    }
    if (error.status < 500) {
      return {
        title: "This search cannot be run",
        detail: error.problem.detail,
        canRetry: false,
      };
    }
  }
  return {
    title: "The search did not run",
    detail: "Try again; if it keeps failing, NT2W may be restarting.",
    canRetry: true,
  };
}
