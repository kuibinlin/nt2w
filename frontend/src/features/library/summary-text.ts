/**
 * A summary as the model writes it (summaries/prompts.py): three parts, each
 * under a short heading, the second and third as bulleted lists. The text is
 * plain and untrusted, and its markup varies ("Overview", "**Overview**",
 * "## Overview", "概述：…", "- " or "• " bullets), so it is read line by line
 * into blocks that the page shows as headings, paragraphs and lists. Nothing
 * in it is ever treated as HTML.
 */
export type SummaryBlock =
  | { kind: "heading"; text: string }
  | { kind: "paragraph"; text: string }
  | { kind: "list"; items: string[] };

const BULLET = /^\s*(?:[-*•·]|\d+[.)])\s+/;
const MARKDOWN_HEADING = /^\s*#{1,6}\s+/;
const BOLD_LINE = /^\s*\*\*(.+?)\*\*\s*[:：]?\s*$/;
const SENTENCE_END = /[.。!?！？]$/;
// A heading is a few words; a longer line is a sentence even without a full stop.
const MAX_HEADING_LENGTH = 40;

/** The heading a line is, without its markup, or null when it is not one. */
function headingOf(line: string): string | null {
  if (MARKDOWN_HEADING.test(line)) {
    return line.replace(MARKDOWN_HEADING, "").replaceAll("**", "").trim();
  }
  const bold = BOLD_LINE.exec(line)?.[1];
  if (bold !== undefined) return bold.trim();
  const trimmed = line.trim();
  if (trimmed.length > MAX_HEADING_LENGTH || SENTENCE_END.test(trimmed)) {
    return null;
  }
  return trimmed.replace(/[:：]$/, "").trim();
}

// "Overview: The speaker…" on the first line: the heading and its text on one line.
const INLINE_FIRST_HEADING =
  /^\s*(?:\*\*)?([^.。!?！？:：*]{1,30}?)(?:\*\*)?\s*[:：]\s*(?:\*\*)?\s*(\S.*)$/;

export function summaryBlocks(text: string): SummaryBlock[] {
  const blocks: SummaryBlock[] = [];
  const lines = text.trim().split("\n");
  // The model is asked to begin with the first heading; some put its text
  // on the same line.
  const [firstLine = ""] = lines;
  const [, inlineHeading, inlineText] =
    INLINE_FIRST_HEADING.exec(firstLine) ?? [];
  if (inlineHeading && inlineText && !BULLET.test(firstLine)) {
    blocks.push({ kind: "heading", text: inlineHeading.trim() });
    lines[0] = inlineText;
  }
  lines.forEach((line, index) => {
    if (line.trim() === "") return;
    const last = blocks.at(-1);
    if (BULLET.test(line)) {
      const item = line.replace(BULLET, "").trim();
      if (last?.kind === "list") last.items.push(item);
      else blocks.push({ kind: "list", items: [item] });
      return;
    }
    // Only a line with something after it can head it.
    const hasMore = lines.slice(index + 1).some((next) => next.trim() !== "");
    const heading = hasMore ? headingOf(line) : null;
    if (heading) {
      blocks.push({ kind: "heading", text: heading });
    } else if (last?.kind === "paragraph" && lines[index - 1]?.trim() !== "") {
      // A line straight after another continues its paragraph.
      last.text += `\n${line.trim()}`;
    } else {
      blocks.push({ kind: "paragraph", text: line.trim() });
    }
  });
  return blocks;
}

/**
 * The start of a summary for a list: its first part (the overview) without
 * the heading over it.
 */
export function summaryPreview(text: string): string {
  const blocks = summaryBlocks(text);
  const start = blocks.findIndex((block) => block.kind !== "heading");
  if (start === -1) return text.trim();
  const end = blocks.findIndex(
    (block, index) => index > start && block.kind === "heading",
  );
  return blocks
    .slice(start, end === -1 ? undefined : end)
    .map((block) =>
      block.kind === "list" ? block.items.join(" ") : block.text,
    )
    .join(" ");
}
