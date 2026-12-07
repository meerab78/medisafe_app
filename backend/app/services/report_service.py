from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from app.utils.timezone_util import get_today_for_timezone, get_zone
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.user_model import User
from app.repositories import dose_repository, report_repository
from app.utils.timezone_util import get_today_for_timezone, get_zone
from app.schemas.report_schema import (
    AdherenceReport,
    DayStats,
    HistoryDoseItem,
    HistoryResponse,
    MedicationStats,
)

MAX_RANGE_DAYS = 92
PERIOD_DAYS = {"day": 1, "week": 7, "month": 30}
# How many days back we look when counting the streak
STREAK_MAX_DAYS = 365


def get_user_today(user: User) -> date:
    # One shared helper for "today in the user's timezone"
    return get_today_for_timezone(user.timezone)


def check_date_range(start_date: date, end_date: date) -> None:
    if start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Start date must not be after end date",
        )
    day_count = (end_date - start_date).days + 1
    if day_count > MAX_RANGE_DAYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Date range cannot be more than 92 days",
        )


def get_history(
    db: Session,
    user: User,
    start_date: date | None,
    end_date: date | None,
    medication_id: int | None,
) -> HistoryResponse:
    if end_date is None:
        end_date = get_user_today(user)
    if start_date is None:
        start_date = end_date - timedelta(days=6)

    check_date_range(start_date, end_date)

    rows = report_repository.get_dose_rows_in_range(
        db, user.id, start_date, end_date, medication_id
    )

    dose_ids = []
    for dose_log, medication_name in rows:
        dose_ids.append(dose_log.id)
    extras = dose_repository.get_dose_extras(db, dose_ids)
    zone = get_zone(user.timezone)

    items = []
    for dose_log, medication_name in rows:
        dosage = ""
        dose_amount = 1
        if dose_log.id in extras:
            dosage = extras[dose_log.id]["dosage"]
            dose_amount = extras[dose_log.id]["dose_amount"]

        # Show the time in the user's own timezone
        scheduled_at = dose_log.scheduled_at
        if scheduled_at.tzinfo is None:
            scheduled_at = scheduled_at.replace(tzinfo=timezone.utc)
        local_time = scheduled_at.astimezone(zone)

        item = HistoryDoseItem(
            id=dose_log.id,
            medication_id=dose_log.medication_id,
            medication_name=medication_name,
            dosage=dosage,
            dose_amount=dose_amount,
            scheduled_date=dose_log.scheduled_date,
            scheduled_at=dose_log.scheduled_at,
            time_of_day=local_time.time(),
            status=dose_log.status,
            taken_at=dose_log.taken_at,
        )
        items.append(item)

    return HistoryResponse(
        start_date=start_date,
        end_date=end_date,
        total=len(items),
        doses=items,
    )

def remove_as_needed_rows(db: Session, user: User, rows):
    # As-needed medicines have no plan, so they do not count for adherence or streaks
    as_needed_ids = report_repository.get_as_needed_medication_ids(db, user.id)
    if len(as_needed_ids) == 0:
        return rows

    result = []
    for row in rows:
        if row[0].medication_id not in as_needed_ids:
            result.append(row)
    return result

def make_percent(taken, skipped, missed):
    # Pending doses are not counted, because they are not decided yet
    decided = taken + skipped + missed
    if decided == 0:
        return None
    return round(taken * 100 / decided, 1)


def get_period_dates(user: User, period: str, end_date: date | None):
    today = get_user_today(user)
    if end_date is None:
        end_date = today

    if period == "calendar_month":
        # From the 1st of the month to its last day (but not after today)
        start_date = end_date.replace(day=1)
        if start_date > today:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Month cannot be in the future",
            )

        if start_date.month == 12:
            next_month = date(start_date.year + 1, 1, 1)
        else:
            next_month = date(start_date.year, start_date.month + 1, 1)
        end_date = next_month - timedelta(days=1)

        if end_date > today:
            end_date = today
        return start_date, end_date

    day_count = PERIOD_DAYS[period]
    start_date = end_date - timedelta(days=day_count - 1)
    return start_date, end_date


def medication_sort_key(item):
    # Lowest percent first (the most forgotten medicine).
    # Medicines with no decided doses yet come last.
    if item.adherence_percent is None:
        return (1, 0, item.medication_name)
    return (0, item.adherence_percent, item.medication_name)


def make_medication_stats(rows):
    counts_by_medication = {}
    names = {}

    for dose_log, medication_name in rows:
        medication_id = dose_log.medication_id
        if medication_id not in counts_by_medication:
            counts_by_medication[medication_id] = {
                "taken": 0,
                "skipped": 0,
                "missed": 0,
                "pending": 0,
            }
            names[medication_id] = medication_name

        counts = counts_by_medication[medication_id]
        if dose_log.status in counts:
            counts[dose_log.status] = counts[dose_log.status] + 1

    items = []
    for medication_id in counts_by_medication:
        counts = counts_by_medication[medication_id]
        total = counts["taken"] + counts["skipped"] + counts["missed"] + counts["pending"]
        item = MedicationStats(
            medication_id=medication_id,
            medication_name=names[medication_id],
            taken=counts["taken"],
            skipped=counts["skipped"],
            missed=counts["missed"],
            pending=counts["pending"],
            total=total,
            adherence_percent=make_percent(
                counts["taken"], counts["skipped"], counts["missed"]
            ),
        )
        items.append(item)

    items.sort(key=medication_sort_key)
    return items


def get_streak_days(db: Session, user: User) -> int:
    today = get_user_today(user)
    start_date = today - timedelta(days=STREAK_MAX_DAYS - 1)
    rows = report_repository.get_dose_rows_in_range(db, user.id, start_date, today)
    rows = remove_as_needed_rows(db, user, rows)

    # day -> list of statuses on that day
    statuses_by_day = {}
    for dose_log, medication_name in rows:
        day = dose_log.scheduled_date
        if day not in statuses_by_day:
            statuses_by_day[day] = []
        statuses_by_day[day].append(dose_log.status)

    streak = 0
    for day_number in range(STREAK_MAX_DAYS):
        day = today - timedelta(days=day_number)

        # A day without doses does not break the streak and does not count
        if day not in statuses_by_day:
            continue

        statuses = statuses_by_day[day]

        # A missed or skipped dose ends the streak
        if "missed" in statuses or "skipped" in statuses:
            break

        if "pending" in statuses:
            # Today is not finished yet, so it does not break the streak
            if day == today:
                continue
            break

        # Every dose of this day was taken
        streak = streak + 1

    return streak


def get_adherence_report(
    db: Session, user: User, period: str, end_date: date | None
) -> AdherenceReport:
    start_date, end_date = get_period_dates(user, period, end_date)
    day_count = (end_date - start_date).days + 1

    rows = report_repository.get_dose_rows_in_range(
        db, user.id, start_date, end_date
    )
    rows = remove_as_needed_rows(db, user, rows)

    # Start with zero counts for every day in the period
    day_counts = {}
    for day_number in range(day_count):
        day = start_date + timedelta(days=day_number)
        day_counts[day] = {"taken": 0, "skipped": 0, "missed": 0, "pending": 0}

    # Count each dose on its day
    for dose_log, medication_name in rows:
        counts = day_counts[dose_log.scheduled_date]
        if dose_log.status in counts:
            counts[dose_log.status] = counts[dose_log.status] + 1

    days = []
    total_taken = 0
    total_skipped = 0
    total_missed = 0
    total_pending = 0

    for day_number in range(day_count):
        day = start_date + timedelta(days=day_number)
        counts = day_counts[day]
        day_total = (
            counts["taken"] + counts["skipped"] + counts["missed"] + counts["pending"]
        )
        day_stats = DayStats(
            day=day,
            taken=counts["taken"],
            skipped=counts["skipped"],
            missed=counts["missed"],
            pending=counts["pending"],
            total=day_total,
        )
        days.append(day_stats)

        total_taken = total_taken + counts["taken"]
        total_skipped = total_skipped + counts["skipped"]
        total_missed = total_missed + counts["missed"]
        total_pending = total_pending + counts["pending"]

    decided = total_taken + total_skipped + total_missed

    return AdherenceReport(
        period=period,
        start_date=start_date,
        end_date=end_date,
        taken=total_taken,
        skipped=total_skipped,
        missed=total_missed,
        pending=total_pending,
        total=decided + total_pending,
        adherence_percent=make_percent(total_taken, total_skipped, total_missed),
        days=days,
        by_medication=make_medication_stats(rows),
        streak_days=get_streak_days(db, user),
    )