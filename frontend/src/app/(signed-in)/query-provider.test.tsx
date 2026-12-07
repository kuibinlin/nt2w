import { useQuery } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { QueryProvider } from "@/app/(signed-in)/query-provider";
import { ApiError } from "@/shared/api/request";

// WI-009 C8: what every signed-in page does when the API refuses or fails.

const assign = vi.fn();

beforeEach(() => {
  vi.stubGlobal("location", {
    pathname: "/channels",
    search: "?view=all",
    assign,
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  assign.mockReset();
});

/** A page that reads one thing, failing as `load` fails. */
function PageReading({ load }: { load: () => Promise<string> }) {
  const query = useQuery({ queryKey: ["thing"], queryFn: load });
  if (query.isError) return <p>Failed</p>;
  return <p>{query.data ?? "Loading"}</p>;
}

describe("the signed-in pages' API cache", () => {
  it("sends the person to sign in, and back here, when the session has ended", async () => {
    const load = vi.fn(() =>
      Promise.reject(new ApiError(401, { code: "not_authenticated" })),
    );
    render(
      <QueryProvider>
        <PageReading load={load} />
      </QueryProvider>,
    );

    await screen.findByText("Failed");
    expect(assign).toHaveBeenCalledWith("/login?next=%2Fchannels%3Fview%3Dall");
    expect(load).toHaveBeenCalledTimes(1);
  });

  it("does not retry a refusal", async () => {
    const load = vi.fn(() =>
      Promise.reject(new ApiError(404, { code: "not_found" })),
    );
    render(
      <QueryProvider>
        <PageReading load={load} />
      </QueryProvider>,
    );

    await screen.findByText("Failed");
    expect(load).toHaveBeenCalledTimes(1);
    expect(assign).not.toHaveBeenCalled();
  });

  it("retries a failure that may pass, at most twice", async () => {
    vi.useFakeTimers();
    const load = vi.fn(() =>
      Promise.reject(new ApiError(502, { code: "youtube_unavailable" })),
    );
    render(
      <QueryProvider>
        <PageReading load={load} />
      </QueryProvider>,
    );

    // The retries wait a second, then two; let a minute pass.
    await act(() => vi.advanceTimersByTimeAsync(60_000));

    expect(screen.getByText("Failed")).toBeTruthy();
    expect(load).toHaveBeenCalledTimes(3);
  });
});
