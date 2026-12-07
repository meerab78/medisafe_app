from datetime import date

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models.dose_log_model import DoseLog
from app.models.medication_model import Medication
from app.models.schedule_model import Schedule

def get_dose_rows_in_range(
    db: Session,
    user_id: int,
    start_date: date,
    end_date: date,
    medication_id: int | None = None,
):
    query = select(DoseLog, Medication.name)
    query = query.join(Medication, DoseLog.medication_id == Medication.id)
    query = query.where(Medication.user_id == user_id)
    query = query.where(DoseLog.scheduled_date >= start_date)
    query = query.where(DoseLog.scheduled_date <= end_date)
    if medication_id is not None:
        query = query.where(DoseLog.medication_id == medication_id)
    query = query.order_by(desc(DoseLog.scheduled_at))

    result = db.execute(query)
    return result.all()


def get_as_needed_medication_ids(db: Session, user_id: int):
    # Medicines taken only when needed (they have no plan to follow)
    query = select(Medication.id).join(Schedule, Schedule.medication_id == Medication.id)
    query = query.where(Medication.user_id == user_id)
    query = query.where(Schedule.schedule_type == "as_needed")
    return list(db.scalars(query).all())