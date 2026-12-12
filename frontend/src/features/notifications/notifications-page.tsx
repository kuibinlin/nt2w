"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";

import { AddDestinationForm } from "@/features/notifications/add-destination-form";
import { DestinationList } from "@/features/notifications/destination-list";
import { destinationsQuery } from "@/features/notifications/destinations-api";

/**
 * Where the signed-in user is notified (spec section 11, design brief T6):
 * the form that adds a destination, then their destinations, as on the
 * Channels page. What each action did is said once, in one place, just under
 * the form, so that after adding, the message and the new destination (first
 * in the list) are where the person looks next. It is also announced.
 *
 * On a server with no notification key the form could only be refused, so
 * the page says so in its place (UX-018). Until the list has loaded, the form
 * is shown: nearly every server has a key.
 */
export function NotificationsPage() {
  const [announcement, setAnnouncement] = useState("");
  const destinations = useInfiniteQuery(destinationsQuery);
  const canAdd = destinations.data?.pages[0]?.can_add ?? true;

  return (
    <div className="space-y-10">
      <section aria-labelledby="add-heading">
        <h2 id="add-heading" tabIndex={-1} className="text-lg font-semibold">
          Add a destination
        </h2>
        <div className="mt-4">
          {canAdd ? (
            <AddDestinationForm
              onAdded={(destination) =>
                setAnnouncement(
                  `Added ${destination.name}. Send it a test message, just below, to check that it arrives.`,
                )
              }
            />
          ) : (
            <p className="rounded-md bg-muted p-3 text-sm">
              Notifications are not set up on this server yet, so destinations
              cannot be added or tested. Ask an administrator to set its
              notification key.
            </p>
          )}
        </div>
        {/* Always present, even empty, so that screen readers notice what is put in it. */}
        <p
          role="status"
          className="mt-3 text-sm font-medium [overflow-wrap:anywhere] empty:mt-0"
        >
          {announcement}
        </p>
      </section>
      <DestinationList
        onAnnounce={setAnnouncement}
        focusAddForm={() => document.getElementById("add-heading")?.focus()}
      />
    </div>
  );
}
