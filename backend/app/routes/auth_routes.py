from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database.connection import get_db
from app.models.user_model import User
from app.schemas.auth_schema import LogoutRequest, TokenResponse, UserLogin
from app.schemas.response_schema import ApiResponse
from app.schemas.user_schema import UserCreate, UserResponse
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Auth"])


def get_client_ip(request: Request):
    # Behind Vercel the real address is in this header
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client is not None:
        return request.client.host
    return "unknown"


@router.post(
    "/register",
    response_model=ApiResponse[UserResponse],
    status_code=status.HTTP_201_CREATED,
)
def register(user_data: UserCreate, db: Session = Depends(get_db)):
    user = auth_service.register_user(db, user_data)
    return ApiResponse(
        message="Account created successfully",
        data=UserResponse.model_validate(user),
    )


@router.post("/login", response_model=ApiResponse[TokenResponse])
def login(login_data: UserLogin, request: Request, db: Session = Depends(get_db)):
    token_data = auth_service.login_user(db, login_data, get_client_ip(request))
    return ApiResponse(message="Login successful", data=token_data)


@router.post("/logout", response_model=ApiResponse)
def logout(
    data: LogoutRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # A normal logout only deletes the token on the phone.
    # With all_devices = true, every token of this user stops working.
    if data is not None and data.all_devices:
        auth_service.logout_all_devices(db, current_user)
    return ApiResponse(message="Logged out successfully")