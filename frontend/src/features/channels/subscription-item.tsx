"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ExternalLinkIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import {
  channelLabel,
  failureMessage,
  removeSubscription,
  setSubscriptionEnabled,
  subscriptionsKey,
  type Subscription,
} from "@/features/channels/subscriptions-api";
import { Button } from "@/shared/ui/button";

const dateFormat = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium" });

/** Where the channel stands, in words; never a progress that was not measured. */
function syncStatus(subscription: Subscription) {
  if (!subscription.enabled) return "Paused: not checked for new videos";
  if (subscription.initial_sync_completed_at === null) {
    return "Waiting for first sync";
  }
  const finished = dateFormat.format(
    new Date(subscription.initial_sync_completed_at),
  );
  return `First sync finished ${finished}`;
}

/**
 * One followed channel: its name, its sync status, and pause, resume and
 * remove. Removing asks once, says what is lost, and offers pausing instead
 * (design brief, principle 6).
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
  const label = channelLabel(subscription);

  const refreshList = () =>
    queryClient.invalidateQueries({ queryKey: subscriptionsKey });
  const setEnabled = useMutation({
    mutationFn: (enabled: boolean) =>
      setSubscriptionEnabled(subscription.id, enabled),
    onSuccess: async (updated) => {
      setConfirmingRemoval(false);
      onAnnounce(
        updated.enabled
          ? `Resumed ${label}.`
          : `Paused ${label}. It stays in your list and is not checked for new videos.`,
      );
      await refreshList();
    },
  });
  const remove = useMutation({
    mutationFn: () => removeSubscription(subscription.id),
    onSuccess: async () => {
      onRemoved(`Stopped following ${label}.`);
      await refreshList();
    },
  });
  const failure = setEnabled.error ?? remove.error;
  const isBusy = setEnabled.isPending || remove.isPending;

  return (
    <li className="py-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div className="min-w-0">
          <ChannelName subscription={subscription} />
          <p className="mt-1 text-sm text-muted-foreground">
            {syncStatus(subscription)}
          </p>
        </div>
        <div className="flex shrink-0 gap-2">
          <Button
            variant="outline"
            className="h-11 md:h-9"
            disabled={isBusy}
            onClick={() => setEnabled.mutate(!subscription.enabled)}
          >
            {subscription.enabled ? "Pause" : "Resume"}
          </Button>
          <Button
            variant="outline"
            className="h-11 md:h-9"
            disabled={isBusy}
            aria-expanded={confirmingRemoval}
            onClick={() => setConfirmingRemoval(true)}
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
          onKeep={() => setConfirmingRemoval(false)}
        />
      )}
      {failure && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          {failureMessage(
            failure,
            remove.error ? "Removing this channel" : "Changing this channel",
          )}
        </p>
      )}
    </li>
  );
}

function ChannelName({ subscription }: { subscription: Subscription }) {
  const { name, youtube_channel_id } = subscription.channel;
  if (name === null) {
    return (
      <>
        <p className="font-mono text-sm font-medium [overflow-wrap:anywhere]">
          {youtube_channel_id}
        </p>
        <p className="text-sm text-muted-foreground">
          Its name will appear after the first sync.
        </p>
      </>
    );
  }
  // The name is YouTube's, in whatever language the channel uses.
  return (
    <p lang="" className="line-clamp-2 font-medium [overflow-wrap:anywhere]">
      {name}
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
        Stop following <span lang="">{label}</span>? Summaries of its new videos
        will no longer reach you.
        {canPause &&
          " Pausing keeps it in your list without checking it for new videos."}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button
          variant="destructive"
          className="h-11 md:h-9"
          disabled={isBusy}
          onClick={onRemove}
        >
          Remove channel
        </Button>
        {canPause && (
          <Button
            variant="outline"
            className="h-11 md:h-9"
            disabled={isBusy}
            onClick={onPause}
          >
            Pause instead
          </Button>
        )}
        <Button
          ref={keepButton}
          variant="ghost"
          className="h-11 md:h-9"
          onClick={onKeep}
        >
          Keep channel
        </Button>
      </div>
    </div>
  );
}
