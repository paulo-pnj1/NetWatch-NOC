import logging
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from functools import lru_cache
from threading import Lock

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# Upper bound for a health answer. connect_timeout alone is not enough: resolving
# the hostname of a stopped container can take several seconds before it applies.
CHECK_DEADLINE_SECONDS = 2.0

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="db-check")
_lock = Lock()
_pending: Future[bool] | None = None


@lru_cache
def get_engine() -> Engine:
    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 3},
    )


def _query_database() -> bool:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError as error:
        # Log the error class only: messages can contain connection details.
        logger.warning("Database check failed: %s", type(error).__name__)
        return False


def database_is_reachable() -> bool:
    """Check the database, reporting it as down if no answer arrives in time."""
    global _pending
    with _lock:
        # Reuse a check that is still running so slow ones never pile up.
        if _pending is None or _pending.done():
            _pending = _executor.submit(_query_database)
        check = _pending
    try:
        return check.result(timeout=CHECK_DEADLINE_SECONDS)
    except FutureTimeoutError:
        logger.warning("Database check exceeded %.1f s", CHECK_DEADLINE_SECONDS)
        return False


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
