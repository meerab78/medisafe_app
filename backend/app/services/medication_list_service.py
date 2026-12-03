from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models.user_model import User
from app.repositories import schedule_repository
from app.schemas.medication_schema import MedicationListItem, ScheduleSummary
from app.services import dose_service, medication_service, schedule_service
from app.utils.timezone_util import get_zone


def get_times_text(times):
    texts = []
    for schedule_time in times:
        texts.append(schedule_time.time_of_day.strftime("%H:%M"))
    return texts


def find_next_dose_time(user: User, medication, schedule, times):
    zone = get_zone(user.timezone)
    now = datetime.now(timezone.utc)
    today = now.astimezone(zone).date()

    look_ahead_days = 15
    if schedule.interval_days is not None and schedule.interval_days > 14:
        look_ahead_days = schedule.interval_days + 1

    for offset in range(look_ahead_days):
        day = today + timedelta(days=offset)
        if day < medication.start_date:
            continue
        if medication.end_date is not None and day > medication.end_date:
            break
        if not dose_service.schedule_runs_on_day(schedule, medication, day):
            continue

        for schedule_time in times:
            local_time = datetime.combine(day, schedule_time.time_of_day, tzinfo=zone)
            moment = local_time.astimezone(timezone.utc)
            if moment > now:
                return moment

    return None


def estimate_days_left(medication, schedule, times):
    if len(times) == 0:
        return None

    per_day = 0
    for schedule_time in times:
        per_day = per_day + schedule_time.dose_amount
    if per_day == 0:
        return None

    stock = medication.stock_quantity

    # Whole numbers only, so the answer is exact
    if schedule.schedule_type == "daily":
        return stock // per_day

    if schedule.schedule_type == "weekly":
        days = schedule_service.days_text_to_list(schedule.days_of_week)
        if days is None or len(days) == 0:
            return None
        return (stock * 7) // (per_day * len(days))

    if schedule.schedule_type == "interval":
        if schedule.interval_days is None:
            return None
        return (stock * schedule.interval_days) // per_day

    return None


def list_medication_items(
    db: Session,
    user: User,
    is_active: bool | None,
    search: str | None,
    medication_type: str | None,
):
    medications = medication_service.list_medications(
        db, user, is_active, search, medication_type
    )

    items = []
    for medication in medications:
        item = MedicationListItem.model_validate(medication)

        schedule = schedule_repository.get_schedule_by_medication(db, medication.id)
        if schedule is not None:
            times = schedule_repository.get_times_by_schedule(db, schedule.id)
            item.schedule_summary = ScheduleSummary(
                schedule_type=schedule.schedule_type,
                days_of_week=schedule_service.days_text_to_list(schedule.days_of_week),
                interval_days=schedule.interval_days,
                times=get_times_text(times),
            )
            if medication.is_active:
                item.next_dose_at = find_next_dose_time(user, medication, schedule, times)
                item.days_left = estimate_days_left(medication, schedule, times)

        items.append(item)

    return items