from datetime import datetime

from pydantic import BaseModel, EmailStr

from app.schemas.user_schema import UserResponse


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class LogoutRequest(BaseModel):
    # true: every device is logged out
    all_devices: bool = False


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserResponse