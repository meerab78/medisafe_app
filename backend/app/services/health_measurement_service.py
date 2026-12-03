from datetime import datetime, time, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.health_measurement_model import HealthMeasurement
from app.models.user_model import User
from app.repositories import health_measurement_repository
from app.schemas.health_measurement_schema import (
    LatestMeasurementsResponse,
    MeasurementCreate,
    MeasurementResponse,
)
from app.utils.timezone_util import get_zone

# The units each type may use. The first one is used when the app sends no unit.
UNITS = {
    "blood_pressure": ["mmHg"],
    "blood_glucose": ["mg/dL", "mmol/L"],
    "weight": ["kg", "lb"],
}

# Lowest and highest value for each type and unit (stops typing mistakes like 1200)
LIMITS = {
    "blood_pressure mmHg": (50, 300),
    "blood_glucose mg/dL": (20, 1000),
    "blood_glucose mmol/L": (1, 55),
    "weight kg": (1, 500),
    "weight lb": (2, 1100),
}

# Limits for the diastolic (lower) blood pressure number
DIASTOLIC_LOW = 30
DIASTOLIC_HIGH = 200


def number_text(value):
    # 72.0 -> "72", 72.5 -> "72.5"
    return f"{value:g}"


def make_display(measurement):
    if measurement.measurement_type == "blood_pressure":
        return (
            number_text(measurement.value_1)
            + "/"
            + number_text(measurement.value_2)
            + " "
            + measurement.unit
        )
    return number_text(measurement.value_1) + " " + measurement.unit


def make_response(measurement):
    return MeasurementResponse(
        id=measurement.id,
        measurement_type=measurement.measurement_type,
        value_1=measurement.value_1,
        value_2=measurement.value_2,
        unit=measurement.unit,
        measured_at=measurement.measured_at,
        notes=measurement.notes,
        display=make_display(measurement),
    )


def check_and_get_unit(data: MeasurementCreate):
    measurement_type = data.measurement_type

    # 1. Unit
    unit = data.unit
    if unit is None:
        unit = UNITS[measurement_type][0]
    if unit not in UNITS[measurement_type]:
        raise HTTPException(
            status_code=400,
            detail="Unit must be one of: " + ", ".join(UNITS[measurement_type]),
        )

    # 2. Main value
    low, high = LIMITS[measurement_type + " " + unit]
    if data.value_1 < low or data.value_1 > high:
        raise HTTPException(
            status_code=400,
            detail="Value must be between " + str(low) + " and " + str(high) + " " + unit,
        )

    # 3. Second value: only blood pressure has it
    if measurement_type == "blood_pressure":
        if data.value_2 is None:
            raise HTTPException(
                status_code=400, detail="Blood pressure needs both numbers"
            )
        if data.value_2 < DIASTOLIC_LOW or data.value_2 > DIASTOLIC_HIGH:
            raise HTTPException(
                status_code=400,
                detail="Lower number must be between "
                + str(DIASTOLIC_LOW)
                + " and "
                + str(DIASTOLIC_HIGH),
            )
        if data.value_2 >= data.value_1:
            raise HTTPException(
                status_code=400,
                detail="Lower number must be smaller than the upper number",
            )
    elif data.value_2 is not None:
        raise HTTPException(
            status_code=400, detail="Second value is only for blood pressure"
        )

    return unit


def make_measured_time(user: User, measured_at):
    # No time given: use now
    if measured_at is None:
        return datetime.now(timezone.utc)

    # A time without timezone is the user's own local time
    if measured_at.tzinfo is None:
        measured_at = measured_at.replace(tzinfo=get_zone(user.timezone))
    measured_at = measured_at.astimezone(timezone.utc)

    # A few minutes of difference between the phone and the server is allowed
    limit = datetime.now(timezone.utc) + timedelta(minutes=5)
    if measured_at > limit:
        raise HTTPException(
            status_code=400, detail="Measured time cannot be in the future"
        )
    return measured_at


def clean_notes(notes):
    if notes is None:
        return None
    notes = notes.strip()
    if notes == "":
        return None
    return notes


def get_measurement_or_404(db: Session, user: User, measurement_id: int):
    measurement = health_measurement_repository.get_measurement_by_id(
        db, measurement_id, user.id
    )
    if measurement is None:
        raise HTTPException(status_code=404, detail="Measurement not found")
    return measurement


def add_measurement(db: Session, user: User, data: MeasurementCreate):
    unit = check_and_get_unit(data)

    measurement = HealthMeasurement(
        user_id=user.id,
        measurement_type=data.measurement_type,
        value_1=data.value_1,
        value_2=data.value_2,
        unit=unit,
        measured_at=make_measured_time(user, data.measured_at),
        notes=clean_notes(data.notes),
    )
    saved = health_measurement_repository.save_measurement(db, measurement)
    return make_response(saved)


def start_of_day_in_utc(user: User, day):
    # Midnight of this day in the user's own timezone, changed to UTC
    zone = get_zone(user.timezone)
    local_time = datetime.combine(day, time.min, tzinfo=zone)
    return local_time.astimezone(timezone.utc)


def list_measurements(
    db: Session, user: User, measurement_type, from_date, to_date, limit
):
    if from_date is not None and to_date is not None and from_date > to_date:
        raise HTTPException(
            status_code=400, detail="From date must not be after to date"
        )

    start = None
    end = None
    if from_date is not None:
        start = start_of_day_in_utc(user, from_date)
    if to_date is not None:
        # The end day is included, so we stop at the start of the next day
        end = start_of_day_in_utc(user, to_date + timedelta(days=1))

    rows = health_measurement_repository.get_measurements(
        db, user.id, measurement_type, start, end, limit
    )

    result = []
    for measurement in rows:
        result.append(make_response(measurement))
    return result


def get_latest(db: Session, user: User):
    found = {}
    for measurement_type in ["blood_pressure", "blood_glucose", "weight"]:
        measurement = health_measurement_repository.get_latest_measurement(
            db, user.id, measurement_type
        )
        if measurement is None:
            found[measurement_type] = None
        else:
            found[measurement_type] = make_response(measurement)

    return LatestMeasurementsResponse(
        blood_pressure=found["blood_pressure"],
        blood_glucose=found["blood_glucose"],
        weight=found["weight"],
    )


def get_measurement(db: Session, user: User, measurement_id: int):
    measurement = get_measurement_or_404(db, user, measurement_id)
    return make_response(measurement)


def update_measurement(
    db: Session, user: User, measurement_id: int, data: MeasurementCreate
):
    measurement = get_measurement_or_404(db, user, measurement_id)
    unit = check_and_get_unit(data)

    measurement.measurement_type = data.measurement_type
    measurement.value_1 = data.value_1
    measurement.value_2 = data.value_2
    measurement.unit = unit
    # No time sent: keep the old time
    if data.measured_at is not None:
        measurement.measured_at = make_measured_time(user, data.measured_at)
    measurement.notes = clean_notes(data.notes)

    saved = health_measurement_repository.save_measurement(db, measurement)
    return make_response(saved)


def delete_measurement(db: Session, user: User, measurement_id: int):
    measurement = get_measurement_or_404(db, user, measurement_id)
    health_measurement_repository.delete_measurement(db, measurement)