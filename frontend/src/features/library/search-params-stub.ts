// For component tests: `useSearchParams` from next/navigation, following the
// browser's address as Next.js does when a page calls history.pushState or
// replaceState. Use it with
//   vi.mock("next/navigation", () => import("@/features/library/search-params-stub"));
// and call `followHistory()` before each test.

import { useSyncExternalStore } from "react";

const CHANGED = "test:location-changed";

function subscribe(onChange: () => void) {
  window.addEventListener(CHANGED, onChange);
  return () => window.removeEventListener(CHANGED, onChange);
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
