/**
 * Where a person goes to sign in or to choose a new password, and where they
 * return afterwards (design brief T9: a link from a notification lands on its
 * video after sign-in).
 */

/** Set by the proxy on every page request: the path and query the browser asked for. */
export const PAGE_PATH_HEADER = "x-n2watch-path";

/** The cookie the API sets at sign-in (backend: accounts/sessions.py). */
export const SESSION_COOKIE = "n2watch_session";

// Only for resolving a path; never contacted.
const THIS_SITE = "http://n2watch.invalid";

/**
 * The page to return to after signing in: a path on this site, or the feed.
 *
 * Anything else ("//evil.example", "https://…", "/\\evil.example",
 * "/..//evil.example", control characters) would let a crafted link send a
 * person to another site just after they trusted it with their password. The
 * path is resolved here, as a browser would, so that no later step can turn
 * what is returned into another site's address.
 */
export function safeNextPath(next: string | null | undefined): string {
  if (!next?.startsWith("/")) return "/";
  if (/[\u0000-\u001f\u007f]/.test(next)) return "/";
  const resolved = new URL(next, THIS_SITE);
  if (resolved.origin !== THIS_SITE || resolved.pathname.startsWith("//")) {
    return "/";
  }
  return `${resolved.pathname}${resolved.search}${resolved.hash}`;
}

export function signInPathFor(next: string): string {
  return withNext("/login", next);
}

export function changePasswordPathFor(next: string): string {
  return withNext("/change-password", next);
}

/** Pages anyone may open without a session: the proxy lets them through. */
export const PUBLIC_PAGES: ReadonlySet<string> = new Set([
  "/login",
  "/register",
]);

function withNext(page: string, next: string): string {
  const safeNext = safeNextPath(next);
  return safeNext === "/"
    ? page
    : `${page}?next=${encodeURIComponent(safeNext)}`;
}
