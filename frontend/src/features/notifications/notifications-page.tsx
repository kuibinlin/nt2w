"use client";

import { useState } from "react";

import { AddDestinationForm } from "@/features/notifications/add-destination-form";
import { DestinationList } from "@/features/notifications/destination-list";

/**
 * Where the signed-in user is notified (spec section 11, design brief T6):
 * their destinations first, then the form that adds one. What each action did
 * is said once, in one place, and announced to screen readers.
 */
export function NotificationsPage() {
  const [announcement, setAnnouncement] = useState("");

  return (
    <div className="space-y-10">
      <div>
        <DestinationList
          onAnnounce={setAnnouncement}
          focusAddForm={() => document.getElementById("add-heading")?.focus()}
        />
        {/* Always present, even empty, so that screen readers notice what is put in it. */}
        <p
          role="status"
          className="mt-3 text-sm font-medium [overflow-wrap:anywhere] empty:mt-0"
        >
          {announcement}
        </p>
      </div>
      <section aria-labelledby="add-heading" className="space-y-4">
        <h2 id="add-heading" tabIndex={-1} className="text-lg font-semibold">
          Add a destination
        </h2>
        <AddDestinationForm
          onAdded={(destination) =>
            setAnnouncement(
              `Added ${destination.name}. Send it a test message to check that it arrives.`,
            )
          }
        />
      </section>
    </div>
  );
}
