"""WI-014 C4: a worker process counts the jobs it runs itself, so the limit holds across receiver restarts."""

import asyncio

from n2watch.jobs.worker import WorkerJobs


async def test_c4_a_job_waits_for_a_free_slot_whichever_receiver_started_the_others() -> None:
    jobs = WorkerJobs(limit=1)
    first_may_finish = asyncio.Event()
    order: list[str] = []

    async def job(name: str, wait_for: asyncio.Event | None) -> None:
        async with jobs.slot():
            order.append(f"{name} started")
            if wait_for is not None:
                await wait_for.wait()
            order.append(f"{name} ended")

    first = asyncio.create_task(job("first", first_may_finish))
    await asyncio.sleep(0)
    second = asyncio.create_task(job("second", None))
    await asyncio.sleep(0.05)
    assert order == ["first started"]

    first_may_finish.set()
    await asyncio.gather(first, second)
    assert order == ["first started", "first ended", "second started", "second ended"]


async def test_c4_shutdown_waits_for_every_running_job() -> None:
    jobs = WorkerJobs(limit=2)
    may_finish = asyncio.Event()
    finished = asyncio.Event()

    async def job() -> None:
        async with jobs.slot():
            await may_finish.wait()
            finished.set()

    running = asyncio.create_task(job())
    await asyncio.sleep(0)
    asyncio.get_running_loop().call_later(0.05, may_finish.set)

    await jobs.wait_until_idle(timeout_seconds=5)

    assert finished.is_set()
    await running


async def test_c4_shutdown_waits_no_longer_than_its_timeout() -> None:
    jobs = WorkerJobs(limit=1)

    async def job() -> None:
        async with jobs.slot():
            await asyncio.Event().wait()

    running = asyncio.create_task(job())
    await asyncio.sleep(0)

    await jobs.wait_until_idle(timeout_seconds=0.05)

    assert not running.done()
    running.cancel()
