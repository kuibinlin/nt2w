import { NextResponse, type NextRequest } from "next/server";

import {
  PAGE_PATH_HEADER,
  PUBLIC_PAGES,
  SESSION_COOKIE,
  signInPathFor,
} from "@/features/accounts/sign-in-path";
import { readServerConfig } from "@/shared/lib/config";

/**
 * Forward /api/* to the API on the private network, so that the browser sees
 * one origin and the session cookie needs no CORS (spec section 17.1).
 * /api/health reaches the API's /health.
 *
 * A page asked for without a session cookie goes to the Login page at once,
 * unless anyone may see it (the Login and Request an account pages).
 * This runs on every navigation, including those inside the browser, which do
 * not render the signed-in layout again; the layout then checks with the API
 * that the session is still good.
 *
 * Otherwise the page is told which address was asked for, so that a person
 * sent to sign in can be brought back to it. The header is always replaced,
 * so a browser cannot choose its value.
 */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (pathname === "/api" || pathname.startsWith("/api/")) {
    const { apiInternalUrl } = readServerConfig(process.env);
    return NextResponse.rewrite(apiAddressFor(request.nextUrl, apiInternalUrl));
  }
  const path = `${pathname}${search}`;
  if (!PUBLIC_PAGES.has(pathname) && !request.cookies.has(SESSION_COOKIE)) {
    return NextResponse.redirect(new URL(signInPathFor(path), request.url));
  }
  const pageHeaders = new Headers(request.headers);
  pageHeaders.set(PAGE_PATH_HEADER, path);
  return NextResponse.next({ request: { headers: pageHeaders } });
}

export const config = {
  // Everything but Next's own files.
  matcher: "/((?!_next/static|_next/image|favicon.ico).*)",
};

/**
 * The API address for a request to /api/<path>.
 *
 * Only the path and query are taken from the request, and they are set on a
 * copy of the API's address, so no request (such as /api//other-host/) can
 * change the scheme, host or port the server connects to.
 */
export function apiAddressFor(requestUrl: URL, apiInternalUrl: URL): URL {
  const target = new URL(apiInternalUrl);
  target.pathname = requestUrl.pathname.replace(/^\/api/, "") || "/";
  target.search = requestUrl.search;
  return target;
}
