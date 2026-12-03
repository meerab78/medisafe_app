from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database.connection import get_db
from app.models.user_model import User
from app.schemas.caregiver_schema import (
    CaregiverCodeCreate,
    CaregiverCodeResponse,
    JoinRequest,
    PatientResponse,
)
from app.schemas.response_schema import ApiResponse
from app.services import caregiver_code_service

router = APIRouter(prefix="/caregivers", tags=["Caregivers"])


@router.post(
    "/invite-code", response_model=ApiResponse[CaregiverCodeResponse], status_code=201
)
def create_invite_code(
    data: CaregiverCodeCreate | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if data is None:
        data = CaregiverCodeCreate()
    result = caregiver_code_service.create_invite_code(db, current_user, data)
    return ApiResponse(message="Invite code created successfully", data=result)


@router.post("/join", response_model=ApiResponse[PatientResponse])
def join_with_code(
    data: JoinRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    patient = caregiver_code_service.join_with_code(db, current_user, data)
    return ApiResponse(message="You are now a caregiver", data=patient)