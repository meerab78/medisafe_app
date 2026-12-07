from datetime import time

from pydantic import BaseModel, field_validator

from app.core.user_settings_options import SNOOZE_OPTIONS, get_language_values


class UserSettingsUpdate(BaseModel):
    reminders_enabled: bool
    snooze_minutes: int
    refill_alerts_enabled: bool
    # These are optional. If they are left out, the old value stays.
    language: str | None = None
    show_names_on_lock_screen: bool | None = None
    # Send both to turn quiet hours on. Send both as null to turn them off.
    quiet_hours_start: time | None = None
    quiet_hours_end: time | None = None

    @field_validator("snooze_minutes")
    @classmethod
    def check_snooze_minutes(cls, value):
        if value not in SNOOZE_OPTIONS:
            texts = []
            for option in SNOOZE_OPTIONS:
                texts.append(str(option))
            raise ValueError("Snooze minutes must be one of: " + ", ".join(texts))
        return value

    @field_validator("language")
    @classmethod
    def check_language(cls, value):
        if value is None:
            return None
        allowed_values = get_language_values()
        if value not in allowed_values:
            raise ValueError("Language must be one of: " + ", ".join(allowed_values))
        return value


class UserSettingsResponse(BaseModel):
    reminders_enabled: bool
    snooze_minutes: int
    refill_alerts_enabled: bool
    language: str
    show_names_on_lock_screen: bool
    quiet_hours_start: time | None
    quiet_hours_end: time | None
    # The app uses these lists to build its dropdowns
    snooze_options: list[int]
    language_options: list[dict]