import asyncio
import logging
import os
import signal
import socket
import uuid

from app.config import settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.ml.backend import get_backend
from app.worker.loops import (
    actions_loop,
    jobs_loop,
    pipeline_loop,
    poller_loop,
    retention_loop,
)

logger = logging.getLogger("shopshield.worker")

STOP_SIGNALS = {signal.SIGINT, signal.SIGTERM}


def worker_id() -> str:
    return f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"


async def main() -> None:
    configure_logging()
    backend = get_backend()
    if backend is None:
        logger.warning("worker started in degraded mode (no model backend)")
    else:
        logger.info("worker started with backend=%s version=%s", backend.name, backend.version)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in STOP_SIGNALS:
        loop.add_signal_handler(sig, stop.set)

    name = worker_id()
    tasks = [
        asyncio.create_task(pipeline_loop(stop, backend, name, SessionLocal)),
        asyncio.create_task(jobs_loop(stop, backend, SessionLocal)),
        asyncio.create_task(poller_loop(stop, SessionLocal)),
        asyncio.create_task(actions_loop(stop, SessionLocal)),
        asyncio.create_task(retention_loop(stop, SessionLocal)),
    ]
    await stop.wait()
    logger.info("worker stopping")
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    logger.info("worker stopped (batch_size=%s)", settings.BATCH_SIZE)


if __name__ == "__main__":
    asyncio.run(main())
