"""The worker process: the work each job stage does. Run as `python -m n2watch.worker_main`.

`jobs/worker.py` claims, leases and completes jobs; this module says what
each stage's work is, which is the one place a stage is registered. A job of
a stage listed nowhere here stays queued for a worker that runs it, so
`process_video` jobs wait for the transcription worker (WI-014, M3 slice 7).
"""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import n2watch.all_tables  # noqa: F401 -- the whole schema, so that every foreign key resolves
from n2watch.core.settings import JobSettings
from n2watch.jobs import worker
from n2watch.jobs.tables import JobStage
from n2watch.jobs.worker import WorkByStage, do_nothing


def work_by_stage(sessions: async_sessionmaker[AsyncSession], settings: JobSettings) -> WorkByStage:
    return {
        JobStage.NOOP: do_nothing,
    }


if __name__ == "__main__":
    worker.main(work_by_stage)
