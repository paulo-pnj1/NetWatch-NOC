import asyncio
import time
from urllib.parse import urlparse

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from app.api.deps import COOKIE_NAME
from app.core.config import get_settings
from app.core.security import decode_token
from app.db.session import get_engine
from app.models import User
from app.services.events import hub

router = APIRouter()


def origin_allowed(websocket: WebSocket) -> bool:
    origin = websocket.headers.get("origin")
    if origin is None:
        return True  # non-browser client; it still has to authenticate
    allowed = get_settings().origin_allowlist
    return origin.rstrip("/") in allowed or urlparse(origin).netloc == websocket.headers.get("host")


def authenticate_cookie(websocket: WebSocket):
    token = websocket.cookies.get(COOKIE_NAME)
    data = decode_token(token) if token else None
    if data is None:
        return None
    with Session(get_engine()) as session:
        user = session.get(User, data.user_id)
        return data if user and user.is_active else None


@router.websocket("/ws/events")
async def events(websocket: WebSocket) -> None:
    # Browsers do not enforce the same-origin policy on WebSockets, so check the Origin explicitly.
    if not origin_allowed(websocket):
        await websocket.close(code=1008)
        return
    data = await asyncio.to_thread(authenticate_cookie, websocket)
    if data is None:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    queue = hub.subscribe()

    async def drain() -> None:
        while True:
            await websocket.receive_text()  # raises when the client disconnects

    reader = asyncio.create_task(drain())
    try:
        while not reader.done():
            remaining = data.expires_at - time.time()
            if remaining <= 0:
                await websocket.close(code=1008)  # session expired
                return
            getter = asyncio.create_task(queue.get())
            done, _ = await asyncio.wait({getter, reader}, timeout=min(remaining, 30), return_when=asyncio.FIRST_COMPLETED)
            if getter in done:
                await websocket.send_text(getter.result())
            else:
                getter.cancel()
    except WebSocketDisconnect:
        pass
    finally:
        reader.cancel()
        hub.unsubscribe(queue)
