from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.medication_model import Medication
from app.models.user_model import User
from app.repositories import refill_repository, schedule_repository
from app.schemas.refill_schema import (
    LowStockResponse,
    RefillCreate,
    RefillHistoryResponse,
    RefillLogItem,
    RefillResponse,
    StockResponse,
    StockUpdate,
)
from app.services import medication_list_service


def is_low_stock(medication: Medication) -> bool:
    return medication.stock_quantity <= medication.low_stock_threshold


def get_days_left(db: Session, medication: Medication):
    # How many days the stock lasts with the current schedule.
    # None if the medicine has no schedule.
    schedule = schedule_repository.get_schedule_by_medication(db, medication.id)
    if schedule is None:
        return None
    times = schedule_repository.get_times_by_schedule(db, schedule.id)
    return medication_list_service.estimate_days_left(medication, schedule, times)


def make_stock_response(medication: Medication, db: Session = None) -> StockResponse:
    days_left = None
    if db is not None:
        days_left = get_days_left(db, medication)

    return StockResponse(
        medication_id=medication.id,
        medication_name=medication.name,
        stock_quantity=medication.stock_quantity,
        low_stock_threshold=medication.low_stock_threshold,
        is_low_stock=is_low_stock(medication),
        days_left=days_left,
    )


def clean_note(note):
    if note is None:
        return None
    note = note.strip()
    if note == "":
        return None
    return note


def get_owned_medication_or_404(db: Session, user: User, medication_id: int):
    medication = refill_repository.get_user_medication(db, user.id, medication_id)
    if medication is None:
        raise HTTPException(status_code=404, detail="Medication not found")
    return medication


def get_active_medication(db: Session, user: User, medication_id: int):
    medication = get_owned_medication_or_404(db, user, medication_id)
    if not medication.is_active:
        raise HTTPException(status_code=400, detail="This medication is not active")
    return medication


def refill_medication(
    db: Session, user: User, medication_id: int, data: RefillCreate
) -> RefillResponse:
    medication = get_active_medication(db, user, medication_id)
    note = clean_note(data.note)
    refill_repository.add_refill(db, medication, data.quantity_added, note)

    return RefillResponse(
        medication_id=medication.id,
        medication_name=medication.name,
        stock_quantity=medication.stock_quantity,
        low_stock_threshold=medication.low_stock_threshold,
        is_low_stock=is_low_stock(medication),
        days_left=get_days_left(db, medication),
        quantity_added=data.quantity_added,
        note=note,
    )


def update_stock(
    db: Session, user: User, medication_id: int, data: StockUpdate
) -> StockResponse:
    medication = get_active_medication(db, user, medication_id)
    refill_repository.set_stock(db, medication, data.stock_quantity)
    return make_stock_response(medication, db)


def get_refill_history(
    db: Session, user: User, medication_id: int
) -> RefillHistoryResponse:
    medication = get_owned_medication_or_404(db, user, medication_id)
    logs = refill_repository.get_refills_for_medication(db, medication.id)

    items = []
    for log in logs:
        item = RefillLogItem(
            id=log.id,
            quantity_added=log.quantity_added,
            refilled_at=log.refilled_at,
            note=log.note,
        )
        items.append(item)

    return RefillHistoryResponse(
        medication_id=medication.id,
        medication_name=medication.name,
        total=len(items),
        refills=items,
    )


def low_stock_sort_key(item):
    # The medicine that runs out first comes first.
    # Medicines without a schedule (no days_left) come last.
    if item.days_left is None:
        return (1, item.stock_quantity)
    return (0, item.days_left)


def get_low_stock(db: Session, user: User) -> LowStockResponse:
    medications = refill_repository.get_low_stock_medications(db, user.id)

    items = []
    for medication in medications:
        items.append(make_stock_response(medication, db))

    items.sort(key=low_stock_sort_key)
    return LowStockResponse(total=len(items), medications=items)