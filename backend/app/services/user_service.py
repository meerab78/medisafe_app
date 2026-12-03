from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models.user_model import User
from app.repositories import user_repository
from app.schemas.user_schema import ChangePasswordRequest, DeleteAccountRequest, UserUpdate


def update_profile(db: Session, current_user: User, profile_data: UserUpdate) -> User:
    if profile_data.full_name is not None:
        current_user.full_name = profile_data.full_name
    if profile_data.timezone is not None:
        current_user.timezone = profile_data.timezone
    return user_repository.save_user(db, current_user)


def change_password(
    db: Session, current_user: User, password_data: ChangePasswordRequest
):
    if not verify_password(password_data.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )

    current_user.hashed_password = hash_password(password_data.new_password)
    # All older tokens stop working
    current_user.token_version = current_user.token_version + 1
    return user_repository.save_user(db, current_user)

def delete_account(
    db: Session, current_user: User, data: DeleteAccountRequest
) -> None:
    # The user must confirm with the password
    if not verify_password(data.password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password is incorrect",
        )

    user_repository.delete_user(db, current_user)