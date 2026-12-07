import json
import logging
from datetime import datetime

import firebase_admin
from firebase_admin import credentials, exceptions, messaging
from sqlalchemy.orm import Session

from app.core.config import settings
from app.repositories import device_repository, user_repository, user_settings_repository
from app.utils.timezone_util import get_zone

logger = logging.getLogger(__name__)


def get_firebase_app():
    # Start Firebase only once, then reuse it
    try:
        return firebase_admin.get_app()
    except ValueError:
        if settings.firebase_credentials_json:
            # Vercel: the key comes from an environment variable as JSON text
            key_data = json.loads(settings.firebase_credentials_json)
            cred = credentials.Certificate(key_data)
        else:
            # Laptop: the key comes from a file
            cred = credentials.Certificate(settings.firebase_credentials_path)
        return firebase_admin.initialize_app(cred)


def send_push_to_token(fcm_token: str, title: str, body: str, data: dict | None = None) -> str:
    if not settings.fcm_enabled:
        logger.info("FCM is disabled. Push notification skipped.")
        return "disabled"

    # FCM data values must be text
    message_data = {}
    if data is not None:
        for key in data:
            message_data[key] = str(data[key])

    try:
        get_firebase_app()
        message = messaging.Message(
            token=fcm_token,
            notification=messaging.Notification(title=title, body=body),
            data=message_data,
        )
        messaging.send(message)
        return "sent"
    except messaging.UnregisteredError:
        return "invalid_token"
    except messaging.SenderIdMismatchError:
        return "invalid_token"
    except (exceptions.FirebaseError, ValueError, OSError):
        logger.exception("Failed to send push notification")
        return "failed"


def is_in_quiet_hours(now_time, start, end) -> bool:
    # Quiet hours are off
    if start is None or end is None or start == end:
        return False

    # Same day, for example 13:00 to 15:00
    if start < end:
        return start <= now_time < end

    # Over midnight, for example 22:00 to 07:00
    return now_time >= start or now_time < end


def is_quiet_time_for_user(db: Session, user_id: int) -> bool:
    user_settings = user_settings_repository.get_settings_by_user(db, user_id)
    if user_settings is None:
        return False

    user = user_repository.get_user_by_id(db, user_id)
    if user is None:
        return False

    # The user's own clock time right now
    now_time = datetime.now(get_zone(user.timezone)).time()
    return is_in_quiet_hours(
        now_time, user_settings.quiet_hours_start, user_settings.quiet_hours_end
    )


def send_push_to_user(
    db: Session, user_id: int, title: str, body: str, data: dict | None = None
) -> int:
    # No push during the user's quiet hours
    if is_quiet_time_for_user(db, user_id):
        logger.info("Quiet hours. Push notification skipped.")
        return 0

    tokens = device_repository.list_fcm_tokens_for_user(db, user_id)
    sent_count = 0

    for token in tokens:
        result = send_push_to_token(token, title, body, data)
        if result == "sent":
            sent_count = sent_count + 1
        elif result == "invalid_token":
            device_repository.remove_fcm_token(db, token)

    return sent_count