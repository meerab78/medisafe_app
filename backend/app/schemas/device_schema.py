from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWED_PLATFORMS = ["android", "ios", "web"]


class DeviceRegister(BaseModel):
    fcm_token: str = Field(min_length=10, max_length=500)
    platform: str
    # Optional. Example: "1.2.0"
    app_version: str | None = Field(default=None, max_length=20)

    @field_validator("fcm_token")
    @classmethod
    def remove_extra_spaces(cls, value):
        return value.strip()

    @field_validator("platform")
    @classmethod
    def check_platform(cls, value):
        # Make it lower case, then check it is in the allowed list
        value = value.strip().lower()
        if value not in ALLOWED_PLATFORMS:
            allowed_text = ", ".join(ALLOWED_PLATFORMS)
            raise ValueError("Platform must be one of: " + allowed_text)
        return value

    @field_validator("app_version")
    @classmethod
    def clean_app_version(cls, value):
        if value is None:
            return None
        value = value.strip()
        if value == "":
            return None
        return value


class DeviceUnregister(BaseModel):
    fcm_token: str = Field(min_length=10, max_length=500)

    @field_validator("fcm_token")
    @classmethod
    def remove_extra_spaces(cls, value):
        return value.strip()


class DeviceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    platform: str
    created_at: datetime
    app_version: str | None = None
    last_seen_at: datetime | None = None



class TestPushResponse(BaseModel):
    # Is push switched on on the server (FCM_ENABLED)?
    fcm_enabled: bool
    # How many phones this user has registered
    devices: int
    # How many phones Firebase accepted the message for
    sent: int