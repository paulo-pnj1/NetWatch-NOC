import time
from dataclasses import dataclass

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

_hasher = PasswordHasher()
# Verified against when the user name is unknown, so timing does not reveal valid names.
_DUMMY_HASH = _hasher.hash("netwatch-dummy-password")

MIN_PASSWORD_LENGTH = 12
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


@dataclass(frozen=True)
class TokenData:
    user_id: int
    expires_at: int


def create_token(user_id: int) -> tuple[str, int]:
    settings = get_settings()
    now = int(time.time())
    expires = now + settings.session_minutes * 60
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": expires},
        settings.jwt_secret.get_secret_value(),
        algorithm=ALGORITHM,
    )
    return token, expires


def decode_token(token: str) -> TokenData | None:
    try:
        claims = jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],  # never accept the algorithm named by the token
            options={"require": ["exp", "iat", "sub"]},
        )
        return TokenData(user_id=int(claims["sub"]), expires_at=int(claims["exp"]))
    except (jwt.PyJWTError, ValueError):
        return None
