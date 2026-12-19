import re
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.auth import UserRead
from app.api.deps import AdminDep, SessionDep
from app.core.security import MIN_PASSWORD_LENGTH, hash_password
from app.models import User
from app.models.enums import Role
from app.services import audit

router = APIRouter(prefix="/users", tags=["users"])
USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")
Password = Annotated[str, Field(min_length=MIN_PASSWORD_LENGTH, max_length=256)]


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str
    password: Password
    role: Role

    @field_validator("username")
    @classmethod
    def valid_username(cls, value: str) -> str:
        value = value.strip().lower()
        if not USERNAME.match(value):
            raise ValueError("3-64 characters: lowercase letters, digits, dot, underscore or hyphen")
        return value


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role | None = None
    is_active: bool | None = None
    password: Password | None = None


def _active_admins(session) -> int:
    return session.scalar(
        select(func.count()).select_from(User).where(User.role == Role.ADMINISTRATOR, User.is_active.is_(True))
    ) or 0


@router.get("", response_model=list[UserRead])
def list_users(_: AdminDep, session: SessionDep) -> list[User]:
    return list(session.scalars(select(User).order_by(User.username)))


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(payload: UserCreate, request: Request, admin: AdminDep, session: SessionDep) -> User:
    user = User(username=payload.username, password_hash=hash_password(payload.password), role=payload.role)
    session.add(user)
    try:
        session.flush()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "That user name is already taken") from error
    audit.record(session, "user.create", admin, request, "user", user.id, {"username": user.username, "role": user.role.value})
    session.commit()
    return user


@router.patch("/{user_id}", response_model=UserRead)
def update_user(user_id: int, payload: UserUpdate, request: Request, admin: AdminDep, session: SessionDep) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    changes = payload.model_dump(exclude_unset=True)
    demotes = (changes.get("role") not in (None, Role.ADMINISTRATOR)) or changes.get("is_active") is False
    if demotes and user.role == Role.ADMINISTRATOR and user.is_active and _active_admins(session) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "At least one active administrator is required")
    details = {k: v for k, v in changes.items() if k != "password"}
    if "role" in changes and changes["role"] is not None:
        user.role = changes["role"]
    if changes.get("is_active") is not None:
        user.is_active = changes["is_active"]
    if changes.get("password"):
        user.password_hash = hash_password(changes["password"])
        user.failed_attempts, user.locked_until = 0, None
        details["password"] = "changed"
    audit.record(session, "user.update", admin, request, "user", user.id, details)
    session.commit()
    return user
