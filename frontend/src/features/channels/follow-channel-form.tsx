"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { z } from "zod";

import {
  failureMessage,
  followChannel,
  subscriptionsKey,
  type Subscription,
} from "@/features/channels/subscriptions-api";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { Label } from "@/shared/ui/label";
import { Spinner } from "@/shared/ui/spinner";

const followSchema = z.object({
  channel: z
    .string()
    .trim()
    .min(1, "Paste a channel link, a handle such as @name, or a channel ID."),
});

type Follow = z.infer<typeof followSchema>;

/**
 * One field for any form of channel link, and one action (design brief, T3).
 * The API decides what is a channel; a refusal keeps what was typed and says
 * why, under the field.
 */
export function FollowChannelForm({
  onFollowed,
}: {
  onFollowed: (subscription: Subscription) => void;
}) {
  const queryClient = useQueryClient();
  const follow = useMutation({ mutationFn: followChannel });
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<Follow>({ resolver: zodResolver(followSchema) });

  async function submit({ channel }: Follow) {
    try {
      const subscription = await follow.mutateAsync(channel);
      reset();
      onFollowed(subscription);
      await queryClient.invalidateQueries({ queryKey: subscriptionsKey });
    } catch (error) {
      setError(
        "channel",
        { message: failureMessage(error, "Following this channel") },
        { shouldFocus: true },
      );
    }
  }

  const describedBy = errors.channel
    ? "channel-hint channel-error"
    : "channel-hint";

  return (
    <form
      noValidate
      onSubmit={(event) => void handleSubmit(submit)(event)}
      className="space-y-2"
    >
      <Label htmlFor="channel">Channel link, handle or ID</Label>
      <p id="channel-hint" className="text-sm text-muted-foreground">
        For example youtube.com/@name, @name, or an ID starting with UC.
      </p>
      <div className="flex flex-col gap-3 md:flex-row">
        <Input
          id="channel"
          autoComplete="off"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          enterKeyHint="go"
          className="h-11 md:text-base"
          aria-invalid={errors.channel ? true : undefined}
          aria-describedby={describedBy}
          {...register("channel")}
        />
        <Button
          type="submit"
          size="lg"
          className="md:w-auto"
          disabled={isSubmitting}
        >
          {isSubmitting && <Spinner aria-hidden="true" />}
          {isSubmitting ? "Following…" : "Follow channel"}
        </Button>
      </div>
      {errors.channel && (
        <p
          id="channel-error"
          role="alert"
          className="text-sm [overflow-wrap:anywhere] text-destructive"
        >
          {errors.channel.message}
        </p>
      )}
    </form>
  );
}
