from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.dose_log_model import DoseLog
from app.models.user_model import User
from app.repositories import dose_repository
from app.schemas.as_needed_schema import TakeNowRequest, TakeNowResponse
from app.services import dose_service, medication_service
from app.utils.timezone_util import get_today_for_timezone, get_zone


def take_now(db: Session, user: User, medication_id: int, data: TakeNowRequest):
    # Raises 404 if the medicine is not found or belongs to someone else
    medication = medication_service.get_medication(db, user, medication_id)

    if not medication.is_active:
        raise HTTPException(status_code=400, detail="This medication is not active")

    if not dose_service.is_as_needed(db, medication.id):
        raise HTTPException(
            status_code=400,
            detail="Only as-needed medicines can be taken this way",
        )

    # Not in the future (same rule as a normal Take)
    taken_time = dose_service.make_taken_time(user, data.taken_at)
    # The dose belongs to the day it was taken, in the user's own timezone
    local_day = taken_time.astimezone(get_zone(user.timezone)).date()

    dose = DoseLog(
        medication_id=medication.id,
        schedule_time_id=None,
        scheduled_date=local_day,
        scheduled_at=taken_time,
        status="taken",
        taken_at=taken_time,
    )
    dose_repository.add_dose(db, dose)
    dose_repository.reduce_stock_in_database(db, medication.id, 1)

    # The dose and the stock are saved together
    dose_repository.commit(db)
    db.refresh(dose)
    db.refresh(medication)

    today = get_today_for_timezone(user.timezone)
    taken_today = dose_repository.count_taken_on_day(db, medication.id, today)

    return TakeNowResponse(
        dose=dose_service.make_dose_response(dose, medication, None),
        taken_today=taken_today,
    )