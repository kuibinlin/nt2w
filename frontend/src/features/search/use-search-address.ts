import { useSearchParams } from "next/navigation";
import { useState } from "react";

import {
  type SearchRequest,
  searchAddress,
  searchRequestFrom,
} from "@/features/search/search-api";

/** Marks a history entry written while the person typed, which the next pause may replace. */
const TYPED = "nt2wTypedSearch";

/**
 * The search as it stands in the address (`/search?q=…&channel=…`), and the
 * two ways it changes: from the form, and from anywhere else.
 *
 * The form writes the address as the person types, so it must not be built
 * anew each time the address changes, or the cursor would leave the field.
 * `formKey` changes only when the address changes some other way: back,
 * forward, or a search the page starts itself ("Remove the filters").
 */
export function useSearchAddress() {
  const request = searchRequestFrom(useSearchParams());
  const address = searchAddress(request);
  const [form, setForm] = useState({
    key: 0,
    /** The address the form's fields stand for: built from, or written by, the form. */
    written: address,
    /**
     * The address before the form's last write, until that write arrives:
     * Next.js applies a change of address in a transition, so for a moment
     * the address read here is still this one.
     */
    replaced: null as string | null,
  });

  if (address === form.written) {
    // The form's own write has arrived.
    if (form.replaced !== null) setForm({ ...form, replaced: null });
  } else if (address !== form.replaced) {
    // Changed from outside the form: build the form anew from it.
    setForm({ key: form.key + 1, written: address, replaced: null });
  }
  // Otherwise the form's write is still on its way.

  /**
   * Show the form's search. Each search gets one step in the browser's
   * history: while the person types, each pause replaces the last, so that
   * back is not a list of half-typed words; Enter or the button settles it,
   * and the next typing starts a step of its own.
   */
  function searchFromForm(
    next: SearchRequest,
    { whileTyping }: { whileTyping: boolean },
  ) {
    const nextAddress = searchAddress(next);
    const entry = { [TYPED]: whileTyping };
    const entryIsTyped = currentEntryIsTyped();
    // The browser's address, not `address`: the form calls this after a pause,
    // from a render that may since have passed.
    if (nextAddress === currentAddress()) {
      if (!whileTyping && entryIsTyped) {
        // Keep what else the entry holds, such as the places shown in full.
        const state: unknown = window.history.state;
        window.history.replaceState(
          { ...(typeof state === "object" ? state : {}), ...entry },
          "",
          nextAddress,
        );
      }
      return;
    }
    setForm((current) => ({
      key: current.key,
      written: nextAddress,
      replaced: current.replaced ?? current.written,
    }));
    // Next.js keeps useSearchParams in step with the browser's history.
    if (entryIsTyped) {
      window.history.replaceState(entry, "", nextAddress);
    } else {
      window.history.pushState(entry, "", nextAddress);
    }
  }

  /** Show a search that did not come from the form; the form is filled from it again. */
  function searchFromOutsideForm(next: SearchRequest) {
    window.history.pushState(null, "", searchAddress(next));
  }

  return { request, formKey: form.key, searchFromForm, searchFromOutsideForm };
}

/** Whether the browser's history entry was written while the person typed. */
function currentEntryIsTyped(): boolean {
  const state: unknown = window.history.state;
  return (
    typeof state === "object" &&
    state !== null &&
    TYPED in state &&
    state[TYPED] === true
  );
}

/** The browser's address, written as `searchAddress` writes it (a copied link may spell a space `%20`). */
function currentAddress(): string {
  const params = new URLSearchParams(window.location.search);
  return searchAddress(searchRequestFrom(params));
}
