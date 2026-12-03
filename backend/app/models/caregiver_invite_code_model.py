from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class CaregiverInviteCode(Base):
    __tablename__ = "caregiver_invite_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    code: Mapped[str] = mapped_column(String(6), unique=True, index=True)
    can_view_medications: Mapped[bool] = mapped_column(default=True)
    can_view_health: Mapped[bool] = mapped_column(default=False)
    receive_missed_alerts: Mapped[bool] = mapped_column(default=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))