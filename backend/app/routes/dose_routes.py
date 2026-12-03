from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database.connection import get_db
from app.models.user_model import User
from app.schemas.dose_schema import (
    DoseResponse,
    TakeDoseRequest,
    TakeDueResponse,
    TodayResponse,
)
from app.schemas.response_schema import ApiResponse
from app.services import dose_service

router = APIRouter(prefix="/doses", tags=["Doses"])


@router.get("/today", response_model=ApiResponse[TodayResponse])
def get_today_doses(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    today = dose_service.get_today(db, current_user)
    return ApiResponse(message="Today's doses fetched successfully", data=today)


@router.get("", response_model=ApiResponse[TodayResponse])
def get_doses_for_date(
    date: date = Query(),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = dose_service.get_doses_for_date(db, current_user, date)
    return ApiResponse(message="Doses fetched successfully", data=result)


@router.post("/take-due", response_model=ApiResponse[TakeDueResponse])
def take_due_doses(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = dose_service.take_due_doses(db, current_user)
    if result.taken == 0:
        return ApiResponse(message="No doses are due right now", data=result)
    return ApiResponse(message="Due doses marked as taken", data=result)


@router.put("/{dose_id}/take", response_model=ApiResponse[DoseResponse])
def take_dose(
    dose_id: int,
    data: TakeDoseRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    taken_at = None
    if data is not None:
        taken_at = data.taken_at
    dose = dose_service.mark_dose(db, current_user, dose_id, "taken", taken_at)
    return ApiResponse(message="Dose marked as taken", data=dose)


@router.put("/{dose_id}/skip", response_model=ApiResponse[DoseResponse])
def skip_dose(
    dose_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    dose = dose_service.mark_dose(db, current_user, dose_id, "skipped")
    return ApiResponse(message="Dose marked as skipped", data=dose)


@router.put("/{dose_id}/undo", response_model=ApiResponse[DoseResponse])
def undo_dose(
    dose_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    dose = dose_service.undo_dose(db, current_user, dose_id)
    return ApiResponse(message="Dose set back to pending", data=dose)