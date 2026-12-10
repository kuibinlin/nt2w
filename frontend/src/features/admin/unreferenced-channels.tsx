"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLinkIcon } from "lucide-react";
import { useRef, useState } from "react";

import {
  channelLabel,
  fetchUnreferencedChannels,
  purgeChannel,
  unreferencedChannelsKey,
  videoCount,
  type UnreferencedChannel,
} from "@/features/admin/unreferenced-channels-api";
import { ApiError } from "@/shared/api/request";
import { UNREACHABLE } from "@/shared/api/problem";
import { formatDate } from "@/shared/lib/formatting";
import { useTimeZone } from "@/shared/lib/time-zone";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/shared/ui/alert-dialog";
import { buttonVariants, Button } from "@/shared/ui/button";
import { ErrorState } from "@/shared/ui/error-state";
import { LoadingState } from "@/shared/ui/loading-state";
import { Spinner } from "@/shared/ui/spinner";

/**
 * Channels no one follows, whose videos, transcripts and summaries are kept
 * until an administrator purges them (FR-02, ADR-0019). Purging asks once and
 * names what is lost. Its outcome is announced here, and the keyboard focus
 * moves to the heading, because the purged channel's row is gone.
 */
export function UnreferencedChannels() {
  const channels = useQuery({
    queryKey: unreferencedChannelsKey,
    queryFn: fetchUnreferencedChannels,
  });
  const [outcome, setOutcome] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  function announce(message: string) {
    setOutcome(message);
    heading.current?.focus();
  }

  return (
    <>
      <h2
        id="unreferenced-heading"
        ref={heading}
        tabIndex={-1}
        className="text-lg font-semibold outline-none"
      >
        Channels no one follows
        {channels.isSuccess && channels.data.length > 0 && (
          <span className="text-muted-foreground">
            {" "}
            ({channels.data.length})
          </span>
        )}
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">
        When the last person stops following a channel, its videos, transcripts
        and summaries are kept. Purge a channel to delete them for everyone.
      </p>
      <p role="status" className="mt-3 text-sm empty:hidden">
        {outcome}
      </p>
      {channels.isPending ? (
        <LoadingState label="Loading channels no one follows…" />
      ) : channels.isError ? (
        <div className="mt-3">
          <ErrorState
            title="The channels no one follows could not be loaded"
            description="Nothing has changed. Try again; if it keeps failing, NT2W may be restarting."
            action={
              <Button variant="outline" onClick={() => void channels.refetch()}>
                Try again
              </Button>
            }
          />
        </div>
      ) : channels.data.length === 0 ? (
        <p className="mt-3 text-sm text-muted-foreground">
          Someone follows every channel. A channel appears here when its last
          follower stops following it.
        </p>
      ) : (
        <ul className="mt-3 divide-y border-y">
          {channels.data.map((channel) => (
            <ChannelRow
              key={channel.id}
              channel={channel}
              onSettled={announce}
            />
          ))}
        </ul>
      )}
    </>
  );
}

function ChannelRow({
  channel,
  onSettled,
}: {
  channel: UnreferencedChannel;
  onSettled: (message: string) => void;
}) {
  const queryClient = useQueryClient();
  const timeZone = useTimeZone();
  const [confirming, setConfirming] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const label = channelLabel(channel);
  const videos = videoCount(channel.video_count);

  const refreshList = () =>
    queryClient.invalidateQueries({ queryKey: unreferencedChannelsKey });
  const purge = useMutation({
    mutationFn: () => purgeChannel(channel.id),
    onMutate: () => setFailure(null),
    onSuccess: async () => {
      onSettled(`Purged ${label} and its ${videos}.`);
      await refreshList();
    },
    onError: async (error) => {
      // Followed again, or already purged: the list is out of date, so say why
      // and refresh it.
      const refusal = keptOrGone(error, label);
      if (refusal) {
        onSettled(refusal);
        await refreshList();
        return;
      }
      setFailure(purgeFailure(error));
    },
  });

  return (
    <li className="space-y-3 py-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div className="min-w-0">
          {channel.name === null ? (
            <>
              <p className="text-sm font-medium">
                <ChannelOnYouTube channel={channel} />
              </p>
              <p className="text-sm text-muted-foreground">
                Name not known yet
              </p>
            </>
          ) : (
            <>
              {/* The name is YouTube's, in whatever language the channel uses. */}
              <p lang="" className="font-medium [overflow-wrap:anywhere]">
                {channel.name}
              </p>
              <p className="text-sm">
                <ChannelOnYouTube channel={channel} />
              </p>
            </>
          )}
          <p className="mt-1 text-sm text-muted-foreground">
            {videos} ·{" "}
            {channel.last_followed_at
              ? `last followed on ${formatDate(channel.last_followed_at, timeZone)}`
              : "not known when it was last followed"}
          </p>
        </div>
        <Button
          variant="outline"
          className="h-11 shrink-0 self-start md:h-9"
          // Not `disabled` while busy: a disabled button drops the keyboard focus.
          aria-disabled={purge.isPending}
          aria-label={`Purge ${label}`}
          onClick={() => {
            if (!purge.isPending) setConfirming(true);
          }}
        >
          {purge.isPending && <Spinner aria-hidden="true" />}
          Purge
        </Button>
      </div>
      {failure && (
        <p role="alert" className="text-sm text-destructive">
          {failure}
        </p>
      )}
      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Purge {label}?</AlertDialogTitle>
            <AlertDialogDescription>
              Its {videos}, every transcript and summary, and its sync history
              are deleted for everyone. This cannot be undone. If someone
              follows the channel again later, its videos are found and
              processed from the start.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className="h-11">Keep channel</AlertDialogCancel>
            <AlertDialogAction
              className={buttonVariants({
                variant: "destructive",
                className: "h-11",
              })}
              onClick={() => purge.mutate()}
            >
              Purge channel
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </li>
  );
}

/** The channel's YouTube ID, linked to its page there, to check which channel it is before purging. */
function ChannelOnYouTube({ channel }: { channel: UnreferencedChannel }) {
  return (
    <a
      href={channel.youtube_url}
      target="_blank"
      rel="noopener noreferrer"
      className="font-mono [overflow-wrap:anywhere] text-primary underline-offset-4 hover:underline"
    >
      {channel.youtube_channel_id}{" "}
      <ExternalLinkIcon
        aria-hidden="true"
        className="inline size-3.5 align-[-0.125em]"
      />
      <span className="sr-only">(opens YouTube in a new tab)</span>
    </a>
  );
}

/** What to say when the purge was refused because the list was out of date, or null. */
function keptOrGone(error: Error, label: string): string | null {
  if (!(error instanceof ApiError)) return null;
  if (error.problem.code === "channel_followed") {
    return `Someone follows ${label} again, so it was kept.`;
  }
  if (error.problem.code === "not_found") {
    return `${label} had already been purged.`;
  }
  return null;
}

function purgeFailure(error: Error): string {
  if (!(error instanceof ApiError)) return UNREACHABLE;
  const reference = error.problem.request_id
    ? ` If it keeps failing, look for the reference ${error.problem.request_id} in the API's log (docker compose logs api).`
    : "";
  return `Purging this channel did not work. Nothing was deleted. Try again.${reference}`;
}
