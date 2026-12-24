"""Entrypoint: python -m app.skills.worker_main."""

from __future__ import annotations

import asyncio

from app.desktop_watchdog import start_parent_watchdog
from app.orchestration.events import JobEventService
from app.skills.deps import get_executor, get_session_factory, get_storage
from app.skills.service import SkillService
from app.skills.worker import SkillWorker


async def main() -> None:
    start_parent_watchdog()
    session_factory = get_session_factory()
    storage = get_storage()
    executor = get_executor(storage)
    worker = SkillWorker(
        session_factory,
        lambda session: SkillService(
            session,
            storage,
            executor,
            event_service=JobEventService(session),
        ),
    )
    await worker.run_forever()


if __name__ == "__main__":
    asyncio.run(main())
