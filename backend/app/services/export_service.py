from datetime import date, datetime, timedelta, timezone

from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from app.models.user_model import User
from app.repositories import (
    appointment_repository,
    caregiver_repository,
    device_repository,
    health_measurement_repository,
    medication_repository,
    refill_repository,
    report_repository,
    schedule_repository,
    user_settings_repository,
)
from app.utils.timezone_util import get_today_for_timezone

# These are never put in the export (secrets)
HIDDEN_FIELDS = ["hashed_password", "token_version", "fcm_token"]

# Doses from this day on are exported (that means all of them)
FIRST_DAY = date(2000, 1, 1)
MAX_MEASUREMENTS = 100000


def row_to_dict(row):
    # Turns a database row into a dictionary: column name -> value
    result = {}
    for column in row.__table__.columns:
        if column.name in HIDDEN_FIELDS:
            continue
        result[column.name] = getattr(row, column.name)
    return result


def rows_to_list(rows):
    result = []
    for row in rows:
        result.append(row_to_dict(row))
    return result


def export_medications(db: Session, user: User):
    # Active and stopped medicines, each with its schedule and refills
    medications = []
    medications.extend(medication_repository.get_medications(db, user.id, True, None, None))
    medications.extend(medication_repository.get_medications(db, user.id, False, None, None))

    result = []
    for medication in medications:
        item = row_to_dict(medication)

        schedule = schedule_repository.get_schedule_by_medication(db, medication.id)
        if schedule is None:
            item["schedule"] = None
        else:
            schedule_item = row_to_dict(schedule)
            times = schedule_repository.get_times_by_schedule(db, schedule.id)
            schedule_item["times"] = rows_to_list(times)
            item["schedule"] = schedule_item

        refills = refill_repository.get_refills_for_medication(db, medication.id)
        item["refills"] = rows_to_list(refills)
        result.append(item)

    return result


def export_doses(db: Session, user: User):
    last_day = get_today_for_timezone(user.timezone) + timedelta(days=1)
    rows = report_repository.get_dose_rows_in_range(db, user.id, FIRST_DAY, last_day)

    result = []
    for dose_log, medication_name in rows:
        item = row_to_dict(dose_log)
        item["medication_name"] = medication_name
        result.append(item)
    return result


def export_my_data(db: Session, user: User):
    settings = user_settings_repository.get_settings_by_user(db, user.id)
    settings_item = None
    if settings is not None:
        settings_item = row_to_dict(settings)

    measurements = health_measurement_repository.get_measurements(
        db, user.id, None, None, None, MAX_MEASUREMENTS
    )
    appointments = appointment_repository.get_appointments_between(db, user.id, None, None)

    data = {
        "exported_at": datetime.now(timezone.utc),
        "profile": row_to_dict(user),
        "settings": settings_item,
        "medications": export_medications(db, user),
        "doses": export_doses(db, user),
        "appointments": rows_to_list(appointments),
        "health_measurements": rows_to_list(measurements),
        # People who look after me
        "my_caregivers": rows_to_list(
            caregiver_repository.get_active_links_by_patient(db, user.id)
        ),
        # People I look after
        "my_patients": rows_to_list(
            caregiver_repository.get_patients_by_caregiver(db, user.id)
        ),
        "devices": rows_to_list(device_repository.get_devices_by_user(db, user.id)),
    }

    # Dates and times become text, so everything is plain JSON
    return jsonable_encoder(data)