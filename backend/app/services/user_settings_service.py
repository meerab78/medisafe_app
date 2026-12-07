from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.user_settings_options import LANGUAGE_OPTIONS, SNOOZE_OPTIONS
from app.models.user_model import User
from app.models.user_settings_model import UserSettings
from app.repositories import user_settings_repository
from app.schemas.user_settings_schema import UserSettingsResponse, UserSettingsUpdate


def get_or_create_settings(db: Session, user: User):
    user_id = user.id

    settings = user_settings_repository.get_settings_by_user(db, user_id)
    if settings is not None:
        return settings

    # First time: create the row. The model gives the default values.
    new_settings = UserSettings(user_id=user_id)
    try:
        return user_settings_repository.save_settings(db, new_settings)
    except IntegrityError:
        # Another request created the row at the same moment, so we read it again
        user_settings_repository.rollback(db)
        return user_settings_repository.get_settings_by_user(db, user_id)


def make_response(settings: UserSettings):
    return UserSettingsResponse(
        reminders_enabled=settings.reminders_enabled,
        snooze_minutes=settings.snooze_minutes,
        refill_alerts_enabled=settings.refill_alerts_enabled,
        language=settings.language,
        show_names_on_lock_screen=settings.show_names_on_lock_screen,
        quiet_hours_start=settings.quiet_hours_start,
        quiet_hours_end=settings.quiet_hours_end,
        snooze_options=SNOOZE_OPTIONS,
        language_options=LANGUAGE_OPTIONS,
    )


def get_settings(db: Session, user: User):
    settings = get_or_create_settings(db, user)
    return make_response(settings)


def update_settings(db: Session, user: User, data: UserSettingsUpdate):
    settings = get_or_create_settings(db, user)

    settings.reminders_enabled = data.reminders_enabled
    settings.snooze_minutes = data.snooze_minutes
    settings.refill_alerts_enabled = data.refill_alerts_enabled
    if data.language is not None:
        settings.language = data.language
    if data.show_names_on_lock_screen is not None:
        settings.show_names_on_lock_screen = data.show_names_on_lock_screen

    # Quiet hours change only if the app sent them (null means "turn off")
    if "quiet_hours_start" in data.model_fields_set:
        settings.quiet_hours_start = data.quiet_hours_start
    if "quiet_hours_end" in data.model_fields_set:
        settings.quiet_hours_end = data.quiet_hours_end

    start = settings.quiet_hours_start
    end = settings.quiet_hours_end
    if (start is None) != (end is None):
        user_settings_repository.rollback(db)
        raise HTTPException(
            status_code=400, detail="Set both quiet hours start and end"
        )
    if start is not None and start == end:
        user_settings_repository.rollback(db)
        raise HTTPException(
            status_code=400, detail="Quiet hours start and end must be different"
        )

    saved = user_settings_repository.save_settings(db, settings)
    return make_response(saved)