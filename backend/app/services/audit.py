from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AuditLog, User


def client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    # The backend is only reachable through the gateway, which sets X-Forwarded-For.
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host if request.client else None


def record(
    session: Session,
    action: str,
    user: User | None = None,
    request: Request | None = None,
    target_type: str | None = None,
    target_id: int | None = None,
    details: dict[str, Any] | None = None,
    username: str | None = None,
) -> None:
    """Add an audit entry to the current transaction (the caller commits)."""
    session.add(
        AuditLog(
            user_id=user.id if user else None,
            username=(user.username if user else username),
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details,
            ip_address=client_ip(request),
        )
    )
