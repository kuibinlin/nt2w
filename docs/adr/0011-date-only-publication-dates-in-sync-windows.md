# ADR-0011: A video known only by its publication date counts as inside a sync window when that date, in any time zone, touches the window

- **Status:** Accepted under delegation, 2026-12-08; confirmed by the owner on 2026-12-11
- **Date:** 2026-12-08
- **Decided by:** the agent building WI-015, under the owner's delegation ("use your own judgement"); the owner confirms at hand-over
- **Closes:** OD-10
- **Spec sections affected:** §4 (FR-04, FR-06), §10 (`videos.published_at`, `publication_date`, `publication_precision`)

## Context

A sync window is a span of real time: start inclusive, end exclusive, frozen at run start (FR-04). The RSS feed gives each recent upload's exact publication time. yt-dlp, which discovery needs for anything older than the feed reaches, gives an exact `timestamp` only when YouTube's page has a time with a time zone; otherwise it gives `upload_date`, a calendar date alone. yt-dlp's source (2026.12.6, `extractor/youtube/_video.py`) says that date is meant to be UTC, but may come from YouTube's microformat date, which it notes appears to be US Pacific time. FR-06 says not to invent midnight as an exact time, to flag date-only metadata, and to document how the boundary is handled. OD-10 left the rule unwritten.

## Options considered

| Option | For | Against |
|---|---|---|
| Inside when the date, read in any time zone from UTC+14 to UTC−12, overlaps the window (chosen) | Never misses an upload that really is in the window, whatever zone the date was written in; simple to state and test; duplicates are impossible anyway (the video upsert and one processing job per video) | Near a window's edge it can take a video published up to about a day and a half outside the window |
| Inside when the date read as UTC overlaps the window | Narrower | Misses uploads whose date YouTube wrote in Pacific time: one published early on a UTC day carries the day before |
| Inside only when the whole date lies inside the window | Never takes a video from outside | Misses date-only uploads on the window's first and last dates, the dates a user asked for |
| Treat the date as midnight UTC | Fits the exact-time rule | Invents a time, which FR-06 forbids, and misses or adds by the same margins |

## Decision

A video's publication is stored as an exact time (`publication_precision` `exact`, `published_at` set, `publication_date` its UTC date) or as a date only (`publication_precision` `date`, `published_at` empty, `publication_date` as YouTube gave it). No time is made up. A date-only video is inside a sync window when the span from that date's first instant in UTC+14 to its last instant in UTC−12 overlaps the window. An exact video is inside when its time is at or after the window's start and before its end. A later discovery that learns the exact time replaces a date-only publication; a date-only answer never replaces an exact one.

## Consequences

- Initial, scheduled and manual syncs share one rule, in `discovery/windows.py`, unit-tested at both edges.
- A date-only video near a window's edge may reach a user whose window, strictly, did not include it. The precision is stored, so a page can say "date only" (M4).
- Walking a channel's history newest first stops at the first upload whose latest possible time is before the window's start.
- The RSS feed covers recent uploads with exact times, so the wider rule matters mostly for history (M2 slice 6).

## How we will know it was wrong

Users report videos from outside the dates they chose, often enough to matter; or YouTube's date-only values turn out to be reliably UTC, which would let the span narrow to the UTC date.
