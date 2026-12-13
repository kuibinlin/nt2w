"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import {
  destinationsKey,
  failureMessage,
  removeDestination,
  sendTestMessage,
  setDestinationEnabled,
  type Destination,
} from "@/features/notifications/destinations-api";
import { platformForms } from "@/features/notifications/platforms";
import { formatMoment } from "@/shared/lib/formatting";
import { useTimeZone } from "@/shared/lib/time-zone";
import { Button } from "@/shared/ui/button";
import { Spinner } from "@/shared/ui/spinner";

type Action = "test" | "change" | "remove";

/**
 * One destination: its name, platform and hint (never its secret), whether it
 * is on, and test, turn off or on, and remove. The test's outcome appears in
 * the row, in the platform's own words when it refused (design brief, T6).
 * Removing asks once, says what is lost, and offers turning it off instead.
 * On a server that cannot send, the row says so and offers no test (UX-103).
 */
export function DestinationItem({
  destination,
  canSend,
  onAnnounce,
  onRemoved,
}: {
  destination: Destination;
  /** False while the server has no notification key. */
  canSend: boolean;
  onAnnounce: (message: string) => void;
  onRemoved: (message: string) => void;
}) {
  const queryClient = useQueryClient();
  const [confirmingRemoval, setConfirmingRemoval] = useState(false);
  // Each mutation keeps its outcome until it runs again, so only the latest
  // action's is shown.
  const [latestAction, setLatestAction] = useState<Action>("test");
  const toggleButton = useRef<HTMLButtonElement>(null);
  const removeButton = useRef<HTMLButtonElement>(null);
  const { name } = destination;

  const refreshList = () =>
    queryClient.invalidateQueries({ queryKey: destinationsKey });
  const test = useMutation({
    mutationFn: () => sendTestMessage(destination.id),
    onMutate: () => setLatestAction("test"),
  });
  const setEnabled = useMutation({
    mutationFn: (enabled: boolean) =>
      setDestinationEnabled(destination.id, enabled),
    onMutate: () => setLatestAction("change"),
    onSuccess: async (updated) => {
      setConfirmingRemoval(false);
      toggleButton.current?.focus();
      onAnnounce(
        !updated.enabled
          ? `Turned off ${name}. Nothing is sent there until you turn it on.`
          : canSend
            ? `Turned on ${name}. Summaries of new videos will be sent there.`
            : `Turned on ${name}. Nothing can be sent there until notifications are set up on this server.`,
      );
      await refreshList();
    },
  });
  const remove = useMutation({
    mutationFn: () => removeDestination(destination.id),
    onMutate: () => setLatestAction("remove"),
    onSuccess: async () => {
      onRemoved(`Removed ${name}.`);
      await refreshList();
    },
  });
  const isBusy = test.isPending || setEnabled.isPending || remove.isPending;

  return (
    <li className="py-4">
      {/* The buttons sit under the details at every width, so that the name
          (at most 80 characters) is never squeezed or cut off. */}
      <div className="flex flex-col gap-3">
        <div className="min-w-0">
          <p lang="" className="font-medium [overflow-wrap:anywhere]">
            {name}
          </p>
          <p className="mt-1 text-sm [overflow-wrap:break-word] text-muted-foreground">
            {platformForms[destination.platform].label} ·{" "}
            <CredentialHint hint={destination.credential_hint} />
          </p>
          <p className="mt-1 text-sm text-muted-foreground">
            {!destination.enabled
              ? "Off: nothing is sent here."
              : canSend
                ? "On: new summaries are sent here."
                : "On, but nothing can be sent until notifications are set up on this server."}
            <LastSent lastDelivery={destination.last_delivery} />
          </p>
          <LastFailure
            lastDelivery={destination.last_delivery}
            testSentAt={test.data?.sent === true ? test.submittedAt : null}
            enabled={destination.enabled}
          />
        </div>
        {/* Not `disabled` while busy: a disabled button drops the keyboard focus. */}
        <div className="flex shrink-0 flex-wrap gap-2">
          {canSend && (
            <Button
              variant="outline"
              className="h-11 md:h-9"
              aria-disabled={isBusy}
              onClick={() => {
                if (!isBusy) test.mutate();
              }}
            >
              {test.isPending && <Spinner aria-hidden="true" />}
              {test.isPending ? "Sending…" : "Send test message"}
            </Button>
          )}
          <Button
            ref={toggleButton}
            variant="outline"
            className="h-11 md:h-9"
            aria-disabled={isBusy}
            onClick={() => {
              if (!isBusy) setEnabled.mutate(!destination.enabled);
            }}
          >
            {destination.enabled ? "Turn off" : "Turn on"}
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
        </div>
      </div>
      {confirmingRemoval && (
        <RemovalConfirmation
          name={name}
          canTurnOff={destination.enabled}
          isBusy={isBusy}
          onRemove={() => remove.mutate()}
          onTurnOff={() => setEnabled.mutate(false)}
          onKeep={() => {
            setConfirmingRemoval(false);
            removeButton.current?.focus();
          }}
        />
      )}
      <Outcome
        latestAction={latestAction}
        test={test}
        setEnabled={setEnabled}
        remove={remove}
      />
    </li>
  );
}

/**
 * The hint, such as "bot token ending …x9Qa", with the ellipsis and the last
 * characters kept on one line: a browser may otherwise break after the
 * ellipsis (UX-102).
 */
function CredentialHint({ hint }: { hint: string }) {
  const ellipsis = hint.lastIndexOf("…");
  if (ellipsis === -1) return hint;
  return (
    <>
      {hint.slice(0, ellipsis)}
      <span className="whitespace-nowrap">{hint.slice(ellipsis)}</span>
    </>
  );
}

/**
 * What came of the latest summary sent here, so that a destination that stopped
 * working says so after a reload too (UX-017). Test messages are not counted.
 * A success sits beside the destination's state; a failure gets its own line.
 */
function LastSent({
  lastDelivery,
}: {
  lastDelivery: Destination["last_delivery"];
}) {
  const timeZone = useTimeZone();
  if (lastDelivery === null) return " None sent yet.";
  if (!lastDelivery.sent) return null;
  return ` Last one sent ${formatMoment(lastDelivery.at, timeZone)}.`;
}

/**
 * Why the latest summary was not sent, naming its video when the API gives it:
 * only while the user may still see that video (UX-073). A test message that
 * went through on this page after the failure turns it from an alarm into a
 * note (UX-071); tests are not stored, so loaded again the row shows the real
 * delivery.
 */
function LastFailure({
  lastDelivery,
  testSentAt,
  enabled,
}: {
  lastDelivery: Destination["last_delivery"];
  /** When a test that went through was sent, in epoch milliseconds. */
  testSentAt: number | null;
  enabled: boolean;
}) {
  const timeZone = useTimeZone();
  if (lastDelivery === null || lastDelivery.sent) return null;
  // A failure that arrives after the test, when the list is fetched again, is news.
  const testWentThrough =
    testSentAt !== null && testSentAt > Date.parse(lastDelivery.at);
  const { video } = lastDelivery;
  const colour = testWentThrough ? "text-muted-foreground" : "text-destructive";
  // After a working test the news comes first, so that the failure's advice
  // reads as what happened before, not as something still to do.
  const testNote = enabled
    ? "A test message went through, so new summaries should arrive."
    : "A test message went through; turn it on to have new summaries sent here.";
  const opening = testWentThrough ? `${testNote} Before that, the` : "The";
  return (
    <p className={`mt-1 text-sm [overflow-wrap:anywhere] ${colour}`}>
      {video === null ? (
        `${opening} latest summary`
      ) : (
        <>
          {opening} summary of{" "}
          <Link
            href={`/videos/${video.youtube_video_id}`}
            lang=""
            className="underline underline-offset-2"
          >
            {video.title ?? "Untitled video"}
          </Link>
        </>
      )}{" "}
      was not sent: NT2W gave up {formatMoment(lastDelivery.at, timeZone)}.{" "}
      {lastDelivery.reason}
    </p>
  );
}

/** What the latest action came to: a test's result, or why a change failed. */
function Outcome({
  latestAction,
  test,
  setEnabled,
  remove,
}: {
  latestAction: Action;
  test: { data?: { sent: boolean; detail: string }; error: unknown };
  setEnabled: { error: unknown };
  remove: { error: unknown };
}) {
  // Both regions are always present, so that screen readers notice what is put in them.
  let status = "";
  let alert = "";
  if (latestAction === "test" && test.data?.sent) {
    status = test.data.detail;
  } else if (latestAction === "test" && test.data) {
    alert = `The test message was not sent. ${test.data.detail}`;
  } else if (latestAction === "test" && test.error) {
    alert = failureMessage(test.error, "Sending the test message");
  } else if (latestAction === "change" && setEnabled.error) {
    alert = failureMessage(setEnabled.error, "Changing this destination");
  } else if (latestAction === "remove" && remove.error) {
    alert = failureMessage(remove.error, "Removing this destination");
  }
  return (
    <>
      <p
        role="status"
        className="mt-2 text-sm font-medium [overflow-wrap:anywhere] empty:mt-0"
      >
        {status}
      </p>
      <p
        role="alert"
        className="mt-2 text-sm [overflow-wrap:anywhere] text-destructive empty:mt-0"
      >
        {alert}
      </p>
    </>
  );
}

function RemovalConfirmation({
  name,
  canTurnOff,
  isBusy,
  onRemove,
  onTurnOff,
  onKeep,
}: {
  name: string;
  canTurnOff: boolean;
  isBusy: boolean;
  onRemove: () => void;
  onTurnOff: () => void;
  onKeep: () => void;
}) {
  const keepButton = useRef<HTMLButtonElement>(null);
  // The safe choice has the focus when the question appears.
  useEffect(() => keepButton.current?.focus(), []);

  return (
    <div
      role="group"
      aria-label={`Remove ${name}?`}
      className="mt-3 rounded-md bg-muted p-3"
    >
      <p className="text-sm [overflow-wrap:anywhere]">
        Remove <span lang="">{name}</span>? Nothing more is sent there, and NT2W
        forgets its token or webhook URL: to use it again you would paste it
        again.
        {canTurnOff &&
          " Turning it off also stops what is sent, but keeps it for later."}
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
          Remove destination
        </Button>
        {canTurnOff && (
          <Button
            variant="outline"
            className="h-11 md:h-9"
            aria-disabled={isBusy}
            onClick={() => {
              if (!isBusy) onTurnOff();
            }}
          >
            Turn off instead
          </Button>
        )}
        <Button
          ref={keepButton}
          variant="outline"
          className="h-11 md:h-9"
          onClick={onKeep}
        >
          Keep destination
        </Button>
      </div>
    </div>
  );
}
