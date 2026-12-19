from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import COOKIE_NAME, SessionDep, UserDep, now
from app.core.config import get_settings
from app.core.security import (
    MIN_PASSWORD_LENGTH, create_token, hash_password, needs_rehash, verify_password,
)
from app.models import User
from app.models.enums import Role
from app.services import audit

router = APIRouter(prefix="/auth", tags=["auth"])
INVALID = "Invalid credentials, or the account is temporarily locked"


class LoginRequest(BaseModel):
    username: Annotated[str, Field(min_length=1, max_length=64)]
    password: Annotated[str, Field(min_length=1, max_length=256)]


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    role: Role
    is_active: bool


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserRead


class PasswordChange(BaseModel):
    current_password: Annotated[str, Field(max_length=256)]
    new_password: Annotated[str, Field(min_length=MIN_PASSWORD_LENGTH, max_length=256)]


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, request: Request, response: Response, session: SessionDep) -> LoginResponse:
    settings = get_settings()
    username = payload.username.strip().lower()
    user = session.scalar(select(User).where(User.username == username))
    moment = now()

    locked = bool(user and user.locked_until and user.locked_until > moment)
    # Always verify, even for unknown users, so the response time does not reveal valid names.
    valid = verify_password(user.password_hash if user and not locked else None, payload.password)

    if not (user and valid and user.is_active and not locked):
        if user and not locked:
            user.failed_attempts += 1
            if user.failed_attempts >= settings.max_login_attempts:
                user.locked_until = moment + timedelta(minutes=settings.lockout_minutes)
                user.failed_attempts = 0
        audit.record(session, "auth.login_failed", request=request, username=username[:64],
                     details={"locked": locked})
        session.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, INVALID)

    user.failed_attempts = 0
    user.locked_until = None
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
    audit.record(session, "auth.login", user=user, request=request)
    session.commit()

    token, expires = create_token(user.id)
    response.set_cookie(
        COOKIE_NAME, token, max_age=settings.session_minutes * 60, httponly=True,
        secure=settings.cookie_secure, samesite="strict", path="/",
    )
    return LoginResponse(access_token=token, expires_in=settings.session_minutes * 60, user=UserRead.model_validate(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")


@router.get("/me", response_model=UserRead)
def me(user: UserDep) -> User:
    return user


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(payload: PasswordChange, request: Request, user: UserDep, session: SessionDep) -> None:
    if not verify_password(user.password_hash, payload.current_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    audit.record(session, "auth.password_changed", user=user, request=request, target_type="user", target_id=user.id)
    session.commit()
