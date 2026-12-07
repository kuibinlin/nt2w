"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { TvIcon } from "lucide-react";
import { useRef } from "react";

import { SubscriptionItem } from "@/features/channels/subscription-item";
import {
  fetchSubscriptionPage,
  subscriptionsKey,
} from "@/features/channels/subscriptions-api";
import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";
import { ErrorState } from "@/shared/ui/error-state";
import { LoadingState } from "@/shared/ui/loading-state";
import { Spinner } from "@/shared/ui/spinner";

/**
 * The channels the signed-in user follows, newest first, a page at a time.
 * `onAddFirst` takes the person to the field that adds one.
 */
export function SubscriptionList({
  onAnnounce,
  onAddFirst,
}: {
  onAnnounce: (message: string) => void;
  onAddFirst: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const subscriptions = useInfiniteQuery({
    queryKey: subscriptionsKey,
    queryFn: ({ pageParam }) => fetchSubscriptionPage(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.next_cursor,
  });

  if (subscriptions.isPending) {
    return <LoadingState label="Loading your channels…" />;
  }
  if (subscriptions.isError && subscriptions.data === undefined) {
    return (
      <ErrorState
        title="Your channels could not be loaded"
        description="Nothing has changed. Try again; if it keeps failing, N2Watch may be restarting."
        action={
          <Button
            variant="outline"
            onClick={() => void subscriptions.refetch()}
          >
            Try again
          </Button>
        }
      />
    );
  }

  const items = subscriptions.data.pages.flatMap((page) => page.items);
  if (items.length === 0) {
    return (
      <EmptyState
        icon={<TvIcon />}
        title="No channels yet"
        description="Follow a channel and summaries of its new videos will appear in your feed."
        action={
          <Button size="lg" variant="outline" onClick={onAddFirst}>
            Add your first channel
          </Button>
        }
      />
    );
  }

  function announceRemoval(message: string) {
    onAnnounce(message);
    // The row and its buttons are gone; keep the keyboard in the list.
    heading.current?.focus();
  }

  return (
    <section aria-labelledby="following-heading">
      <h2
        id="following-heading"
        ref={heading}
        tabIndex={-1}
        className="text-lg font-semibold"
      >
        Following
      </h2>
      <ul className="mt-2 divide-y border-y">
        {items.map((subscription) => (
          <SubscriptionItem
            key={subscription.id}
            subscription={subscription}
            onAnnounce={onAnnounce}
            onRemoved={announceRemoval}
          />
        ))}
      </ul>
      {subscriptions.isFetchNextPageError && (
        <p role="alert" className="mt-4 text-sm text-destructive">
          More channels could not be loaded. Try again.
        </p>
      )}
      {subscriptions.hasNextPage && (
        <Button
          variant="outline"
          size="lg"
          className="mt-4 w-full md:w-auto"
          disabled={subscriptions.isFetchingNextPage}
          onClick={() => void subscriptions.fetchNextPage()}
        >
          {subscriptions.isFetchingNextPage && <Spinner aria-hidden="true" />}
          {subscriptions.isFetchingNextPage
            ? "Loading more channels…"
            : "Show more channels"}
        </Button>
      )}
    </section>
  );
}
