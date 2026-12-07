import { cookies } from "next/headers";

import { readServerConfig } from "@/shared/lib/config";

/**
 * GET a path of the API from a server component, as the person asking: their
 * own session cookie goes with it, so the API decides what they may see.
 *
 * Reading the cookie also tells Next.js that the page is built per request,
 * never ahead of time, and the answer is never cached across people.
 */
export async function getFromApi(path: string): Promise<Response> {
  const cookie = (await cookies()).toString();
  const { apiInternalUrl } = readServerConfig(process.env);
  return fetch(new URL(path, apiInternalUrl), {
    headers: { cookie },
    cache: "no-store",
  });
}
