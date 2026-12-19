from datetime import datetime, timezone

from fastapi import APIRouter, Response, status
from pydantic import BaseModel

from app.db.session import database_is_reachable

router = APIRouter(prefix="/health", tags=["health"])


class Liveness(BaseModel):
    status: str = "ok"


class Readiness(BaseModel):
    status: str
    database: str
    checked_at: datetime


@router.get("/live", response_model=Liveness)
def live() -> Liveness:
    """The API process is running."""
    return Liveness()


@router.get("/ready", response_model=Readiness, responses={503: {"model": Readiness}})
def ready(response: Response) -> Readiness:
    """The API can serve requests, including a real query against PostgreSQL."""
    database_ok = database_is_reachable()
    if not database_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return Readiness(
        status="ok" if database_ok else "degraded",
        database="up" if database_ok else "down",
        checked_at=datetime.now(timezone.utc),
    )
