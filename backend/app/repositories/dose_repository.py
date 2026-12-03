from sqlalchemy import case, or_, select, update
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.dose_log_model import DoseLog
from app.models.medication_model import Medication
from app.models.schedule_model import Schedule, ScheduleTime
from app.models.user_model import User


def get_active_schedules_for_day(db: Session, user_id: int, day):
    # Active medications of this user that are running on this day, with their schedules
    query = select(Medication, Schedule).select_from(Medication)
    query = query.join(Schedule, Schedule.medication_id == Medication.id)
    query = query.where(Medication.user_id == user_id)
    query = query.where(Medication.is_active.is_(True))
    query = query.where(Medication.start_date <= day)
    query = query.where(or_(Medication.end_date.is_(None), Medication.end_date >= day))
    return list(db.execute(query).all())


def get_dose_by_schedule_time_and_date(db: Session, schedule_time_id: int, day):
    query = select(DoseLog).where(
        DoseLog.schedule_time_id == schedule_time_id,
        DoseLog.scheduled_date == day,
    )
    return db.scalar(query)


def get_doses_for_day(db: Session, user_id: int, day):
    # Each row has 3 items: the dose, its medication and its schedule time (can be None)
    query = select(DoseLog, Medication, ScheduleTime).select_from(DoseLog)
    query = query.join(Medication, DoseLog.medication_id == Medication.id)
    query = query.outerjoin(ScheduleTime, DoseLog.schedule_time_id == ScheduleTime.id)
    query = query.where(Medication.user_id == user_id)
    query = query.where(Medication.is_active.is_(True))
    query = query.where(DoseLog.scheduled_date == day)
    query = query.order_by(DoseLog.scheduled_at, Medication.name)
    return list(db.execute(query).all())


def get_dose_by_id(db: Session, dose_id: int, user_id: int):
    # Finds the dose by id AND owner, so other users' doses are never found
    query = select(DoseLog).select_from(DoseLog)
    query = query.join(Medication, DoseLog.medication_id == Medication.id)
    query = query.where(DoseLog.id == dose_id)
    query = query.where(Medication.user_id == user_id)
    return db.scalar(query)


def get_schedule_time_by_id(db: Session, schedule_time_id: int):
    return db.get(ScheduleTime, schedule_time_id)


def add_dose(db: Session, dose: DoseLog):
    db.add(dose)


def save_dose(db: Session, dose: DoseLog):
    db.add(dose)
    db.commit()
    db.refresh(dose)
    return dose


def delete_pending_doses(db: Session, medication_id: int, from_date):
    # Used when a schedule changes: remove pending doses from this date onwards
    query = select(DoseLog).where(
        DoseLog.medication_id == medication_id,
        DoseLog.status == "pending",
        DoseLog.scheduled_date >= from_date,
    )
    doses = list(db.scalars(query).all())
    for dose in doses:
        db.delete(dose)
    db.flush()


def commit(db: Session):
    db.commit()


def rollback(db: Session):
    db.rollback()

def get_overdue_pending_doses(db: Session, cutoff, limit: int):
    # Pending doses whose time is before the cutoff, for active medications only
    query = select(DoseLog).select_from(DoseLog)
    query = query.join(Medication, DoseLog.medication_id == Medication.id)
    query = query.where(DoseLog.status == "pending")
    query = query.where(DoseLog.scheduled_at <= cutoff)
    query = query.where(Medication.is_active.is_(True))
    query = query.order_by(DoseLog.scheduled_at)
    query = query.limit(limit)
    return list(db.scalars(query).all())

def get_medication_by_id_any(db: Session, medication_id: int):
    # Used by the missed-dose job. It does not check the owner.
    return db.get(Medication, medication_id)

def get_users_with_active_schedules(db: Session, limit: int):
    # Active users who have at least one active medication with a schedule
    query = select(User).select_from(User)
    query = query.join(Medication, Medication.user_id == User.id)
    query = query.join(Schedule, Schedule.medication_id == Medication.id)
    query = query.where(User.is_active.is_(True))
    query = query.where(Medication.is_active.is_(True))
    query = query.distinct()
    query = query.order_by(User.id)
    query = query.limit(limit)
    return list(db.scalars(query).all())

def get_dose_by_medication_and_time(db: Session, medication_id: int, scheduled_at):
    # Used to avoid creating the same dose twice after a schedule change
    query = select(DoseLog).where(
        DoseLog.medication_id == medication_id,
        DoseLog.scheduled_at == scheduled_at,
    )
    return db.scalar(query)


def claim_dose(db: Session, dose_id: int, new_status: str, taken_at):
    # Changes the status only if the dose is still pending or missed.
    # It returns 1 if the dose was changed, 0 if somebody decided it first.
    statement = update(DoseLog).where(
        DoseLog.id == dose_id,
        DoseLog.status.in_(["pending", "missed"]),
    )
    statement = statement.values(status=new_status, taken_at=taken_at)
    statement = statement.execution_options(synchronize_session=False)
    result = db.execute(statement)
    return result.rowcount


def reduce_stock_in_database(db: Session, medication_id: int, amount: int):
    # The database does the subtraction itself, so two requests cannot overwrite each other.
    # The stock never goes below zero.
    new_stock = case(
        (Medication.stock_quantity - amount < 0, 0),
        else_=Medication.stock_quantity - amount,
    )
    statement = update(Medication).where(Medication.id == medication_id)
    statement = statement.values(stock_quantity=new_stock)
    statement = statement.execution_options(synchronize_session=False)
    db.execute(statement)


def delete_future_pending_doses(db: Session, medication_id: int, now):
    # Only doses that have not happened yet are removed
    query = select(DoseLog).where(
        DoseLog.medication_id == medication_id,
        DoseLog.status == "pending",
        DoseLog.scheduled_at > now,
    )
    doses = list(db.scalars(query).all())
    for dose in doses:
        db.delete(dose)
    db.flush()


def detach_doses_from_times(db: Session, medication_id: int):
    # The old schedule times are going to be deleted. The remaining doses keep their
    # history but no longer point to a deleted time.
    statement = update(DoseLog).where(
        DoseLog.medication_id == medication_id,
        DoseLog.schedule_time_id.is_not(None),
    )
    statement = statement.values(schedule_time_id=None)
    statement = statement.execution_options(synchronize_session=False)
    db.execute(statement)

def get_dose_extras(db: Session, dose_ids):
    # For each dose id: the dosage text and the dose amount
    extras = {}
    if len(dose_ids) == 0:
        return extras

    query = select(DoseLog.id, Medication.dosage, ScheduleTime.dose_amount)
    query = query.select_from(DoseLog)
    query = query.join(Medication, DoseLog.medication_id == Medication.id)
    query = query.outerjoin(ScheduleTime, DoseLog.schedule_time_id == ScheduleTime.id)
    query = query.where(DoseLog.id.in_(dose_ids))

    for row in db.execute(query).all():
        dose_amount = row[2]
        if dose_amount is None:
            dose_amount = 1
        extras[row[0]] = {"dosage": row[1], "dose_amount": dose_amount}
    return extras

def release_dose(db: Session, dose_id: int):
    # Puts a taken or skipped dose back to pending. Returns 1 if it was changed.
    statement = update(DoseLog).where(
        DoseLog.id == dose_id,
        DoseLog.status.in_(["taken", "skipped"]),
    )
    statement = statement.values(status="pending", taken_at=None)
    statement = statement.execution_options(synchronize_session=False)
    result = db.execute(statement)
    return result.rowcount


def add_stock_in_database(db: Session, medication_id: int, amount: int):
    statement = update(Medication).where(Medication.id == medication_id)
    statement = statement.values(stock_quantity=Medication.stock_quantity + amount)
    statement = statement.execution_options(synchronize_session=False)
    db.execute(statement)


def get_medications_by_ids(db: Session, medication_ids):
    # Returns a dictionary: medication id -> medication
    medications = {}
    if len(medication_ids) == 0:
        return medications

    query = select(Medication).where(Medication.id.in_(medication_ids))
    for medication in db.scalars(query).all():
        medications[medication.id] = medication
    return medications

def release_dose(db: Session, dose_id: int):
    # Puts a taken or skipped dose back to pending. Returns 1 if it was changed.
    statement = update(DoseLog).where(
        DoseLog.id == dose_id,
        DoseLog.status.in_(["taken", "skipped"]),
    )
    statement = statement.values(status="pending", taken_at=None)
    statement = statement.execution_options(synchronize_session=False)
    result = db.execute(statement)
    return result.rowcount


def add_stock_in_database(db: Session, medication_id: int, amount: int):
    statement = update(Medication).where(Medication.id == medication_id)
    statement = statement.values(stock_quantity=Medication.stock_quantity + amount)
    statement = statement.execution_options(synchronize_session=False)
    db.execute(statement)


def get_medications_by_ids(db: Session, medication_ids):
    # Returns a dictionary: medication id -> medication
    medications = {}
    if len(medication_ids) == 0:
        return medications

    query = select(Medication).where(Medication.id.in_(medication_ids))
    for medication in db.scalars(query).all():
        medications[medication.id] = medication
    return medications