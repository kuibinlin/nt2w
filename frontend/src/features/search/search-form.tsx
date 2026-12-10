"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronRightIcon, SearchIcon } from "lucide-react";
import {
  type FormEvent,
  type SyntheticEvent,
  useEffect,
  useRef,
  useState,
} from "react";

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

/** How long the typing must pause before the search runs by itself. */
const TYPING_PAUSE_MS = 300;

/**
 * Whether what is typed so far is worth searching before the person asks.
 * One Latin letter is in nearly every transcript, so it waits for a second;
 * one Chinese character is already a word.
 */
function isWorthSearchingWhileTyping(q: string): boolean {
  return q.length >= 2 || /\p{Script=Han}/u.test(q);
}

/**
 * The search field and its filters, filled from the address. The search runs
 * once the typing (or a change of filter) pauses, and at once on Enter or the
 * Search button; either way it goes to `onSearch`, which puts it in the
 * address. The fields are never cleared, so the person can refine what they
 * typed.
 */
export function SearchForm({
  request,
  onSearch,
}: {
  request: SearchRequest;
  onSearch: (request: SearchRequest, how: { whileTyping: boolean }) => void;
}) {
  const [error, setError] = useState<string>();
  const query = useRef<HTMLInputElement>(null);
  const pause = useRef<ReturnType<typeof setTimeout>>(undefined);
  const channels = useQuery({
    queryKey: followedChannelsKey,
    queryFn: fetchFollowedChannels,
  });
  const filterCount = [request.channel, request.from, request.to].filter(
    (filter) => filter !== null,
  ).length;

  // A search still waiting for the pause is dropped with the form.
  useEffect(() => () => clearTimeout(pause.current), []);

  function searchAfterPause(event: SyntheticEvent<HTMLFormElement>) {
    const form = event.currentTarget;
    setError(undefined);
    clearTimeout(pause.current);
    // While Chinese is typed through a keyboard method, the field holds the
    // letters of the spelling (pinyin), not yet the characters; the search
    // waits for the composition to end, which comes here too.
    const isComposing =
      event.nativeEvent instanceof InputEvent && event.nativeEvent.isComposing;
    if (isComposing) return;
    pause.current = setTimeout(() => {
      const typed = requestFrom(form);
      // An emptied field empties the results.
      if (typed.q === "" || isWorthSearchingWhileTyping(typed.q)) {
        onSearch(typed, { whileTyping: true });
      }
    }, TYPING_PAUSE_MS);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    clearTimeout(pause.current);
    const asked = requestFrom(event.currentTarget);
    if (!asked.q) {
      setError(EMPTY_SEARCH);
      return;
    }
    setError(undefined);
    onSearch(asked, { whileTyping: false });
    // With a mouse, the cursor stays in the field, so that the next search is
    // one edit away; on a touch screen the keyboard closes, so that the
    // results can be seen.
    if (window.matchMedia("(pointer: fine)").matches) {
      query.current?.focus();
    } else {
      query.current?.blur();
    }
  }

  const followed = channels.data ?? [];
  const chosenIsListed = followed.some(
    (channel) => channel.youtube_channel_id === request.channel,
  );

  return (
    <form
      role="search"
      noValidate
      onChange={searchAfterPause}
      onCompositionEnd={searchAfterPause}
      onSubmit={submit}
      className="space-y-3"
    >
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
          {/* Spans both columns, so that a long channel name is not cut short. */}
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

/** The search the fields hold now. */
function requestFrom(form: HTMLFormElement): SearchRequest {
  const fields = new FormData(form);
  const field = (name: string) => {
    const value = fields.get(name);
    return typeof value === "string" ? value : "";
  };
  return {
    q: field("q").trim(),
    channel: field("channel") || null,
    from: field("from") || null,
    to: field("to") || null,
  };
}
