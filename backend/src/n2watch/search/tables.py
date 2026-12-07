"""The indexes search reads through, on the videos and summaries tables (spec §17.6).

They belong to search, not to the features that own those tables. Trigram
(GIN) indexes answer substring searches of three characters or more, on the
text as search compares it: the transcript and summary columns the database
derives (`searchable_transcript`, `searchable_text`), and the title through
the same expression, which is short enough to compute. Shorter searches
cannot use them and are bounded by the search's time limit. No index serves
the order of results: the matching videos are sorted after they are found
(measured in WI-020).
"""

from sqlalchemy import Index

from n2watch.search.expressions import searchable
from n2watch.summaries.tables import Summary
from n2watch.videos.tables import Video

TRIGRAMS = "gin_trgm_ops"

TRANSCRIPT_INDEX = Index(
    "ix_videos_search_transcript",
    Video.searchable_transcript,
    postgresql_using="gin",
    postgresql_ops={"searchable_transcript": TRIGRAMS},
)
TITLE_INDEX = Index(
    "ix_videos_search_title",
    searchable(Video.title).label("title"),
    postgresql_using="gin",
    postgresql_ops={"title": TRIGRAMS},
)
SUMMARY_INDEX = Index(
    "ix_summaries_search_summary",
    Summary.searchable_text,
    postgresql_using="gin",
    postgresql_ops={"searchable_text": TRIGRAMS},
)
