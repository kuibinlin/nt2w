"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { BellIcon } from "lucide-react";
import { useRef } from "react";

import { DestinationItem } from "@/features/notifications/destination-item";
import { destinationsQuery } from "@/features/notifications/destinations-api";
import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";
import { ErrorState } from "@/shared/ui/error-state";
import { LoadingState } from "@/shared/ui/loading-state";
import { Spinner } from "@/shared/ui/spinner";

/**
 * The signed-in user's destinations, newest first, a page at a time.
 * `focusAddForm` moves the keyboard to the form that adds one.
 */
export function DestinationList({
  onAnnounce,
  focusAddForm,
}: {
  onAnnounce: (message: string) => void;
  focusAddForm: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const destinations = useInfiniteQuery(destinationsQuery);

  if (destinations.isPending) {
    return <LoadingState label="Loading your destinations…" />;
  }
  if (destinations.isError && destinations.data === undefined) {
    return (
      <ErrorState
        title="Your destinations could not be loaded"
        description="Nothing has changed. Try again; if it keeps failing, NT2W may be restarting."
        action={
          <Button variant="outline" onClick={() => void destinations.refetch()}>
            Try again
          </Button>
        }
      />
    );
  }

  const items = destinations.data.pages.flatMap((page) => page.items);
  // Without the server's notification key nothing can be added, tested or sent.
  const serverCanSend = destinations.data.pages[0]?.can_add ?? true;
  if (items.length === 0) {
    return (
      <EmptyState
        icon={<BellIcon />}
        title="No destinations yet"
        description={
          serverCanSend
            ? "Add one above and send it a test message. Summaries of new videos are then sent there."
            : "Once notifications are set up on this server, you can add one here."
        }
        action={null}
      />
    );
  }

  function announceRemoval(message: string) {
    onAnnounce(message);
    // The row and its buttons are gone. Keep the keyboard in the list without
    // scrolling; when the list is now empty, go to the form instead.
    if (items.length === 1) focusAddForm();
    else heading.current?.focus({ preventScroll: true });
  }

  return (
    <section aria-labelledby="destinations-heading">
      <h2
        id="destinations-heading"
        ref={heading}
        tabIndex={-1}
        className="text-lg font-semibold"
      >
        Your destinations
      </h2>
      <ul className="mt-2 divide-y border-y">
        {items.map((destination) => (
          <DestinationItem
            key={destination.id}
            destination={destination}
            canSend={serverCanSend}
            onAnnounce={onAnnounce}
            onRemoved={announceRemoval}
          />
        ))}
      </ul>
      {destinations.isFetchNextPageError && (
        <p role="alert" className="mt-4 text-sm text-destructive">
          More destinations could not be loaded. Try again.
        </p>
      )}
      {destinations.hasNextPage && (
        <Button
          variant="outline"
          size="lg"
          className="mt-4 w-full md:w-auto"
          disabled={destinations.isFetchingNextPage}
          onClick={() => void destinations.fetchNextPage()}
        >
          {destinations.isFetchingNextPage && <Spinner aria-hidden="true" />}
          {destinations.isFetchingNextPage
            ? "Loading more destinations…"
            : "Show more destinations"}
        </Button>
      )}
    </section>
  );
}
