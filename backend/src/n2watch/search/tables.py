"""The indexes search reads through, on the videos and summaries tables (spec §17.6).

They belong to search, not to the features that own those tables, and are
built from the expressions the search queries use: PostgreSQL uses an
expression index only for a query that repeats its expression. Trigram (GIN)
indexes answer substring searches of three characters or more; shorter ones
are read in the order of results and bounded by the search's time limit.
"""

from typing import Any

from sqlalchemy import Index, SQLColumnExpression

from n2watch.search.expressions import publication_time, searchable
from n2watch.summaries.tables import Summary
from n2watch.videos.tables import Video


def _trigram_index(name: str, label: str, text: SQLColumnExpression[Any]) -> Index:
    return Index(
        name,
        searchable(text).label(label),
        postgresql_using="gin",
        postgresql_ops={label: "gin_trgm_ops"},
    )


TRANSCRIPT_INDEX = _trigram_index(
    "ix_videos_search_transcript", "transcript", Video.full_transcript
)
TITLE_INDEX = _trigram_index("ix_videos_search_title", "title", Video.title)
SUMMARY_INDEX = _trigram_index("ix_summaries_search_summary", "summary", Summary.summary_text)
PUBLICATION_ORDER_INDEX = Index(
    "ix_videos_publication_order", publication_time().desc(), Video.id.desc()
)
