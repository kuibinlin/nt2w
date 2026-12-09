"use client";

import { useState } from "react";

import { FollowChannelForm } from "@/features/channels/follow-channel-form";
import { SubscriptionList } from "@/features/channels/subscription-list";
import { channelLabel } from "@/features/channels/subscriptions-api";

/**
 * Following a channel and managing the ones followed (spec section 11,
 * design brief T3). What each action did is said once, in one place, and
 * announced to screen readers.
 */
export function ChannelsPage() {
  const [announcement, setAnnouncement] = useState("");

  return (
    <div className="space-y-8">
      <div>
        <FollowChannelForm
          onFollowed={(subscription) =>
            setAnnouncement(
              `Now following ${channelLabel(subscription)}. Its videos will appear in your feed after its first sync.`,
            )
          }
        />
        {/* Always present, even empty, so that screen readers notice what is put in it. */}
        <p
          role="status"
          className="mt-3 text-sm font-medium [overflow-wrap:anywhere] empty:mt-0"
        >
          {announcement}
        </p>
      </div>
      <SubscriptionList
        onAnnounce={setAnnouncement}
        focusFollowField={() => document.getElementById("channel")?.focus()}
      />
    </div>
  );
}
