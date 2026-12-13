"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ExternalLinkIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import {
  channelLabel,
  failureMessage,
  removeSubscription,
  setSubscriptionEnabled,
  subscriptionsKey,
  type Subscription,
} from "@/features/channels/subscriptions-api";
import { formatDate } from "@/shared/lib/formatting";
import { useTimeZone } from "@/shared/lib/time-zone";
import { Button } from "@/shared/ui/button";

/** Where the channel stands, in words; never a progress that was not measured. */
function syncStatus(subscription: Subscription, timeZone: string) {
  if (!subscription.enabled) {
    return "Paused: hidden from your feed and search, and not checked";
  }
  if (subscription.initial_sync_completed_at === null) {
    return "Waiting for first sync";
  }
  const finished = formatDate(subscription.initial_sync_completed_at, timeZone);
  return `First sync finished ${finished}`;
}

/**
 * One followed channel: its name, its sync status, and pause, resume and
 * remove. Removing asks once, says what is lost, and offers pausing instead
 * (design brief, principle 6). After each action the keyboard focus stays on
 * a control of this row, so nobody is sent back to the top of the page.
 */
export function SubscriptionItem({
  subscription,
  onAnnounce,
  onRemoved,
}: {
  subscription: Subscription;
  onAnnounce: (message: string) => void;
  onRemoved: (message: string) => void;
}) {
  const queryClient = useQueryClient();
  const [confirmingRemoval, setConfirmingRemoval] = useState(false);
  // Each mutation keeps its error until it runs again, so only the latest
  // action's is shown.
  const [latestAction, setLatestAction] = useState<"change" | "remove">(
    "change",
  );
  const toggleButton = useRef<HTMLButtonElement>(null);
  const removeButton = useRef<HTMLButtonElement>(null);
  const label = channelLabel(subscription);
  const timeZone = useTimeZone();

  const refreshList = () =>
    queryClient.invalidateQueries({ queryKey: subscriptionsKey });
  const setEnabled = useMutation({
    mutationFn: (enabled: boolean) =>
      setSubscriptionEnabled(subscription.id, enabled),
    onMutate: () => setLatestAction("change"),
    onSuccess: async (updated) => {
      setConfirmingRemoval(false);
      toggleButton.current?.focus();
      onAnnounce(
        updated.enabled
          ? `Resumed ${label}.`
          : `Paused ${label}. Its videos are hidden from your feed and search until you resume it.`,
      );
      await refreshList();
    },
  });
  const remove = useMutation({
    mutationFn: () => removeSubscription(subscription.id),
    onMutate: () => setLatestAction("remove"),
    onSuccess: async () => {
      onRemoved(`Stopped following ${label}.`);
      await refreshList();
    },
  });
  const failure =
    latestAction === "remove"
      ? remove.error && failureMessage(remove.error, "Removing this channel")
      : setEnabled.error &&
        failureMessage(setEnabled.error, "Changing this channel");
  // Not `disabled` while busy: a disabled button drops the keyboard focus.
  const isBusy = setEnabled.isPending || remove.isPending;

  return (
    <li className="py-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div className="min-w-0">
          <ChannelName subscription={subscription} />
          <p className="mt-1 text-sm text-muted-foreground">
            {syncStatus(subscription, timeZone)}
          </p>
        </div>
        <div className="flex shrink-0 gap-2">
          <Button
            ref={toggleButton}
            variant="outline"
            className="h-11 md:h-9"
            aria-disabled={isBusy}
            onClick={() => {
              if (!isBusy) setEnabled.mutate(!subscription.enabled);
            }}
          >
            {subscription.enabled ? "Pause" : "Resume"}
          </Button>
          <Button
            ref={removeButton}
            variant="outline"
            className="h-11 md:h-9"
            aria-disabled={isBusy}
            aria-expanded={confirmingRemoval}
            onClick={() => {
              if (!isBusy) setConfirmingRemoval(true);
            }}
          >
            Remove
          </Button>
          <Button
            asChild
            variant="ghost"
            size="icon"
            className="size-11 md:size-9"
          >
            <a
              href={subscription.channel.youtube_url}
              target="_blank"
              rel="noopener noreferrer"
              aria-label={`Open ${label} on YouTube`}
            >
              <ExternalLinkIcon aria-hidden="true" />
            </a>
          </Button>
        </div>
      </div>
      {confirmingRemoval && (
        <RemovalConfirmation
          label={label}
          canPause={subscription.enabled}
          isBusy={isBusy}
          onRemove={() => remove.mutate()}
          onPause={() => setEnabled.mutate(false)}
          onKeep={() => {
            setConfirmingRemoval(false);
            removeButton.current?.focus();
          }}
        />
      )}
      {failure && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          {failure}
        </p>
      )}
    </li>
  );
}

/**
 * The channel's name, opening its videos in NT2W (WI-038); a paused channel's
 * videos are hidden, so its name opens nothing.
 */
function ChannelName({ subscription }: { subscription: Subscription }) {
  const { name, youtube_channel_id } = subscription.channel;
  const shown = name ?? youtube_channel_id;
  const nameOrLink = subscription.enabled ? (
    <Link
      href={`/videos?channel=${encodeURIComponent(youtube_channel_id)}`}
      className="text-primary underline-offset-4 hover:underline"
    >
      {shown}
    </Link>
  ) : (
    shown
  );
  if (name === null) {
    return (
      <>
        <p className="font-mono text-sm font-medium [overflow-wrap:anywhere]">
          {nameOrLink}
        </p>
        <p className="text-sm text-muted-foreground">Name not known yet</p>
      </>
    );
  }
  // The name is YouTube's, in whatever language the channel uses.
  return (
    <p lang="" className="line-clamp-2 font-medium [overflow-wrap:anywhere]">
      {nameOrLink}
    </p>
  );
}

function RemovalConfirmation({
  label,
  canPause,
  isBusy,
  onRemove,
  onPause,
  onKeep,
}: {
  label: string;
  canPause: boolean;
  isBusy: boolean;
  onRemove: () => void;
  onPause: () => void;
  onKeep: () => void;
}) {
  const keepButton = useRef<HTMLButtonElement>(null);
  // The safe choice has the focus when the question appears.
  useEffect(() => keepButton.current?.focus(), []);

  return (
    <div
      role="group"
      aria-label={`Remove ${label}?`}
      className="mt-3 rounded-md bg-muted p-3"
    >
      <p className="text-sm [overflow-wrap:anywhere]">
        Stop following <span lang="">{label}</span>? Its videos leave your feed
        and search, and new ones are no longer summarised for you.
        {canPause &&
          " Pausing hides them too, but keeps the channel in your list so that resuming brings them back."}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button
          variant="destructive"
          className="h-11 md:h-9"
          aria-disabled={isBusy}
          onClick={() => {
            if (!isBusy) onRemove();
          }}
        >
          Remove channel
        </Button>
        {canPause && (
          <Button
            variant="outline"
            className="h-11 md:h-9"
            aria-disabled={isBusy}
            onClick={() => {
              if (!isBusy) onPause();
            }}
          >
            Pause instead
          </Button>
        )}
        <Button
          ref={keepButton}
          variant="outline"
          className="h-11 md:h-9"
          onClick={onKeep}
        >
          Keep channel
        </Button>
      </div>
    </div>
  );
}
