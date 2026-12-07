import { NextResponse, type NextRequest } from "next/server";

import { readServerConfig } from "@/shared/lib/config";

/**
 * Forward /api/* to the API on the private network, so that the browser sees
 * one origin and the session cookie needs no CORS (spec section 17.1).
 * /api/health reaches the API's /health.
 */
export function proxy(request: NextRequest) {
  const { apiInternalUrl } = readServerConfig(process.env);
  return NextResponse.rewrite(apiAddressFor(request.nextUrl, apiInternalUrl));
}

export const config = {
  matcher: "/api/:path*",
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
