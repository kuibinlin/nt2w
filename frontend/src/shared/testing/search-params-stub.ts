// For component tests: `useSearchParams` from next/navigation, following the
// browser's address as Next.js does when a page calls history.pushState or
// replaceState, and on back and forward. Use it with
//   vi.mock("next/navigation", () => import("@/shared/testing/search-params-stub"));
// and call `followHistory()` before each test.

import { useSyncExternalStore } from "react";

const CHANGED = "test:location-changed";

function subscribe(onChange: () => void) {
  window.addEventListener(CHANGED, onChange);
  window.addEventListener("popstate", onChange);
  return () => {
    window.removeEventListener(CHANGED, onChange);
    window.removeEventListener("popstate", onChange);
  };
}

export function useSearchParams() {
  const search = useSyncExternalStore(subscribe, () => window.location.search);
  return new URLSearchParams(search);
}

/** Make pushState and replaceState tell the stub that the address changed. */
export function followHistory() {
  for (const method of ["pushState", "replaceState"] as const) {
    const original = History.prototype[method].bind(window.history);
    window.history[method] = (...args: Parameters<History["pushState"]>) => {
      original(...args);
      window.dispatchEvent(new Event(CHANGED));
    };
  }
}
