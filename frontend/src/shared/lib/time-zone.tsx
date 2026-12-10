"use client";

import { createContext, useContext, type ReactNode } from "react";

const TimeZoneContext = createContext<string | null>(null);

/**
 * Gives the pages inside it the signed-in user's time zone (an IANA name).
 * The signed-in layout reads it from the API along with the user.
 */
export function TimeZoneProvider({
  timeZone,
  children,
}: {
  timeZone: string;
  children: ReactNode;
}) {
  return (
    <TimeZoneContext.Provider value={timeZone}>
      {children}
    </TimeZoneContext.Provider>
  );
}

/** The user's time zone, in which every moment on a page is written. */
export function useTimeZone(): string {
  const timeZone = useContext(TimeZoneContext);
  if (timeZone === null) {
    throw new Error("useTimeZone is used outside a TimeZoneProvider");
  }
  return timeZone;
}
