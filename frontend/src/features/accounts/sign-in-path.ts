/**
 * Where a person goes to sign in, and where they return afterwards (design
 * brief T9: a link from a notification lands on its video after sign-in).
 */

/** Set by the proxy on every page request: the path and query the browser asked for. */
export const PAGE_PATH_HEADER = "x-n2watch-path";

/**
 * The page to return to after signing in: a path on this site, or the feed.
 *
 * Anything else ("//evil.example", "https://…", "/\evil.example", control
 * characters) would let a crafted link send a person to another site just
 * after they trusted it with their password.
 */
export function safeNextPath(next: string | null | undefined): string {
  if (!next?.startsWith("/")) return "/";
  if (next.startsWith("//") || next.startsWith("/\\")) return "/";
  if (/[\u0000-\u001f\u007f]/.test(next)) return "/";
  return next;
}

export function signInPathFor(next: string): string {
  const safeNext = safeNextPath(next);
  return safeNext === "/"
    ? "/login"
    : `/login?next=${encodeURIComponent(safeNext)}`;
}
