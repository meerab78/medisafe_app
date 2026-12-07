from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.models.medication_model import Medication
from app.models.user_model import User
from app.repositories import medication_repository
from app.schemas.medication_schema import MedicationCreate, MedicationPatch, MedicationUpdate
from app.utils.timezone_util import get_today_for_timezone

# The fields a medicine has (used by the partial update)
MEDICATION_FIELDS = [
    "name",
    "dosage",
    "medication_type",
    "route",
    "reason",
    "icon",
    "food_instruction",
    "instructions",
    "start_date",
    "end_date",
    "stock_quantity",
    "low_stock_threshold",
    "is_active",
]


def create_medication(db: Session, user: User, data: MedicationCreate):
    medication = Medication(
        user_id=user.id,
        name=data.name,
        dosage=data.dosage,
        medication_type=data.medication_type,
        route=data.route,
        reason=data.reason,
        icon=data.icon,
        food_instruction=data.food_instruction,
        instructions=data.instructions,
        start_date=data.start_date,
        end_date=data.end_date,
        stock_quantity=data.stock_quantity,
        low_stock_threshold=data.low_stock_threshold,
    )
    return medication_repository.save_medication(db, medication)


def list_medications(
    db: Session,
    user: User,
    is_active: bool | None,
    search: str | None,
    medication_type: str | None,
):
    # By default show only active medications
    if is_active is None:
        is_active = True

    if medication_type:
        medication_type = medication_type.strip().lower()

    return medication_repository.get_medications(
        db, user.id, is_active, search, medication_type
    )


def get_medication(db: Session, user: User, medication_id: int):
    medication = medication_repository.get_medication_by_id(db, medication_id, user.id)
    if medication is None:
        raise HTTPException(status_code=404, detail="Medication not found")
    return medication


def update_medication(
    db: Session, user: User, medication_id: int, data: MedicationUpdate
):
    medication = get_medication(db, user, medication_id)

    medication.name = data.name
    medication.dosage = data.dosage
    medication.medication_type = data.medication_type
    medication.route = data.route
    medication.reason = data.reason
    medication.icon = data.icon
    medication.food_instruction = data.food_instruction
    medication.instructions = data.instructions
    medication.start_date = data.start_date
    medication.end_date = data.end_date
    medication.stock_quantity = data.stock_quantity
    medication.low_stock_threshold = data.low_stock_threshold
    medication.is_active = data.is_active
    if data.is_active:
        medication.stopped_at = None
    elif medication.stopped_at is None:
        medication.stopped_at = get_today_for_timezone(user.timezone)

    return medication_repository.save_medication(db, medication)


def patch_medication(
    db: Session, user: User, medication_id: int, data: MedicationPatch
):
    medication = get_medication(db, user, medication_id)

    # 1. Start from the values the medicine has now
    values = {}
    for field in MEDICATION_FIELDS:
        values[field] = getattr(medication, field)

    # 2. Put in only the fields the app sent
    for field in data.model_fields_set:
        values[field] = getattr(data, field)

    # 3. Check the result with the same rules as a full update
    try:
        full_data = MedicationUpdate(**values)
    except ValidationError as error:
        first_error = error.errors()[0]
        message = first_error["msg"].replace("Value error, ", "")
        raise HTTPException(status_code=400, detail=message)

    # 4. Save it like a full update
    return update_medication(db, user, medication_id, full_data)


def delete_medication(db: Session, user: User, medication_id: int):
    # Soft delete: keep the row (and its history), only mark it inactive
    medication = get_medication(db, user, medication_id)
    medication.is_active = False
    if medication.stopped_at is None:
        medication.stopped_at = get_today_for_timezone(user.timezone)
    medication_repository.save_medication(db, medication)