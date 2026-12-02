from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import (
    create_access_token,
    get_token_expiry,
    hash_password,
    verify_password,
)
from app.models.user_model import User
from app.repositories import login_attempt_repository, user_repository
from app.schemas.auth_schema import TokenResponse, UserLogin
from app.schemas.user_schema import UserCreate, UserResponse

MAX_FAILED_PER_EMAIL = 5
MAX_FAILED_PER_IP = 20
LOCK_MINUTES = 15

# Used when the email does not exist, so the answer takes the same time
DUMMY_HASH = hash_password("dummy-password-for-timing")


def register_user(db: Session, user_data: UserCreate):
    email = user_data.email.lower()

    existing_user = user_repository.get_user_by_email(db, email)
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered",
        )

    hashed_password = hash_password(user_data.password)
    return user_repository.create_user(
        db, user_data.full_name, email, hashed_password, user_data.timezone
    )


def make_token_response(user: User):
    token = create_access_token(user.id, user.token_version)
    return TokenResponse(
        access_token=token,
        expires_at=get_token_expiry(),
        user=UserResponse.model_validate(user),
    )


def check_not_locked(db: Session, email: str, ip_address: str):
    since = datetime.now(timezone.utc) - timedelta(minutes=LOCK_MINUTES)
    failed_by_email = login_attempt_repository.count_failed_by_email(db, email, since)
    failed_by_ip = login_attempt_repository.count_failed_by_ip(db, ip_address, since)

    if failed_by_email >= MAX_FAILED_PER_EMAIL or failed_by_ip >= MAX_FAILED_PER_IP:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please try again in 15 minutes.",
        )


def login_user(db: Session, login_data: UserLogin, ip_address: str):
    email = login_data.email.lower()

    check_not_locked(db, email, ip_address)

    user = user_repository.get_user_by_email(db, email)

    if user is None:
        # Do the same slow work as for a real user, so timing does not reveal accounts
        verify_password(login_data.password, DUMMY_HASH)
        password_ok = False
    else:
        password_ok = verify_password(login_data.password, user.hashed_password)

    if not password_ok:
        now = datetime.now(timezone.utc)
        login_attempt_repository.add_failed_attempt(db, email, ip_address, now)
        # Old rows are not needed any more
        one_day_ago = now - timedelta(days=1)
        login_attempt_repository.delete_old_attempts(db, one_day_ago)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled",
        )

    # A correct login clears the failed attempts of this email
    login_attempt_repository.clear_attempts_for_email(db, email)

    return make_token_response(user)


def logout_all_devices(db: Session, user: User):
    user.token_version = user.token_version + 1
    user_repository.save_user(db, user)