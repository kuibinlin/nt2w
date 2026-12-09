"""Every feature's tables, imported so that `Base.metadata` holds the whole schema.

Alembic (migrations/env.py) and the schema test compare the database with this
metadata. When a feature gets a tables.py, import it here.
"""

import nt2w.accounts.tables  # noqa: F401 -- imported for its tables, not for a name
import nt2w.backups.tables  # noqa: F401 -- imported for its tables, not for a name
import nt2w.channels.tables  # noqa: F401 -- imported for its tables, not for a name
import nt2w.jobs.tables  # noqa: F401 -- imported for its tables, not for a name
import nt2w.notifications.tables  # noqa: F401 -- imported for its tables, not for a name
import nt2w.operations.tables  # noqa: F401 -- imported for its tables, not for a name
import nt2w.scheduling.tables  # noqa: F401 -- imported for its tables, not for a name
import nt2w.search.tables  # noqa: F401 -- imported for its indexes, not for a name
import nt2w.summaries.tables  # noqa: F401 -- imported for its tables, not for a name
import nt2w.videos.tables  # noqa: F401 -- imported for its tables, not for a name
from nt2w.core.database import Base

metadata = Base.metadata
