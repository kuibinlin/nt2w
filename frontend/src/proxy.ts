import { NextResponse, type NextRequest } from "next/server";

import { readServerConfig } from "@/shared/lib/config";

/**
 * Forward /api/* to the API on the private network, so that the browser sees
 * one origin and the session cookie needs no CORS (spec section 17.1).
 * /api/health reaches the API's /health.
 */
export function proxy(request: NextRequest) {
  const { apiInternalUrl } = readServerConfig(process.env);
  const apiPath = request.nextUrl.pathname.replace(/^\/api/, "") || "/";
  return NextResponse.rewrite(
    new URL(apiPath + request.nextUrl.search, apiInternalUrl),
  );
}

export const config = {
  matcher: "/api/:path*",
};
