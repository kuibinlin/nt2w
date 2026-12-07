"use client";

import {
  MutationCache,
  QueryCache,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { signInPathFor } from "@/features/accounts/sign-in-path";
import { ApiError } from "@/shared/api/request";

/** A session that ended while the page was open: sign in again, then come back here. */
function signInAgainIfSessionEnded(error: Error) {
  if (error instanceof ApiError && error.status === 401) {
    const here = `${window.location.pathname}${window.location.search}`;
    window.location.assign(signInPathFor(here));
  }
}

/** Retry only what may succeed later: not a refusal (4xx), and at most twice. */
function shouldRetry(failureCount: number, error: Error) {
  const isRefusal =
    error instanceof ApiError && error.status >= 400 && error.status < 500;
  return !isRefusal && failureCount < 2;
}

/**
 * The cache of what the signed-in pages read from the API (OD-28).
 *
 * It lives inside the signed-in layout, so leaving it (signing out goes to the
 * Login page, outside it) throws away every cached answer: nothing one person
 * read is kept for the next one in this browser.
 */
export function QueryProvider({ children }: { children: ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        queryCache: new QueryCache({ onError: signInAgainIfSessionEnded }),
        mutationCache: new MutationCache({
          onError: signInAgainIfSessionEnded,
        }),
        defaultOptions: { queries: { retry: shouldRetry } },
      }),
  );
  return (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
}
