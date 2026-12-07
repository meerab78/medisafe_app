from datetime import datetime, time, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.appointment_model import Appointment
from app.models.user_model import User
from app.repositories import (
    appointment_medication_repository,
    appointment_repository,
    medication_repository,
)
from app.schemas.appointment_schema import (
    AppointmentCreate,
    AppointmentMedicationItem,
    AppointmentResponse,
    AppointmentUpdate,
)
from app.utils.timezone_util import get_zone


def to_utc(value, user: User):
    # A time without timezone is treated as the user's own local time
    if value.tzinfo is None:
        value = value.replace(tzinfo=get_zone(user.timezone))
    return value.astimezone(timezone.utc)


def make_response(appointment: Appointment, user: User, db: Session = None):
    stored_time = appointment.appointment_at
    # Some databases (like SQLite in tests) give back a time without timezone.
    # We always save UTC, so it is safe to treat it as UTC.
    if stored_time.tzinfo is None:
        stored_time = stored_time.replace(tzinfo=timezone.utc)

    # Show the time in the user's own timezone
    local_time = stored_time.astimezone(get_zone(user.timezone))

    # The medicines to bring
    medications = []
    if db is not None:
        rows = appointment_medication_repository.get_medications_for_appointment(
            db, appointment.id
        )
        for medication in rows:
            item = AppointmentMedicationItem(
                id=medication.id, name=medication.name, dosage=medication.dosage
            )
            medications.append(item)

    return AppointmentResponse(
        id=appointment.id,
        title=appointment.title,
        doctor_name=appointment.doctor_name,
        location=appointment.location,
        appointment_at=local_time,
        remind_before_minutes=appointment.remind_before_minutes,
        notes=appointment.notes,
        medications=medications,
    )


def check_medication_ids(db: Session, user: User, medication_ids):
    # Every medicine must belong to this user
    for medication_id in medication_ids:
        medication = medication_repository.get_medication_by_id(
            db, medication_id, user.id
        )
        if medication is None:
            raise HTTPException(status_code=404, detail="Medication not found")


def get_appointment_or_404(db: Session, user: User, appointment_id: int):
    appointment = appointment_repository.get_appointment_by_id(
        db, appointment_id, user.id
    )
    if appointment is None:
        raise HTTPException(status_code=404, detail="Appointment not found")
    return appointment


def create_appointment(db: Session, user: User, data: AppointmentCreate):
    appointment_time = to_utc(data.appointment_at, user)

    now = datetime.now(timezone.utc)
    if appointment_time <= now:
        raise HTTPException(
            status_code=400, detail="Appointment time must be in the future"
        )

    # Check the medicines first, so nothing is saved if one is wrong
    medication_ids = data.medication_ids
    if medication_ids is None:
        medication_ids = []
    check_medication_ids(db, user, medication_ids)

    appointment = Appointment(
        user_id=user.id,
        title=data.title,
        doctor_name=data.doctor_name,
        location=data.location,
        appointment_at=appointment_time,
        remind_before_minutes=data.remind_before_minutes,
        notes=data.notes,
    )
    saved = appointment_repository.save_appointment(db, appointment)

    if len(medication_ids) > 0:
        appointment_medication_repository.set_medications_for_appointment(
            db, saved.id, medication_ids
        )

    return make_response(saved, user, db)


def list_appointments(
    db: Session, user: User, when: str, from_date=None, to_date=None
):
    now = datetime.now(timezone.utc)

    if from_date is not None or to_date is not None:
        # A date range is given, so "when" is ignored
        if from_date is not None and to_date is not None and from_date > to_date:
            raise HTTPException(
                status_code=400, detail="From date must not be after to date"
            )

        zone = get_zone(user.timezone)
        start = None
        end = None
        if from_date is not None:
            start = datetime.combine(from_date, time.min, tzinfo=zone)
            start = start.astimezone(timezone.utc)
        if to_date is not None:
            # The end day is included, so we stop at the start of the next day
            next_day = to_date + timedelta(days=1)
            end = datetime.combine(next_day, time.min, tzinfo=zone)
            end = end.astimezone(timezone.utc)
        appointments = appointment_repository.get_appointments_between(
            db, user.id, start, end
        )
    else:
        appointments = appointment_repository.get_appointments(db, user.id, when, now)

    result = []
    for appointment in appointments:
        result.append(make_response(appointment, user, db))
    return result


def get_appointment(db: Session, user: User, appointment_id: int):
    appointment = get_appointment_or_404(db, user, appointment_id)
    return make_response(appointment, user, db)


def update_appointment(
    db: Session, user: User, appointment_id: int, data: AppointmentUpdate
):
    appointment = get_appointment_or_404(db, user, appointment_id)

    # The medicine list changes only if the app sent it
    change_medications = "medication_ids" in data.model_fields_set
    medication_ids = data.medication_ids
    if medication_ids is None:
        medication_ids = []
    if change_medications:
        check_medication_ids(db, user, medication_ids)

    appointment.title = data.title
    appointment.doctor_name = data.doctor_name
    appointment.location = data.location
    appointment.appointment_at = to_utc(data.appointment_at, user)
    appointment.remind_before_minutes = data.remind_before_minutes
    appointment.notes = data.notes

    saved = appointment_repository.save_appointment(db, appointment)

    if change_medications:
        appointment_medication_repository.set_medications_for_appointment(
            db, saved.id, medication_ids
        )

    return make_response(saved, user, db)


def delete_appointment(db: Session, user: User, appointment_id: int):
    appointment = get_appointment_or_404(db, user, appointment_id)
    appointment_repository.delete_appointment(db, appointment)