from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database.connection import get_db
from app.models.user_model import User
from app.schemas.dose_schema import TodayResponse
from app.schemas.health_measurement_schema import (
    LatestMeasurementsResponse,
    MeasurementResponse,
)
from app.schemas.medication_schema import MedicationResponse
from app.schemas.response_schema import ApiResponse
from app.services import caregiver_view_service

router = APIRouter(prefix="/caregivers/patients", tags=["Caregivers"])


@router.get("/{patient_id}/today", response_model=ApiResponse[TodayResponse])
def get_patient_today(
    patient_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    today = caregiver_view_service.get_patient_today(db, current_user, patient_id)
    return ApiResponse(message="Patient's doses fetched successfully", data=today)


@router.get(
    "/{patient_id}/medications", response_model=ApiResponse[list[MedicationResponse]]
)
def get_patient_medications(
    patient_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    medications = caregiver_view_service.list_patient_medications(
        db, current_user, patient_id
    )
    return ApiResponse(
        message="Patient's medications fetched successfully", data=medications
    )


@router.get(
    "/{patient_id}/measurements",
    response_model=ApiResponse[list[MeasurementResponse]],
)
def get_patient_measurements(
    patient_id: int,
    measurement_type: Literal["blood_pressure", "blood_glucose", "weight"]
    | None = Query(default=None, alias="type"),
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = caregiver_view_service.list_patient_measurements(
        db, current_user, patient_id, measurement_type, from_date, to_date, limit
    )
    return ApiResponse(message="Patient's measurements fetched successfully", data=result)


@router.get(
    "/{patient_id}/measurements/latest",
    response_model=ApiResponse[LatestMeasurementsResponse],
)
def get_patient_latest_measurements(
    patient_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = caregiver_view_service.get_patient_latest_measurements(
        db, current_user, patient_id
    )
    return ApiResponse(
        message="Patient's latest measurements fetched successfully", data=result
    )