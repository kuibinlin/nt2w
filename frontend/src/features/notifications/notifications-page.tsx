"use client";

import { useState } from "react";

import { AddDestinationForm } from "@/features/notifications/add-destination-form";
import { DestinationList } from "@/features/notifications/destination-list";

/**
 * Where the signed-in user is notified (spec section 11, design brief T6):
 * the form that adds a destination, then their destinations, as on the
 * Channels page. What each action did is said once, in one place, just under
 * the form, so that after adding, the message and the new destination (first
 * in the list) are where the person looks next. It is also announced.
 */
export function NotificationsPage() {
  const [announcement, setAnnouncement] = useState("");

  return (
    <div className="space-y-10">
      <section aria-labelledby="add-heading">
        <h2 id="add-heading" tabIndex={-1} className="text-lg font-semibold">
          Add a destination
        </h2>
        <div className="mt-4">
          <AddDestinationForm
            onAdded={(destination) =>
              setAnnouncement(
                `Added ${destination.name}. Send it a test message, just below, to check that it arrives.`,
              )
            }
          />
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
