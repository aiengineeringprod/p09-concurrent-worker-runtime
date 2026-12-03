"""Worker process entry point: runs WORKER_SLOTS concurrent slots against the shared database.

Start with: python -m app.runtime.supervisor
Several processes can run at once; leases make them safe to compete for the same queue.
"""

import asyncio
import logging
import signal

from ..config import Settings
from ..db import create_engine
from ..telemetry import configure_tracing
from .slot import run_slot

logger = logging.getLogger("p09.worker")


async def main() -> None:
    settings = Settings.from_env()
    engine = create_engine(settings.database_url)
    tracing = configure_tracing()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    logger.info("worker_started name=%s slots=%d", settings.worker_name, settings.worker_slots)
    try:
        await asyncio.gather(
            *(run_slot(engine, settings, i + 1, stop) for i in range(settings.worker_slots))
        )
    finally:
        await engine.dispose()
        if tracing:
            tracing.shutdown()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
