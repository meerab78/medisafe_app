from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database.connection import get_db
from app.models.user_model import User
from app.schemas.health_measurement_schema import (
    LatestMeasurementsResponse,
    MeasurementCreate,
    MeasurementResponse,
)
from app.schemas.response_schema import ApiResponse
from app.services import health_measurement_service

router = APIRouter(prefix="/measurements", tags=["Health measurements"])


@router.post("", response_model=ApiResponse[MeasurementResponse], status_code=201)
def add_measurement(
    data: MeasurementCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = health_measurement_service.add_measurement(db, current_user, data)
    return ApiResponse(message="Measurement saved successfully", data=result)


@router.get("", response_model=ApiResponse[list[MeasurementResponse]])
def list_measurements(
    measurement_type: Literal["blood_pressure", "blood_glucose", "weight"]
    | None = Query(default=None, alias="type"),
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = health_measurement_service.list_measurements(
        db, current_user, measurement_type, from_date, to_date, limit
    )
    return ApiResponse(message="Measurements fetched successfully", data=result)


# This must stay above "/{measurement_id}"
@router.get("/latest", response_model=ApiResponse[LatestMeasurementsResponse])
def get_latest_measurements(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = health_measurement_service.get_latest(db, current_user)
    return ApiResponse(message="Latest measurements fetched successfully", data=result)


@router.get("/{measurement_id}", response_model=ApiResponse[MeasurementResponse])
def get_measurement(
    measurement_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = health_measurement_service.get_measurement(db, current_user, measurement_id)
    return ApiResponse(message="Measurement fetched successfully", data=result)


@router.put("/{measurement_id}", response_model=ApiResponse[MeasurementResponse])
def update_measurement(
    measurement_id: int,
    data: MeasurementCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = health_measurement_service.update_measurement(
        db, current_user, measurement_id, data
    )
    return ApiResponse(message="Measurement updated successfully", data=result)


@router.delete("/{measurement_id}", response_model=ApiResponse[None])
def delete_measurement(
    measurement_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    health_measurement_service.delete_measurement(db, current_user, measurement_id)
    return ApiResponse(message="Measurement deleted successfully", data=None)