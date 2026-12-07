import { apiRequest } from "@/shared/api/request";
import type { components } from "@/shared/api/schema";

export type SearchResults = components["schemas"]["SearchResults"];
export type SearchVideo = components["schemas"]["SearchVideo"];
export type Place = components["schemas"]["Place"];
export type Run = components["schemas"]["Run"];

/** Videos shown a page at a time; each carries its places, so pages are short. */
const PAGE_SIZE = 20;

/** What the person asked for, as it stands in the address (`/search?q=…`). */
export interface SearchRequest {
  q: string;
  channel: string | null;
  from: string | null;
  to: string | null;
}

export function searchRequestFrom(params: URLSearchParams): SearchRequest {
  // An empty filter (`?channel=`) is no filter.
  const filter = (name: string) => {
    const value = params.get(name);
    return value === "" ? null : value;
  };
  return {
    q: params.get("q") ?? "",
    channel: filter("channel"),
    from: filter("from"),
    to: filter("to"),
  };
}

/** Whether the search is narrowed by a channel or a date. */
export function hasFilters(request: SearchRequest): boolean {
  return Boolean(request.channel ?? request.from ?? request.to);
}

/** The address of the Search page for a request: what back, reload and a copied link return to. */
export function searchAddress(request: SearchRequest): string {
  const query = new URLSearchParams();
  if (request.q) query.set("q", request.q);
  if (request.channel) query.set("channel", request.channel);
  if (request.from) query.set("from", request.from);
  if (request.to) query.set("to", request.to);
  const search = query.toString();
  return search ? `/search?${search}` : "/search";
}

export function searchKey(request: SearchRequest) {
  return ["search", request] as const;
}

export function fetchSearchPage(request: SearchRequest, cursor: string | null) {
  const query = new URLSearchParams({ q: request.q, limit: String(PAGE_SIZE) });
  if (request.channel) query.set("channel", request.channel);
  if (request.from) query.set("from", request.from);
  if (request.to) query.set("to", request.to);
  if (cursor) query.set("cursor", cursor);
  return apiRequest<SearchResults>("GET", `/search?${query.toString()}`);
}
