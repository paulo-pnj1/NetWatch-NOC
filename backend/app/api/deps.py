from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.security import TokenData, decode_token
from app.db.session import get_session
from app.models import User
from app.models.enums import Role

COOKIE_NAME = "nw_session"
CSRF_HEADER = "x-netwatch-csrf"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

SessionDep = Annotated[Session, Depends(get_session)]


def authenticate(request: Request, session: Session) -> tuple[User, TokenData]:
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED, "Not authenticated", headers={"WWW-Authenticate": "Bearer"}
    )
    header = request.headers.get("authorization", "")
    from_cookie = False
    if header.lower().startswith("bearer "):
        token = header[7:].strip()
    elif COOKIE_NAME in request.cookies:
        token, from_cookie = request.cookies[COOKIE_NAME], True
    else:
        raise unauthorized
    # Cookies are sent by browsers automatically, so state-changing requests that rely on one
    # must carry a header that a cross-site form or image cannot set.
    if from_cookie and request.method not in SAFE_METHODS and request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing CSRF header")
    data = decode_token(token)
    if data is None:
        raise unauthorized
    user = session.get(User, data.user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user, data


def current_user(request: Request, session: SessionDep) -> User:
    return authenticate(request, session)[0]


def require_administrator(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != Role.ADMINISTRATOR:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator role required")
    return user


UserDep = Annotated[User, Depends(current_user)]  # administrators and operators
AdminDep = Annotated[User, Depends(require_administrator)]


def now() -> datetime:
    return datetime.now(timezone.utc)
