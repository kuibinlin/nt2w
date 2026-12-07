"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronRightIcon, SearchIcon } from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";

import type { SearchRequest } from "@/features/search/search-api";
import {
  fetchFollowedChannels,
  followedChannelsKey,
} from "@/shared/api/followed-channels";
import { Button } from "@/shared/ui/button";
import { fieldDescription } from "@/shared/ui/form-field";
import { Input } from "@/shared/ui/input";

const EMPTY_SEARCH = "Type a word or phrase to search for.";

export const SEARCH_QUERY_ID = "search-query";

/**
 * The search field and its filters, filled from the address. Submitting
 * hands the new request to `onSearch`, which puts it in the address; the
 * fields are not cleared, so the person can refine what they typed.
 *
 * The page builds the form anew when the address changes. With `focusQuery`
 * (after the person's own search) the field takes the cursor back on a
 * screen with a mouse, so that the next search is one edit away; on a touch
 * screen the keyboard stays closed, so that the results can be seen.
 */
export function SearchForm({
  request,
  onSearch,
  focusQuery,
}: {
  request: SearchRequest;
  onSearch: (request: SearchRequest) => void;
  focusQuery: boolean;
}) {
  const [error, setError] = useState<string>();
  const query = useRef<HTMLInputElement>(null);
  const channels = useQuery({
    queryKey: followedChannelsKey,
    queryFn: fetchFollowedChannels,
  });
  const filterCount = [request.channel, request.from, request.to].filter(
    (filter) => filter !== null,
  ).length;

  useEffect(() => {
    if (focusQuery && window.matchMedia("(pointer: fine)").matches) {
      query.current?.focus();
    }
  }, [focusQuery]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const field = (name: string) => {
      const value = form.get(name);
      return typeof value === "string" ? value : "";
    };
    const q = field("q").trim();
    if (!q) {
      setError(EMPTY_SEARCH);
      return;
    }
    setError(undefined);
    onSearch({
      q,
      channel: field("channel") || null,
      from: field("from") || null,
      to: field("to") || null,
    });
  }

  const followed = channels.data ?? [];
  const chosenIsListed = followed.some(
    (channel) => channel.youtube_channel_id === request.channel,
  );

  return (
    <form role="search" noValidate onSubmit={submit} className="space-y-3">
      <div className="space-y-2">
        <label htmlFor="search-query" className="text-sm font-medium">
          Word or phrase
        </label>
        <p id="search-query-hint" className="text-sm text-muted-foreground">
          Matched exactly as typed, in any case: “sing” also finds “Singapore”
          and “using”.
        </p>
        <div className="flex flex-col gap-3 md:flex-row">
          <Input
            ref={query}
            id={SEARCH_QUERY_ID}
            name="q"
            type="search"
            defaultValue={request.q}
            maxLength={200}
            autoComplete="off"
            enterKeyHint="search"
            aria-invalid={error ? true : undefined}
            aria-describedby={fieldDescription("search-query", {
              hint: "hint",
              error,
            })}
            className="h-11 md:text-base"
          />
          <Button type="submit" size="lg" className="md:w-auto">
            <SearchIcon aria-hidden="true" />
            Search
          </Button>
        </div>
        {error && (
          <p id="search-query-error" className="text-sm text-destructive">
            {error}
          </p>
        )}
      </div>

      {/* Closed even when filters are on, so that on a phone the results are not pushed off the first screen. */}
      <details className="group">
        {/* Laid out as flex, the summary loses its triangle; the chevron replaces it. */}
        <summary className="inline-flex min-h-11 cursor-pointer items-center gap-1 text-sm font-medium underline-offset-4 hover:underline">
          <ChevronRightIcon
            aria-hidden="true"
            className="size-4 group-open:rotate-90 motion-safe:transition-transform"
          />
          {filterCount > 0 ? `Filters (${filterCount} on)` : "Filters"}
        </summary>
        <div className="mt-2 grid gap-3 md:grid-cols-2">
          {/* The whole row, so that a long channel name is not cut short. */}
          <div className="flex flex-col gap-1.5 md:col-span-2">
            <label htmlFor="search-channel" className="text-sm font-medium">
              Channel
            </label>
            <select
              id="search-channel"
              name="channel"
              defaultValue={request.channel ?? ""}
              // The list arrives after the first render; a new key gives the
              // select its default again once the chosen channel is listed.
              key={followed.length}
              className="h-11 w-full rounded-md border border-input bg-background px-3 text-base dark:bg-input/30"
            >
              <option value="">All channels you follow</option>
              {followed.map(({ youtube_channel_id, name }) => (
                <option key={youtube_channel_id} value={youtube_channel_id}>
                  {name ?? youtube_channel_id}
                </option>
              ))}
              {request.channel !== null && !chosenIsListed && (
                <option value={request.channel}>{request.channel}</option>
              )}
            </select>
          </div>
          <div className="flex flex-col gap-1.5">
            <label htmlFor="search-from" className="text-sm font-medium">
              Published from
            </label>
            <Input
              id="search-from"
              name="from"
              type="date"
              defaultValue={request.from ?? ""}
              className="h-11 md:text-base"
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <label htmlFor="search-to" className="text-sm font-medium">
              Published until
            </label>
            <Input
              id="search-to"
              name="to"
              type="date"
              defaultValue={request.to ?? ""}
              className="h-11 md:text-base"
            />
          </div>
        </div>
      </details>
    </form>
  );
}
