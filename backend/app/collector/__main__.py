import asyncio
import logging
import signal
import time
from concurrent.futures import ThreadPoolExecutor

from app.collector.runner import Context, prune, run_cycle
from app.core.config import get_settings


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logger = logging.getLogger("collector")
    settings = get_settings()
    ctx = Context(settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    last_prune = 0.0
    logger.info("Collector started: cycle every %ss", settings.check_interval_seconds)
    with ThreadPoolExecutor(max_workers=20, thread_name_prefix="check") as pool:
        while not stop.is_set():
            started = time.monotonic()
            try:
                await run_cycle(ctx, pool)
                if time.time() - last_prune > 3600:
                    last_prune = time.time()
                    removed = await loop.run_in_executor(pool, prune, settings.metrics_retention_days)
                    logger.info("Pruned %s old metric rows", removed)
            except Exception:
                logger.exception("Collector cycle failed")
            delay = max(1.0, settings.check_interval_seconds - (time.monotonic() - started))
            try:
                await asyncio.wait_for(stop.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass
    logger.info("Collector stopped")


if __name__ == "__main__":
    asyncio.run(main())
