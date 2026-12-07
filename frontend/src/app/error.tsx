"use client";

import SignedInErrorPage from "./(signed-in)/error";

/**
 * What the Login page, or the signed-in pages' own frame, shows when it fails:
 * most often because the API cannot be reached. The (signed-in) error page
 * cannot catch a failure of the layout beside it, so this one, a level up, does.
 */
export default function ErrorPage(props: {
  error: unknown;
  retry: () => void;
}) {
  return (
    <main id="content" className="mx-auto w-full max-w-2xl px-4 py-12 md:px-8">
      <SignedInErrorPage {...props} />
    </main>
  );
}
