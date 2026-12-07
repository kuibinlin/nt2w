import type { ReactNode } from "react";

import type { SignedInUser } from "@/features/shell/signed-in-user";
import { SiteNavigation } from "@/features/shell/site-navigation";

/**
 * The frame of every page: a skip link, the main navigation, and one column of
 * content at a comfortable reading width.
 */
export function PageShell({
  user,
  children,
}: {
  user: SignedInUser;
  children: ReactNode;
}) {
  return (
    <>
      <a
        href="#content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-background focus:px-4 focus:py-3 focus:text-sm focus:font-medium focus:shadow-md"
      >
        Skip to content
      </a>
      <div className="md:flex">
        <SiteNavigation user={user} />
        {/* On a phone, the bottom padding keeps the end of the page clear of the navigation bar. */}
        <main
          id="content"
          tabIndex={-1}
          className="mx-auto w-full max-w-2xl min-w-0 px-4 pt-6 pb-[calc(var(--navigation-bar-height)+env(safe-area-inset-bottom)+2rem)] md:px-8 md:py-12"
        >
          {children}
        </main>
      </div>
    </>
  );
}
