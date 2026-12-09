import type { Run } from "@/features/search/search-api";

/**
 * Text from a video (a title, a transcript, a summary) with the search's
 * matches marked. Each run is a text node, inside `<mark>` when it matches:
 * the text is never read as HTML, whatever it holds (FR-13).
 */
export function HighlightedText({ runs }: { runs: Run[] }) {
  return runs.map((run, index) =>
    run.highlighted ? (
      // Runs never change order or length while shown, so their position is their identity.
      <mark key={index}>{run.text}</mark>
    ) : (
      <span key={index}>{run.text}</span>
    ),
  );
}
