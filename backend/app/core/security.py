from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

from app.core.config import settings

password_hash = PasswordHash.recommended()


def hash_password(plain_password: str) -> str:
    return password_hash.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return password_hash.verify(plain_password, hashed_password)


def get_token_expiry() -> datetime:
    return datetime.now(timezone.utc) + timedelta(
        minutes=settings.access_token_expire_minutes
    )


def create_access_token(user_id: int, token_version: int = 0) -> str:
    payload = {
        "sub": str(user_id),
        "ver": token_version,
        "exp": get_token_expiry(),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


def decode_token_payload(token: str) -> dict | None:
    # Returns the user id and the token version, or None if the token is not valid.
    # Old tokens without a version are treated as version 0.
    try:
        payload = jwt.decode(
            token, settings.secret_key, algorithms=[settings.algorithm]
        )
        user_id = int(payload["sub"])
        version = int(payload.get("ver", 0))
        return {"user_id": user_id, "version": version}
    except (jwt.InvalidTokenError, KeyError, ValueError):
        return None


def decode_access_token(token: str) -> int | None:
    payload = decode_token_payload(token)
    if payload is None:
        return None
    return payload["user_id"]