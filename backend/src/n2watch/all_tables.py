"""Every feature's tables, imported so that `Base.metadata` holds the whole schema.

Alembic (migrations/env.py) and the schema test compare the database with this
metadata. When a feature gets a tables.py, import it here.
"""

import n2watch.accounts.tables  # noqa: F401 -- imported for its tables, not for a name
import n2watch.channels.tables  # noqa: F401 -- imported for its tables, not for a name
import n2watch.jobs.tables  # noqa: F401 -- imported for its tables, not for a name
import n2watch.notifications.tables  # noqa: F401 -- imported for its tables, not for a name
import n2watch.scheduling.tables  # noqa: F401 -- imported for its tables, not for a name
import n2watch.search.tables  # noqa: F401 -- imported for its indexes, not for a name
import n2watch.summaries.tables  # noqa: F401 -- imported for its tables, not for a name
import n2watch.videos.tables  # noqa: F401 -- imported for its tables, not for a name
from n2watch.core.database import Base

metadata = Base.metadata
