import time

import jwt

from app.core import security
from app.core.config import get_settings


def test_password_hashing() -> None:
    hashed = security.hash_password("a long enough password")
    assert hashed.startswith("$argon2") and "a long enough" not in hashed
    assert security.verify_password(hashed, "a long enough password")
    assert not security.verify_password(hashed, "wrong")
    assert not security.verify_password(None, "anything")  # unknown user


def test_token_round_trip_and_tampering() -> None:
    token, expires = security.create_token(5)
    assert security.decode_token(token).user_id == 5
    assert security.decode_token(token + "x") is None
    assert security.decode_token("garbage") is None
    secret = get_settings().jwt_secret.get_secret_value()
    expired = jwt.encode({"sub": "5", "iat": 1, "exp": int(time.time()) - 10}, secret, algorithm="HS256")
    assert security.decode_token(expired) is None
    forged = jwt.encode({"sub": "5", "iat": 1, "exp": expires}, "another-secret-another-secret-12345", algorithm="HS256")
    assert security.decode_token(forged) is None
    unsigned = jwt.encode({"sub": "5", "iat": 1, "exp": expires}, None, algorithm="none")
    assert security.decode_token(unsigned) is None
