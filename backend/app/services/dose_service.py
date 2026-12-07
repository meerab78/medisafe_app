from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.dose_log_model import DoseLog
from app.models.user_model import User
from app.repositories import dose_repository, medication_repository, schedule_repository
from app.schemas.dose_schema import DoseResponse, TakeDueResponse, TodayResponse
from app.services import schedule_service
from app.utils.timezone_util import get_today_for_timezone, get_zone

# How many days back the user can open (to fix a forgotten dose)
MAX_PAST_DAYS = 7
# "Take all due" also takes doses that come in the next 30 minutes
DUE_WINDOW_MINUTES = 30

def is_as_needed(db: Session, medication_id: int) -> bool:
    schedule = schedule_repository.get_schedule_by_medication(db, medication_id)
    return schedule is not None and schedule.schedule_type == "as_needed"

def schedule_runs_on_day(schedule, medication, day):
    if schedule.schedule_type == "daily":
        return True

    if schedule.schedule_type == "weekly":
        days = schedule_service.days_text_to_list(schedule.days_of_week)
        if days is None:
            return False
        # weekday() gives Monday = 0 ... Sunday = 6
        return day.weekday() in days

    if schedule.schedule_type == "interval":
        if schedule.interval_days is None:
            return False
        # Count days from the start date of the medication
        gap = (day - medication.start_date).days
        return gap % schedule.interval_days == 0

    return False


def generate_doses_for_day(db: Session, user: User, day, new_status="pending"):
    # new_status is "pending" for today, and "missed" for a past day
    zone = get_zone(user.timezone)
    rows = dose_repository.get_active_schedules_for_day(db, user.id, day)

    for row in rows:
        medication = row[0]
        schedule = row[1]

        if not schedule_runs_on_day(schedule, medication, day):
            continue

        times = schedule_repository.get_times_by_schedule(db, schedule.id)
        for schedule_time in times:
            existing = dose_repository.get_dose_by_schedule_time_and_date(
                db, schedule_time.id, day
            )
            if existing is not None:
                continue

            # Combine the date and the time in the user's own timezone, then save as UTC
            local_time = datetime.combine(day, schedule_time.time_of_day, tzinfo=zone)
            scheduled_at = local_time.astimezone(timezone.utc)

            # The same medicine at the same moment already has a dose
            # (for example after a schedule change), so we do not create another one
            same_moment = dose_repository.get_dose_by_medication_and_time(
                db, medication.id, scheduled_at
            )
            if same_moment is not None:
                continue

            dose = DoseLog(
                medication_id=medication.id,
                schedule_time_id=schedule_time.id,
                scheduled_date=day,
                scheduled_at=scheduled_at,
                status=new_status,
            )
            dose_repository.add_dose(db, dose)

    try:
        dose_repository.commit(db)
    except IntegrityError:
        # Another request created the same dose at the same moment, so we ignore it
        dose_repository.rollback(db)


def make_dose_response(dose, medication, schedule_time):
    # A dose can have no schedule time if the schedule was changed later
    if schedule_time is None:
        time_of_day = None
        dose_amount = 1
    else:
        time_of_day = schedule_time.time_of_day
        dose_amount = schedule_time.dose_amount

    return DoseResponse(
        id=dose.id,
        medication_id=medication.id,
        medication_name=medication.name,
        medication_type=medication.medication_type,
        icon=medication.icon,
        food_instruction=medication.food_instruction,
        dosage=medication.dosage,
        dose_amount=dose_amount,
        scheduled_date=dose.scheduled_date,
        scheduled_at=dose.scheduled_at,
        time_of_day=time_of_day,
        status=dose.status,
        taken_at=dose.taken_at,
    )


def get_day_doses(db: Session, user: User, day, new_status="pending"):
    # Create the doses of this day if they do not exist yet
    generate_doses_for_day(db, user, day, new_status)

    rows = dose_repository.get_doses_for_day(db, user.id, day)

    doses = []
    pending = 0
    taken = 0
    skipped = 0
    missed = 0

    for row in rows:
        dose = row[0]
        medication = row[1]
        schedule_time = row[2]
        doses.append(make_dose_response(dose, medication, schedule_time))

        if dose.status == "pending":
            pending = pending + 1
        elif dose.status == "taken":
            taken = taken + 1
        elif dose.status == "skipped":
            skipped = skipped + 1
        elif dose.status == "missed":
            missed = missed + 1

    return TodayResponse(
        day=day,
        timezone=user.timezone,
        total=len(doses),
        pending=pending,
        taken=taken,
        skipped=skipped,
        missed=missed,
        doses=doses,
    )


def get_today(db: Session, user: User):
    today = get_today_for_timezone(user.timezone)
    return get_day_doses(db, user, today)


def get_doses_for_date(db: Session, user: User, day):
    today = get_today_for_timezone(user.timezone)

    if day > today:
        raise HTTPException(status_code=400, detail="Date cannot be in the future")

    oldest_day = today - timedelta(days=MAX_PAST_DAYS)
    if day < oldest_day:
        raise HTTPException(
            status_code=400,
            detail="You can only open the last " + str(MAX_PAST_DAYS) + " days",
        )

    if day == today:
        return get_day_doses(db, user, day)

    # A past day: doses that were never created are already missed
    return get_day_doses(db, user, day, "missed")


def reduce_stock(medication, dose_amount):
    new_stock = medication.stock_quantity - dose_amount
    # Stock never goes below zero
    if new_stock < 0:
        new_stock = 0
    medication.stock_quantity = new_stock


def make_taken_time(user: User, taken_at):
    # No time given: use now
    if taken_at is None:
        return datetime.now(timezone.utc)

    # A time without timezone is the user's own local time
    if taken_at.tzinfo is None:
        taken_at = taken_at.replace(tzinfo=get_zone(user.timezone))
    taken_at = taken_at.astimezone(timezone.utc)

    # A few minutes of difference between the phone and the server is allowed
    limit = datetime.now(timezone.utc) + timedelta(minutes=5)
    if taken_at > limit:
        raise HTTPException(
            status_code=400, detail="Taken time cannot be in the future"
        )
    return taken_at


def mark_dose(db: Session, user: User, dose_id: int, new_status: str, taken_at=None):
    dose = dose_repository.get_dose_by_id(db, dose_id, user.id)
    if dose is None:
        raise HTTPException(status_code=404, detail="Dose not found")

    if dose.status == "taken" or dose.status == "skipped":
        raise HTTPException(
            status_code=400,
            detail="This dose is already marked as " + dose.status,
        )

    medication = medication_repository.get_medication_by_id(
        db, dose.medication_id, user.id
    )
    schedule_time = None
    if dose.schedule_time_id is not None:
        schedule_time = dose_repository.get_schedule_time_by_id(
            db, dose.schedule_time_id
        )

    taken_time = None
    if new_status == "taken":
        taken_time = make_taken_time(user, taken_at)

    # The database changes the status only if the dose is still pending or missed.
    # If two requests arrive together, only one of them can win.
    changed = dose_repository.claim_dose(db, dose.id, new_status, taken_time)
    if changed == 0:
        db.rollback()
        db.refresh(dose)
        raise HTTPException(
            status_code=400,
            detail="This dose is already marked as " + dose.status,
        )

    if new_status == "taken":
        dose_amount = 1
        if schedule_time is not None:
            dose_amount = schedule_time.dose_amount
        dose_repository.reduce_stock_in_database(db, medication.id, dose_amount)

    # The dose and the stock are saved together
    dose_repository.commit(db)

    db.refresh(dose)
    db.refresh(medication)
    return make_dose_response(dose, medication, schedule_time)


def take_due_doses(db: Session, user: User):
    today = get_today_for_timezone(user.timezone)
    generate_doses_for_day(db, user, today)

    limit = datetime.now(timezone.utc) + timedelta(minutes=DUE_WINDOW_MINUTES)
    rows = dose_repository.get_doses_for_day(db, user.id, today)

    # First find the doses whose time has come
    due_ids = []
    for row in rows:
        dose = row[0]
        if dose.status != "pending" and dose.status != "missed":
            continue

        scheduled_at = dose.scheduled_at
        if scheduled_at.tzinfo is None:
            scheduled_at = scheduled_at.replace(tzinfo=timezone.utc)
        if scheduled_at <= limit:
            due_ids.append(dose.id)

    # Then take them one by one (stock goes down for each)
    taken_doses = []
    for dose_id in due_ids:
        try:
            taken_doses.append(mark_dose(db, user, dose_id, "taken"))
        except HTTPException:
            # Another request changed this dose at the same moment, so we skip it
            continue

    return TakeDueResponse(taken=len(taken_doses), doses=taken_doses)


def undo_dose(db: Session, user: User, dose_id: int):
    dose = dose_repository.get_dose_by_id(db, dose_id, user.id)
    if dose is None:
        raise HTTPException(status_code=404, detail="Dose not found")

    if dose.status != "taken" and dose.status != "skipped":
        raise HTTPException(
            status_code=400,
            detail="Only a taken or skipped dose can be undone",
        )

    # Only doses of today and yesterday can be undone
    today = get_today_for_timezone(user.timezone)
    oldest_day = today - timedelta(days=1)
    if dose.scheduled_date < oldest_day:
        raise HTTPException(status_code=400, detail="This dose is too old to undo")

    medication = medication_repository.get_medication_by_id(
        db, dose.medication_id, user.id
    )
    schedule_time = None
    if dose.schedule_time_id is not None:
        schedule_time = dose_repository.get_schedule_time_by_id(
            db, dose.schedule_time_id
        )

    previous_status = dose.status

    
    # An as-needed dose was not planned, so undo removes it completely
    if is_as_needed(db, medication.id):
        response = make_dose_response(dose, medication, schedule_time)
        response.status = "removed"
        response.taken_at = None
        dose_repository.delete_dose(db, dose)
        if previous_status == "taken":
            dose_repository.add_stock_in_database(db, medication.id, 1)
        dose_repository.commit(db)
        return response

    changed = dose_repository.release_dose(db, dose.id)
    if changed == 0:
        db.rollback()
        raise HTTPException(status_code=400, detail="This dose was already changed")

    # A taken dose used up tablets, so they are given back
    if previous_status == "taken":
        amount = 1
        if schedule_time is not None:
            amount = schedule_time.dose_amount
        dose_repository.add_stock_in_database(db, medication.id, amount)

    dose_repository.commit(db)

    db.refresh(dose)
    db.refresh(medication)
    return make_dose_response(dose, medication, schedule_time)