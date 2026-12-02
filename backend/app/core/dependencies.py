from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_token_payload
from app.database.connection import get_db
from app.models.user_model import User
from app.repositories import user_repository

bearer_scheme = HTTPBearer()


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    unauthorized_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )

    payload = decode_token_payload(credentials.credentials)
    if payload is None:
        raise unauthorized_error

    user = user_repository.get_user_by_id(db, payload["user_id"])
    if user is None or not user.is_active:
        raise unauthorized_error

    # The token is rejected if the user changed the password or logged out everywhere
    if payload["version"] != user.token_version:
        raise unauthorized_error

    return user