"""Reading a summary as the model writes it into its parts: an overview, then headed lists (FR-11).

The model is asked for three parts, each under a short heading, the second
and third as bulleted lists (`summaries/prompts.py`). Its markup varies
("Overview", "**Overview**", "## Overview", "概述：…", "- " or "• " bullets),
so the text is read line by line, as the Video page reads it
(`frontend/src/features/library/summary-text.ts`). The text is untrusted;
nothing here interprets it beyond telling headings, paragraphs and list items
apart. Pure: no database, web or queue.
"""

import re
from dataclasses import dataclass, field

BULLET = re.compile(r"^\s*(?:[-*•·]|\d+[.)])\s+")
MARKDOWN_HEADING = re.compile(r"^\s*#{1,6}\s+")
BOLD_LINE = re.compile(r"^\s*\*\*(.+?)\*\*\s*[:：]?\s*$")
SENTENCE_END = re.compile(r"[.。!?！？]$")
# "Overview: The speaker…" on the first line: the heading and its text on one line.
INLINE_FIRST_HEADING = re.compile(
    r"^\s*(?:\*\*)?([^.。!?！？:：*]{1,30}?)(?:\*\*)?\s*[:：]\s*(?:\*\*)?\s*(\S.*)$"
)
# A heading is a few words; a longer line is a sentence even without a full stop.
MAX_HEADING_LENGTH = 40


@dataclass
class SummaryPart:
    """A heading (None for text before the first one) and the lines under it.

    Each line is a paragraph or one list item, without its bullet.
    """

    heading: str | None
    lines: list[str] = field(default_factory=list)


def summary_parts(text: str) -> list[SummaryPart]:
    """The summary's parts in order; a summary without headings is one part with no heading."""
    lines = text.strip().split("\n")
    parts = [SummaryPart(None)]
    inline = INLINE_FIRST_HEADING.match(lines[0])
    if inline and not BULLET.match(lines[0]):
        parts.append(SummaryPart(inline.group(1).strip()))
        lines[0] = inline.group(2)

    for index, line in enumerate(lines):
        if not line.strip():
            continue
        if BULLET.match(line):
            parts[-1].lines.append(BULLET.sub("", line).strip())
            continue
        # A heading needs text after it, so the last line is never one.
        has_more = any(later.strip() for later in lines[index + 1 :])
        heading = _heading_of(line) if has_more else None
        if heading:
            parts.append(SummaryPart(heading))
        else:
            parts[-1].lines.append(line.strip())
    return [part for part in parts if part.heading is not None or part.lines]


def _heading_of(line: str) -> str | None:
    """The heading a line is, without its markup, or None when it is not one."""
    if MARKDOWN_HEADING.match(line):
        return MARKDOWN_HEADING.sub("", line).replace("**", "").strip()
    bold = BOLD_LINE.match(line)
    if bold:
        return bold.group(1).strip()
    trimmed = line.strip()
    if len(trimmed) > MAX_HEADING_LENGTH or SENTENCE_END.search(trimmed):
        return None
    return re.sub(r"[:：]$", "", trimmed).strip()
