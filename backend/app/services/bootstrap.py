import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import MIN_PASSWORD_LENGTH, hash_password
from app.models import User
from app.models.enums import Role
from app.services import audit

logger = logging.getLogger(__name__)


def ensure_first_administrator(session: Session) -> None:
    if session.scalar(select(func.count()).select_from(User)):
        return
    settings = get_settings()
    password = settings.admin_password.get_secret_value() if settings.admin_password else ""
    if len(password) < MIN_PASSWORD_LENGTH:
        logger.warning(
            "There are no users. Set ADMIN_PASSWORD (at least %s characters) and restart to create "
            "the first administrator.", MIN_PASSWORD_LENGTH,
        )
        return
    user = User(
        username=settings.admin_username.lower(), password_hash=hash_password(password), role=Role.ADMINISTRATOR
    )
    session.add(user)
    session.flush()
    audit.record(session, "user.bootstrap", user=user, target_type="user", target_id=user.id)
    session.commit()
    logger.info("Created the first administrator '%s'", user.username)
