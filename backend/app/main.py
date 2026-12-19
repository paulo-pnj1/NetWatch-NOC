import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.orm import Session

from app.api import auth, dashboard, devices, health, incidents, simulation, system, users, ws
from app.db.session import get_engine
from app.services.bootstrap import ensure_first_administrator
from app.services.events import listen_forever

API_PREFIX = "/api/v1"
logger = logging.getLogger("netwatch")


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        with Session(get_engine()) as session:
            await asyncio.to_thread(ensure_first_administrator, session)
    except Exception:
        logger.exception("Could not check the first administrator")
    listener = asyncio.create_task(listen_forever())
    try:
        yield
    finally:
        listener.cancel()


def create_app() -> FastAPI:
    app = FastAPI(
        title="NetWatch NOC API",
        version="1.0.0",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.include_router(health.router, prefix=API_PREFIX)
    for module in (auth, users, devices, incidents, dashboard, simulation, system):
        app.include_router(module.router, prefix=API_PREFIX)
    app.include_router(ws.router)
    return app


app = create_app()
