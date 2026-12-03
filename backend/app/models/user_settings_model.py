from sqlalchemy import ForeignKey, String, true
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class UserSettings(Base):
    __tablename__ = "user_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    reminders_enabled: Mapped[bool] = mapped_column(default=True)
    snooze_minutes: Mapped[int] = mapped_column(default=10)
    refill_alerts_enabled: Mapped[bool] = mapped_column(default=True)
    # Allowed values: "en", "ur", "roman_ur"
    language: Mapped[str] = mapped_column(
        String(10), default="en", server_default="en"
    )
    show_names_on_lock_screen: Mapped[bool] = mapped_column(
        default=True, server_default=true()
    )