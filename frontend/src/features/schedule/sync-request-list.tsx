"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { HistoryIcon } from "lucide-react";
import Link from "next/link";

import {
  fetchSyncRequestPage,
  isUnfinished,
  syncRequestsKey,
} from "@/features/schedule/schedule-api";
import { SyncRequestItem } from "@/features/schedule/sync-request-item";
import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";
import { ErrorState } from "@/shared/ui/error-state";
import { LoadingState } from "@/shared/ui/loading-state";
import { Spinner } from "@/shared/ui/spinner";

// While a check is unfinished, the list is read again this often.
const REFRESH_WHILE_CHECKING_MS = 5000;

/**
 * The user's checks, newest first: first syncs, scheduled checks and checks
 * asked for. While one is unfinished the list keeps itself up to date, so its
 * progress shows without reloading (design brief, principle 5).
 */
export function SyncRequestList({ timezone }: { timezone: string }) {
  const requests = useInfiniteQuery({
    queryKey: syncRequestsKey,
    queryFn: ({ pageParam }) => fetchSyncRequestPage(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.next_cursor,
    refetchInterval: (query) =>
      query.state.data?.pages.some((page) =>
        page.items.some((request) => isUnfinished(request.status)),
      )
        ? REFRESH_WHILE_CHECKING_MS
        : false,
  });

  if (requests.isPending) {
    return <LoadingState label="Loading your recent checks…" />;
  }
  if (requests.isError && requests.data === undefined) {
    return (
      <ErrorState
        title="Your recent checks could not be loaded"
        description="Your checks still run. Try again; if it keeps failing, N2Watch may be restarting."
        action={
          <Button variant="outline" onClick={() => void requests.refetch()}>
            Try again
          </Button>
        }
      />
    );
  }

  const items = requests.data.pages.flatMap((page) => page.items);
  if (items.length === 0) {
    return (
      <EmptyState
        icon={<HistoryIcon />}
        title="No checks yet"
        description="When you follow a channel, its first sync appears here, then each scheduled check and each check you ask for."
        action={
          <Button asChild variant="outline" size="lg">
            <Link href="/channels">Go to Channels</Link>
          </Button>
        }
      />
    );
  }

  return (
    <>
      <ul className="mt-2 divide-y border-y">
        {items.map((request) => (
          <SyncRequestItem
            key={request.id}
            request={request}
            timezone={timezone}
          />
        ))}
      </ul>
      {requests.isFetchNextPageError && (
        <p role="alert" className="mt-4 text-sm text-destructive">
          More checks could not be loaded. Try again.
        </p>
      )}
      {requests.hasNextPage && (
        <Button
          variant="outline"
          size="lg"
          className="mt-4 w-full md:w-auto"
          disabled={requests.isFetchingNextPage}
          onClick={() => void requests.fetchNextPage()}
        >
          {requests.isFetchingNextPage && <Spinner aria-hidden="true" />}
          {requests.isFetchingNextPage
            ? "Loading more checks…"
            : "Show older checks"}
        </Button>
      )}
    </>
  );
}
