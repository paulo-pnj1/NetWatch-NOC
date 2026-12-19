"""Real-time events: PostgreSQL LISTEN/NOTIFY fanned out to WebSocket clients."""

import asyncio
import json
import logging

import psycopg
from psycopg.conninfo import make_conninfo
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings

logger = logging.getLogger(__name__)
CHANNEL = "netwatch_events"


def publish(session: Session, event_type: str) -> None:
    """Queue an event; PostgreSQL delivers it when the transaction commits."""
    session.execute(
        text("SELECT pg_notify(:channel, :payload)"),
        {"channel": CHANNEL, "payload": json.dumps({"type": event_type})},
    )


class Hub:
    def __init__(self) -> None:
        self.clients: set[asyncio.Queue[str]] = set()

    def subscribe(self) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
        self.clients.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[str]) -> None:
        self.clients.discard(queue)

    def broadcast(self, payload: str) -> None:
        for queue in self.clients:
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                pass  # the client refetches on the next event anyway


hub = Hub()


def _conninfo() -> str:
    s = get_settings()
    return make_conninfo(
        host=s.db_host, port=s.db_port, dbname=s.db_name, user=s.db_user,
        password=s.db_password.get_secret_value(), connect_timeout=5,
    )


async def listen_forever() -> None:
    while True:
        try:
            async with await psycopg.AsyncConnection.connect(_conninfo(), autocommit=True) as conn:
                await conn.execute(f"LISTEN {CHANNEL}")
                logger.info("Listening for database events")
                async for notification in conn.notifies():
                    hub.broadcast(notification.payload)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # reconnect on any failure
            logger.warning("Event listener lost its connection: %s", type(error).__name__)
            await asyncio.sleep(2)
